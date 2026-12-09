"""Deterministic tests for brief parsing, verification, the RDF adapter and evaluation.

The model is mocked here, so these tests cover the adapter only. Local-model results
are produced by `python -m briefs.evaluate run` and recorded in
docs/testing/brief-extraction-results.md.
"""

import io
import json
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError
from rdflib import Graph, Literal, RDF, XSD

import briefs.evaluate as brief_eval
from briefs.documents import UnreadableBrief, parse_brief, read_brief
from briefs.extraction import (PROMPTS, brief_text, extract, json_payload, messages, parse_deadline,
                              prompt_fingerprint, regroup, verify)
from briefs.fields import FIELDS, PROPERTY_COVERAGE, SentenceLabelsV4, ontology_properties
from briefs.rdf import (ACTIVE, NEEDS_CLARIFICATION, MemoryBriefStore, RevisionConflict, Upload,
                       assertion_count, commit, intake, register)
from kg.client import SCHEMA_GRAPH
from kg.namespaces import UGV

BRIEFS = brief_eval.BRIEFS
SCHEMA = Graph().parse(brief_eval.ONTOLOGY)
A_R1_FIELDS = ["objectives", "enemyActivity", "terrain", "support",
               "missionCompletionDeadline", "civilInfrastructure"]


def labels_for(parsed, assign):
    """Sentence-first (v4) model output. assign maps paragraph -> (fields, deadline) or
    (fields, deadline, start) for its first sentence; other sentences get no field."""
    sentences = []
    for passage in parsed.passages:
        for index, sentence in enumerate(passage.sentences):
            fields, deadline, start = (tuple(assign.get(passage.paragraph, ([], ""))) + ("",))[:3]                 if index == 0 else ([], "", "")
            sentences.append({"paragraph": passage.paragraph, "evidence": sentence,
                              "fields": fields, "deadline": deadline, "start": start})
    return json.dumps({"sentences": sentences})


def fake_caller(content):
    def call(turns, **kwargs):
        call.turns = turns
        return {"content": content, "seconds": 0.0, "usage": {}, "finish_reason": "stop",
                "thinking_present": False, "request": {"backend": "mock"}}
    return call


def labeled_answer(parsed, deadlines=None):
    """Perfect output for a labeled Scenario 1 brief (one field per paragraph)."""
    by_heading = {"Objective": "objectives", "Enemy activity": "enemyActivity",
                  "Terrain": "terrain", "Available support": "support",
                  "Completion deadline": "missionCompletionDeadline",
                  "Schedule update": "missionCompletionDeadline",
                  "Civilians and infrastructure": "civilInfrastructure"}
    assign = {}
    for passage in parsed.passages:
        field = by_heading[passage.heading]
        deadline = passage.body.rsplit(" ", 1)[1].rstrip(".") if field == "missionCompletionDeadline" else ""
        assign[passage.paragraph] = ([field], deadline)
    return labels_for(parsed, assign)


def store():
    return MemoryBriefStore({SCHEMA_GRAPH: Graph() + SCHEMA})


def upload(name):
    return brief_eval.upload_for(brief_eval.load_cases()[name])


