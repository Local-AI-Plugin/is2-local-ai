"""Operator review: the pause after verify, the commit gate and operator provenance.

Mocked model and in-memory store, as in test_brief_pipeline; the real planner runs
after commit.
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rdflib import Literal, URIRef

import briefs.pipeline as brief_pipeline
from briefs.fields import EXTRACTED_FIELDS
from briefs.pipeline import Deps, review_status, run_sequential
from briefs.rdf import B
from briefs.review import Review, ReviewError
from kg.namespaces import UGV
from planner.inspection import S
from tests.test_brief_extraction import BRIEFS, FakeEmbedder, store
from tests.test_brief_pipeline import model_for

ALL_FIELDS = [f.name for f in EXTRACTED_FIELDS]


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for target, value in (("EXPORTS", root / "exports"), ("RUNS", root / "runs")):
            patcher = patch.object(brief_pipeline, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        embedder = patch("briefs.index.rag.embedding_model", side_effect=FakeEmbedder)
        embedder.start()
        self.addCleanup(embedder.stop)
        self.addCleanup(self.tmp.cleanup)
        self.store = store()
        path = BRIEFS / "BriefA_R1.txt"
        self.deps = Deps(store=self.store, caller=model_for(path), index_root=root / "index")
        self.state = run_sequential(
            {"file": str(path), "brief_id": "BRIEF-Alpha", "revision": "1",
             "mission_id": "MissionAlpha", "label": "BriefA_R1", "snapshot": str(S.Snapshot1030),
             "namespace": "test", "model": "mock", "prompt": "v4", "run_id": "review",
             "review": True, "completed": []}, self.deps)
        self.review = Review.load(self.state["review_file"])

    def entry(self, field):
        return next(e for e in self.review.entries if e.field == field and not e.removed)

    def check(self):
        return review_status(self.state, self.deps, self.review)

    def commit_and_resume(self):
        for name in ALL_FIELDS:
            self.review.confirm(name)
        checked, gate = self.check()
        self.assertFalse(gate["locked"], gate)
        self.review.committed = True
        self.review.save(self.state["review_file"])
        state = {**self.state, "status": None}
        return run_sequential(state, self.deps, start="stage")

    def staging(self):
        return self.store.load(self.state["staging_graph"])

    def test_run_pauses_after_verify_without_writing_assertions(self):
        self.assertEqual(self.state["status"], "awaiting_review")
        self.assertEqual(self.state["completed"][-1], "verify")
        brief = URIRef(self.state["revision_iri"])
        self.assertEqual(list(self.staging().objects(brief, UGV.supplies)), [])
        self.assertEqual(sorted({e.field for e in self.review.entries}),
                         sorted(ALL_FIELDS[:6]))

    def test_commit_is_locked_until_every_field_is_confirmed(self):
        checked, gate = self.check()
        self.assertEqual(checked["blocking"], [])
        self.assertEqual(gate["reasons"], ["Confirm 7 more fields"])
        for name in ALL_FIELDS[:-1]:
            self.review.confirm(name)
        self.assertEqual(self.check()[1]["reasons"], ["Confirm 1 more field"])
        self.review.confirm(ALL_FIELDS[-1])  # the optional start time, with no value
        self.assertFalse(self.check()[1]["locked"])

    def test_edit_clears_only_that_fields_confirmation(self):
        for name in ALL_FIELDS:
            self.review.confirm(name)
        self.review.edit(self.entry("terrain").id, "The surfaces are level gravel.")
        self.assertEqual(self.review.unconfirmed(), ["terrain"])

    def test_unparseable_deadline_blocks_commit(self):
        self.review.edit(self.entry("missionCompletionDeadline").id, "noon tomorrow")
        checked, gate = self.check()
        self.assertTrue(gate["locked"])
        self.assertIn("Fix 1 blocking result", gate["reasons"])
        self.assertIn("missionCompletionDeadline",
                      " ".join(r["explanation"] for r in checked["blocking"]))
        self.assertEqual([c["field"] for c in checked["clarifications"]],
                         ["missionCompletionDeadline"])

    def test_objective_naming_no_known_area_blocks_commit(self):
        self.review.edit(self.entry("objectives").id, "Observe Charlie and return to staging.")
        checked, _ = self.check()
        self.assertEqual([r["detail"] for r in checked["blocking"]], ["unlinked_objective"])

    def test_removing_the_only_deadline_reports_it_missing(self):
        self.review.remove(self.entry("missionCompletionDeadline").id)
        checked, _ = self.check()
        self.assertTrue(any("missionCompletionDeadline" in r["explanation"]
                            for r in checked["blocking"]))

    def test_preview_writes_nothing(self):
        before = len(self.staging())
        self.check()
        self.assertEqual(len(self.staging()), before)

    def test_committed_review_records_operator_provenance_and_plans(self):
        terrain = self.entry("terrain")
        self.review.edit(terrain.id, "Marked inspection surfaces are level and dry.")
        self.review.add("missionStartTime", "2026-11-26T09:00:00Z")
        state = self.commit_and_resume()
        self.assertEqual(state["status"], "feasible", state)

        graph = self.staging()
        brief = URIRef(state["revision_iri"])
        by_status = {}
        for node in graph.objects(brief, UGV.supplies):
            by_status.setdefault(str(graph.value(node, UGV.assertionStatus)), []).append(node)
        (original,) = by_status["superseded"]
        self.assertEqual(str(graph.value(original, UGV.typedValue)), terrain.extracted)
        operator = graph.value(original, B.supersededBy)
        self.assertEqual(str(graph.value(operator, UGV.assertionStatus)), "active")
        self.assertEqual(graph.value(operator, B.enteredBy), Literal("operator"))
        self.assertEqual(str(graph.value(operator, UGV.sourceLocation)),
                         "Operator entry; see BriefA_R1, paragraph 3")
        start = [n for n in by_status["active"]
                 if str(graph.value(n, UGV.field)) == "missionStartTime"]
        self.assertEqual(str(graph.value(start[0], UGV.sourceLocation)), "Operator entry")
        review_node = URIRef(f"{brief}:review")
        self.assertEqual(sorted(map(str, graph.objects(review_node, B.confirmedField))),
                         sorted(ALL_FIELDS))

        intake = (Path(state["exports"][0]).parent / "intake-report.md").read_text(encoding="utf-8")
        self.assertIn("| terrain | Marked inspection surfaces are level and dry. | active | "
                      "Operator entry; see BriefA_R1, paragraph 3 |", intake)
        self.assertIn("| terrain | Marked inspection surfaces are level. | superseded |", intake)

    def test_stage_refuses_an_uncommitted_review(self):
        state = run_sequential({**self.state, "status": None}, self.deps, start="stage")
        self.assertEqual(state["status"], "error")
        self.assertIn("not been committed", state["error"])

    def test_committed_review_cannot_change(self):
        self.review.committed = True
        with self.assertRaises(ReviewError):
            self.review.edit(self.entry("terrain").id, "x")
        with self.assertRaises(ReviewError):
            self.review.edit(self.entry("terrain").id, "  ")


if __name__ == "__main__":
    unittest.main()