class ParserTests(unittest.TestCase):
    def test_labeled_txt_keeps_ids_headings_locators_and_revision(self):
        parsed = read_brief(BRIEFS / "BriefA_R1.txt")
        self.assertTrue(parsed.labeled)
        self.assertEqual(parsed.stated_revision, "BriefA_R1")
        self.assertEqual([p.paragraph for p in parsed.passages], [1, 2, 3, 4, 5, 6])
        fifth = parsed.passage(5)
        self.assertEqual(fifth.heading, "Completion deadline")
        self.assertEqual(fifth.body, "The mission must be complete by 2026-11-26T12:00:00Z.")
        self.assertEqual(fifth.locator, "lines 16-17")
        self.assertEqual(len(parsed.sha256), 64)

    def test_gaps_in_labels_are_kept(self):
        parsed = read_brief(BRIEFS / "BriefAB_R1.txt")
        self.assertEqual([p.paragraph for p in parsed.passages], [1, 2, 4, 5, 6])

    def test_unlabeled_prose_gets_ordered_ids_and_sentences(self):
        parsed = read_brief(BRIEFS / "BriefABProse_R1.txt")
        self.assertFalse(parsed.labeled)
        self.assertEqual(parsed.stated_revision, "BriefABProse_R1")
        self.assertEqual([p.paragraph for p in parsed.passages], [1, 2, 3, 4])
        self.assertEqual(parsed.passage(1).sentences, [
            "The run starts at 10:30 UTC on 26 November 2026.",
            "Rover01 must observe inspection areas Alpha and Bravo and then return to staging."])

    def test_docx(self):
        paragraphs = ["Document revision: BriefDocx_R1", "[1] Objective", "Observe Alpha.",
                      "[2] Enemy activity", "No enemy activity is modeled."]
        body = "".join(f'<w:p><w:r><w:t xml:space="preserve">{p}</w:t></w:r></w:p>'
                       for p in paragraphs)
        xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               f"<w:body>{body}</w:body></w:document>")
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("word/document.xml", xml)
        parsed = parse_brief(data.getvalue(), "brief.docx")
        self.assertEqual(parsed.stated_revision, "BriefDocx_R1")
        self.assertEqual(parsed.passage(2).body, "No enemy activity is modeled.")
        self.assertEqual(parsed.passage(2).locator, "paragraphs 4-5")

    def test_text_pdf(self):
        parsed = parse_brief(make_pdf(["[1] Objective", "Observe Alpha and return to staging.",
                                       "[2] Terrain", "Marked inspection surfaces are level."]),
                             "brief.pdf")
        self.assertEqual(parsed.passage(1).body, "Observe Alpha and return to staging.")
        self.assertIn("page 1", parsed.passage(2).locator)

    def test_unreadable_input_is_explicit(self):
        cases = {
            "brief.rtf": (b"{\\rtf1}", "Unsupported file type"),
            "empty.txt": (b"", "empty"),
            "latin.txt": ("café".encode("latin-1"), "not UTF-8"),
            "scan.pdf": (make_pdf([]), "no text layer"),
            "broken.docx": (b"not a zip", "DOCX cannot be read"),
            "order.txt": (b"[2] A\nFirst.\n[1] B\nSecond.\n", "increasing order"),
            "blank.txt": (b"[1]\n\n[2] Terrain\nLevel.\n", "has no text"),
        }
        for name, (data, message) in cases.items():
            with self.subTest(name=name), self.assertRaisesRegex(UnreadableBrief, message):
                parse_brief(data, name)


def make_pdf(lines):
    """A one-page PDF with a Helvetica text layer (no PDF writer dependency)."""
    escaped = [line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") for line in lines]
    content = "BT /F1 11 Tf 72 720 Td 14 TL " + " ".join(f"({t}) Tj T*" for t in escaped) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>",
               "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               "/Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.parsed = read_brief(BRIEFS / "BriefA_R1.txt")

    def check(self, entry, field="enemyActivity"):
        payload = {f.name: [] for f in FIELDS}
        payload[field] = [entry]
        return verify(self.parsed, json.dumps(payload))

    def test_accepts_exact_sentence_and_canonicalizes_to_source(self):
        result = self.check({"paragraph": 2, "evidence": "No enemy activity is modeled",
                             "value": "No  enemy activity is modeled."})
        self.assertEqual(result.accepted[0].value, "No enemy activity is modeled.")

    def test_rejections(self):
        cases = [
            ({"paragraph": 2, "evidence": "enemy activity is modeled.",
              "value": "enemy activity is modeled."}, "words dropped"),
            ({"paragraph": 3, "evidence": "No enemy activity is modeled.",
              "value": "No enemy activity is modeled."}, "in paragraph 2, not 3"),
            ({"paragraph": 9, "evidence": "x", "value": "x"}, "does not exist"),
            ({"paragraph": 2, "evidence": "Enemy activity", "value": "Enemy activity"}, "heading"),
            ({"paragraph": 2, "evidence": "No enemy activity is modeled.",
              "value": "No enemy activity"}, "not the evidence sentence"),
            ({"paragraph": 2, "evidence": "Enemies are present.",
              "value": "Enemies are present."}, "not in the brief"),
            ({"paragraph": "two", "evidence": "x", "value": "x"}, "malformed"),
            ({"paragraph": 2, "evidence": "", "value": ""}, "empty"),
        ]
        for entry, reason in cases:
            with self.subTest(reason=reason):
                result = self.check(entry)
                self.assertEqual(result.accepted, [])
                self.assertIn(reason, result.rejected[0].reason)

    def test_deadline_value_must_come_from_evidence(self):
        good = self.check({"paragraph": 5,
                           "evidence": "The mission must be complete by 2026-11-26T12:00:00Z.",
                           "value": "2026-11-26T12:00:00Z"}, "missionCompletionDeadline")
        self.assertEqual(good.accepted[0].value, "2026-11-26T12:00:00Z")
        bad = self.check({"paragraph": 5,
                          "evidence": "The mission must be complete by 2026-11-26T12:00:00Z.",
                          "value": "2026-11-26T13:00:00Z"}, "missionCompletionDeadline")
        self.assertIn("not copied", bad.rejected[0].reason)

    def test_schema_errors_and_duplicates(self):
        result = verify(self.parsed, json.dumps({"objectives": [], "extra": []}))
        self.assertIn("Unexpected key 'extra' ignored", result.schema_errors)
        self.assertIn("Missing key 'terrain'", result.schema_errors)
        self.assertIn("not JSON", verify(self.parsed, "{").schema_errors[0])
        entry = {"paragraph": 2, "evidence": "No enemy activity is modeled.",
                 "value": "No enemy activity is modeled."}
        payload = {f.name: [] for f in FIELDS} | {"enemyActivity": [entry, entry]}
        result = verify(self.parsed, json.dumps(payload))
        self.assertEqual((len(result.accepted), result.duplicates), (1, 1))

    def test_regroup_two_fields_and_unassigned(self):
        content = json.dumps({"sentences": [
            {"paragraph": 1, "evidence": "Observe Alpha by noon.",
             "fields": ["objectives", "missionCompletionDeadline", "objectives"],
             "deadline": "noon"},
            {"paragraph": 1, "evidence": "Departure is at 08:30.", "fields": [], "deadline": ""}]})
        fields, unassigned = regroup(content)
        fields = json.loads(fields)
        self.assertEqual(len(fields["objectives"]), 1)
        self.assertEqual(fields["missionCompletionDeadline"][0]["value"], "noon")
        self.assertEqual(unassigned, [{"paragraph": 1, "evidence": "Departure is at 08:30."}])
        self.assertEqual(regroup("not json"), ("not json", []))


class DeadlineTests(unittest.TestCase):
    def test_explicit_utc_parses(self):
        noon = datetime(2026, 11, 26, 12, tzinfo=timezone.utc)
        for text in ("2026-11-26T12:00:00Z", "2026-11-26T13:00:00+01:00",
                     "12:00 UTC on 26 November 2026", "November 26, 2026 at 12:00 UTC",
                     "noon UTC on 26 November 2026", "2026-11-26 12:00Z"):
            with self.subTest(text=text):
                self.assertEqual(parse_deadline(text), (noon, None))

    def test_ambiguous_needs_clarification(self):
        for text, reason in (("12:00 on 26 November 2026", "no UTC zone"),
                             ("noon", "no calendar date"), ("26 November 2026", "no clock time"),
                             ("by 12:00 UTC on 26 or 27 November 2026", "alternatives"),
                             ("12:00 UTC 26 November 2026, 12:30 UTC 26 November 2026",
                              "more than one")):
            with self.subTest(text=text):
                value, why = parse_deadline(text)
                self.assertIsNone(value)
                self.assertIn(reason, why)


class AdapterTests(unittest.TestCase):
    def run_case(self, name, content=None, kv=None):
        case = brief_eval.load_cases()[name]
        parsed = read_brief(BRIEFS / case["file"])
        memory = kv or store()
        registration = register(memory, parsed, upload(name), "test")
        caller = fake_caller(content or labeled_answer(parsed))
        result = extract(parsed, caller=caller)
        committed = commit(memory, registration, result)
        return memory, registration, result, committed, caller

    def test_brief_a_r1_matches_the_individuals(self):
        memory, registration, result, committed, caller = self.run_case("BriefA_R1")
        self.assertEqual(registration.assertions_before, 0)
        graph = memory.load(registration.graph)
        rows = brief_eval.graph_assertions(graph, registration.brief, "BriefA_R1")
        expected, _ = brief_eval.expected_rows(brief_eval.load_cases()["BriefA_R1"])
        score = brief_eval.compare(rows, expected)
        self.assertEqual((score["correct"], score["expected"], score["extra"]), (6, 6, 0), score)
        enemy = next(r for r in rows if r[2] == "enemyActivity")
        self.assertEqual(enemy[5], "No enemy activity is modeled.")
        literals = {o.datatype for o in graph.objects(None, UGV.typedValue)}
        self.assertIn(XSD.dateTime, literals)
        self.assertEqual(intake(memory, registration)[0]["status"], "conforms")
        # The extractor saw the fixed prompt and this brief only.
        sent = json.dumps(caller.turns)
        self.assertNotIn("MissionAlpha", sent)
        self.assertNotIn("individuals", sent.lower())
        self.assertEqual(caller.turns[-1]["content"], brief_text(read_brief(
            BRIEFS / "BriefA_R1.txt"), "headers"))

    def test_missing_terrain_is_empty_and_reported(self):
        memory, registration, result, _, _ = self.run_case("BriefAB_R1")
        self.assertEqual(json.loads(result["six_field_json"])["terrain"], [])
        graph = memory.load(registration.graph)
        self.assertEqual(len(list(graph.subjects(RDF.type, UGV.TerrainAssertion))), 0)
        outcome = intake(memory, registration)[0]
        self.assertEqual(outcome["status"], "violations")
        self.assertTrue(any(f.get("kind") == "missing_field" and f["field"] == "terrain"
                            for f in outcome["findings"]))

    def test_conflicting_deadlines_both_survive(self):
        memory, registration, *_ = self.run_case("BriefAB_R2")
        graph = memory.load(registration.graph)
        rows = brief_eval.graph_assertions(graph, registration.brief, "BriefAB_R2")
        deadlines = sorted((r[7], r[5]) for r in rows if r[2] == "missionCompletionDeadline")
        self.assertEqual(deadlines, [
            ("BriefAB_R2, paragraph 5", "2026-11-26T12:00:00+00:00"),
            ("BriefAB_R2, paragraph 7", "2026-11-26T12:30:00+00:00")])
        outcome = intake(memory, registration)[0]
        self.assertEqual([f["kind"] for f in outcome["findings"] if "kind" in f],
                         ["assertion_conflict"])
        expected, _ = brief_eval.expected_rows(brief_eval.load_cases()["BriefAB_R2"])
        self.assertEqual(brief_eval.compare(rows, expected)["correct"], 7)

    def test_ambiguous_deadline_needs_clarification(self):
        parsed = parse_brief(b"[1] Deadline\nThe mission must be complete by noon.\n", "b.txt")
        content = labels_for(parsed, {1: (["missionCompletionDeadline"], "noon")})
        memory = store()
        registration = register(memory, parsed, Upload(brief_id="B", revision="1", mission_id="M"), "test")
        committed = commit(memory, registration, extract(parsed, caller=fake_caller(content)))
        self.assertEqual(committed["clarifications"][0]["reason"], "no calendar date")
        graph = memory.load(registration.graph)
        node = next(graph.objects(registration.brief, UGV.supplies))
        self.assertEqual(graph.value(node, UGV.assertionStatus),
                         Literal(NEEDS_CLARIFICATION, datatype=XSD.string))
        self.assertEqual(graph.value(node, UGV.typedValue).datatype, XSD.string)

    def test_retry_conflict_and_label_reuse(self):
        memory, registration, result, committed, _ = self.run_case("BriefA_R1")
        triples = len(memory.load(registration.graph))
        parsed = read_brief(BRIEFS / "BriefA_R1.txt")
        retry = register(memory, parsed, upload("BriefA_R1"), "test")
        self.assertTrue(retry.existing)
        again = commit(memory, retry, result)
        self.assertFalse(again["committed"])
        self.assertEqual(again["assertions"], committed["assertions"])
        self.assertEqual(len(memory.load(registration.graph)), triples)
        changed = parse_brief((BRIEFS / "BriefA_R1.txt").read_bytes() + b"\n", "BriefA_R1.txt")
        with self.assertRaisesRegex(RevisionConflict, "new revision"):
            register(memory, changed, upload("BriefA_R1"), "test")
        with self.assertRaisesRegex(RevisionConflict, "states revision"):
            register(memory, read_brief(BRIEFS / "BriefA_R2.txt"), upload("BriefA_R1"), "other")
        reused = Upload(brief_id="BRIEF-Alpha", revision="9", mission_id="MissionAlpha",
                        revision_label="BriefA_R1")
        r9 = parse_brief(b"[1] Objective\nObserve Alpha.\n", "x.txt")
        with self.assertRaisesRegex(RevisionConflict, "already used"):
            register(memory, r9, reused, "test")

    def test_every_status_follows_the_policy(self):
        memory, registration, *_ = self.run_case("BriefA_R1")
        graph = memory.load(registration.graph)
        self.assertEqual({str(o) for o in graph.objects(None, UGV.assertionStatus)}, {ACTIVE})
        self.assertEqual(assertion_count(graph, registration.brief), 6)

    def test_isolation_with_mocked_model(self):
        def caller(turns, **kwargs):
            text = turns[-1]["content"]
            parsed = read_brief(BRIEFS / ("BriefA_R2.txt" if "11:30" in text else "BriefA_R1.txt"))
            return fake_caller(labeled_answer(parsed))(turns)

        with tempfile.TemporaryDirectory() as tmp, \
                patch("briefs.index.INDEX_ROOT", Path(tmp)), \
                patch("briefs.index.rag.embedding_model", side_effect=FakeEmbedder):
            outcome = brief_eval.isolation(store(), namespace="iso", prompt="v4",
                                           model="mock", base="mock", caller=caller)
        failed = [name for name, ok in outcome["checks"].items() if not ok]
        self.assertEqual(failed, [], outcome)


class FakeEmbedder:
    """Bag-of-words vectors so retrieval runs without the embedding model."""
    max_seq_length = 512

    def __init__(self):
        self.tokenizer = lambda text: {"input_ids": text.split()}

    def encode(self, texts, **kwargs):
        import numpy as np
        vocabulary = ["deadline", "complete", "mission", "11:30:00z", "12:00:00z", "alpha",
                      "enemy", "terrain", "rover01", "traffic"]
        rows = []
        for text in texts:
            words = text.lower().replace(".", " ").split()
            row = np.array([float(sum(v in w for w in words)) for v in vocabulary]) + 1e-3
            rows.append(row / np.linalg.norm(row))
        return np.array(rows)


class UploadTests(unittest.TestCase):
    def test_metadata_is_validated_on_construction(self):
        good = Upload(brief_id="BRIEF-Alpha", revision="1", mission_id="MissionAlpha")
        self.assertEqual(good.label, "BRIEF-Alpha_R1")
        bad = [{"brief_id": "brief one"}, {"brief_id": "x:y"}, {"revision": 1},
               {"mission_id": ""}, {"revision_label": "-R1"}, {"brief_id": "a" * 64},
               {"extra": "field"}]
        for change in bad:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Upload(**{"brief_id": "B", "revision": "1", "mission_id": "M", **change})
        with self.assertRaises(ValidationError):
            good.brief_id = "other"  # frozen
        # With a valid label, the ID patterns alone must reject these (anchored match).
        for change in ({"brief_id": "brief one"}, {"mission_id": "../x"}, {"revision": "a b"}):
            with self.subTest(change=change), self.assertRaises(ValidationError):
                Upload(**{"brief_id": "B", "revision": "1", "mission_id": "M",
                          "revision_label": "B_R1", **change})


class StartTimeTests(unittest.TestCase):
    """missionStartTime (prompt v4): start times get their own field, never the deadline."""

    BRIEF = (BRIEFS / "BriefA_R1.txt").read_bytes() + (
        b"\n[7] Departure\nRover01 departs at 10:30 UTC on 26 November 2026.\n")

    def test_regroup_keeps_start_and_deadline_apart(self):
        content = json.dumps({"sentences": [
            {"paragraph": 1, "evidence": "Rover01 departs at 10:30 UTC on 26 November 2026.",
             "fields": ["missionStartTime", "support"], "deadline": "",
             "start": "10:30 UTC on 26 November 2026"}]})
        fields, _ = regroup(content, SentenceLabelsV4)
        fields = json.loads(fields)
        self.assertEqual(fields["missionStartTime"][0]["value"], "10:30 UTC on 26 November 2026")
        self.assertEqual(fields["support"][0]["value"],
                         "Rover01 departs at 10:30 UTC on 26 November 2026.")
        self.assertEqual(fields["missionCompletionDeadline"], [])

    def test_start_time_is_typed_and_does_not_affect_intake(self):
        parsed = parse_brief(self.BRIEF, "BriefA_R1.txt")
        answer = json.loads(labeled_answer(parse_brief(
            (BRIEFS / "BriefA_R1.txt").read_bytes(), "BriefA_R1.txt")))["sentences"]
        answer.append({"paragraph": 7, "evidence": "Rover01 departs at 10:30 UTC on 26 November 2026.",
                       "fields": ["missionStartTime"], "deadline": "",
                       "start": "10:30 UTC on 26 November 2026"})
        memory = store()
        registration = register(memory, parsed, upload("BriefA_R1"), "test")
        commit(memory, registration, extract(parsed, caller=fake_caller(json.dumps({"sentences": answer}))))
        graph = memory.load(registration.graph)
        rows = brief_eval.graph_assertions(graph, registration.brief, "BriefA_R1")
        start = [r for r in rows if r[2] == "missionStartTime"]
        self.assertEqual(start, [("BriefA_R1", "MissionAlpha", "missionStartTime", "TimeAndDeadlines",
                                  "dateTime", "2026-11-26T10:30:00+00:00", "active",
                                  "BriefA_R1, paragraph 7")])
        self.assertEqual(len([r for r in rows if r[2] == "missionCompletionDeadline"]), 1)
        self.assertEqual(intake(memory, registration)[0]["status"], "conforms")

    def test_six_field_prompts_need_no_start_key(self):
        parsed = read_brief(BRIEFS / "BriefA_R1.txt")
        result = verify(parsed, json.dumps({f.name: [] for f in FIELDS}))
        self.assertEqual(result.schema_errors, [])

    def test_recorded_prompts_are_unchanged(self):
        # Fingerprints of the prompts behind docs/testing/brief-extraction-results.md.
        self.assertEqual(prompt_fingerprint("v1")[:12], "8c4e6d2d95f1")
        self.assertEqual(prompt_fingerprint("v2")[:12], "36e9487716fc")
        self.assertEqual(prompt_fingerprint("v3")[:12], "a429eb35a1c6")


class CoverageTests(unittest.TestCase):
    def test_every_ontology_property_has_one_producer(self):
        self.assertEqual(set(PROPERTY_COVERAGE), ontology_properties(SCHEMA))

    def test_fields_match_ontology_classes_and_individual_factors(self):
        reference = Graph().parse(brief_eval.INDIVIDUALS)
        names = {str(o) for o in reference.objects(None, UGV.factorName)}
        for spec in FIELDS:
            self.assertIn((spec.assertion_class, None, None), SCHEMA)
            self.assertIn(spec.factor_name, names)
            used = {str(reference.value(a, UGV.field))
                    for a in reference.subjects(RDF.type, spec.assertion_class)}
            self.assertEqual(used, {spec.name})

    def test_prompts_name_the_six_fields_and_no_scenario_content(self):
        for version in PROMPTS:
            text = json.dumps(messages(read_brief(BRIEFS / "BriefA_R1.txt"), version)[:-1])
            for spec in FIELDS:
                self.assertIn(spec.name, text)
            for word in ("Alpha", "Rover01", "staging", "2026"):
                self.assertNotIn(word, text, f"{version} fixed turns mention {word}")


class UnconstrainedOutputTests(unittest.TestCase):
    """The RKLLM NPU server cannot enforce the JSON schema, so output may be wrapped."""

    def test_json_payload(self):
        obj = '{"sentences": []}'
        self.assertEqual(json_payload(obj), obj)
        self.assertEqual(json_payload(f"```json\n{obj}\n```"), obj)
        self.assertEqual(json_payload(f"```\n{obj}```"), obj)
        self.assertEqual(json_payload(f"Here is the JSON:\n{obj}\nDone."), obj)
        for bad in ("", "no json here", '{"sentences": [', "```json\n{oops}\n```"):
            self.assertEqual(json_payload(bad), bad)

    def test_fenced_output_commits_the_same_assertions(self):
        parsed = read_brief(BRIEFS / brief_eval.load_cases()["BriefA_R1"]["file"])
        answer = labeled_answer(parsed)
        clean = AdapterTests().run_case("BriefA_R1", answer)[2]
        fenced = AdapterTests().run_case("BriefA_R1", f"```json\n{answer}\n```")[2]
        self.assertEqual(fenced["six_field_json"], clean["six_field_json"])
        self.assertEqual(len(fenced["verification"].accepted), 6)
        self.assertFalse(fenced["verification"].schema_errors)


if __name__ == "__main__":
    unittest.main()
