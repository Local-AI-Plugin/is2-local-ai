"""Evaluate brief extraction against the Scenario 1 individuals and hand-checked keys.

Each case starts from an empty mission data graph: a fresh staging graph per run
(urn:is2:graph:staging:<namespace>:<briefId>:r<rev>). Only the schema graph may
already hold data. The brief is parsed once, registered, extracted by the local
model, verified, committed, intake-checked and then compared with its key.
The reference RDF and keys are read only in the comparison step.

  python -m briefs.evaluate run                       # all cases, prompt v3, Fuseki
  python -m briefs.evaluate run BriefA_R1 --prompt v1
  python -m briefs.evaluate run --store memory        # no Fuseki
  python -m briefs.evaluate isolation                 # revision isolation, retry, conflict
  python -m briefs.evaluate coverage                  # print the property coverage table

Assertions are compared by revision, subject, field, factor, typed value, status
and source. RDF identifiers are ignored. Results are appended to
logs/brief_eval.jsonl and printed as a table.
"""

import argparse
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path

from rdflib import Graph, RDF, URIRef, XSD

from briefs.documents import normalize, read_brief
from briefs.extraction import DEFAULT_MODEL, DEFAULT_PROMPT, extract, ollama_base
from briefs.fields import FIELD_BY_NAME, FIELDS, START_TIME, coverage_markdown
from briefs.rdf import (B, FusekiBriefStore, MemoryBriefStore, Upload, assertion_count, commit,
                       intake, register)
from kg.client import ROOT, SCHEMA_GRAPH
from kg.namespaces import UGV

BRIEFS = ROOT / "data" / "briefs"
CASES = BRIEFS / "cases.json"
DOCS = ROOT.parents[1] / "docs" / "knowledge"
ONTOLOGY = DOCS / "UGV_Mission_Planning_Ontology.rdf"
INDIVIDUALS = DOCS / "UGV_Scenario_1_Individuals.rdf"
LOG = ROOT / "logs" / "briefs.evaluate.jsonl"


def load_cases():
    return {k: v for k, v in json.loads(CASES.read_text(encoding="utf-8")).items()
            if not k.startswith("_")}


def upload_for(case):
    return Upload(brief_id=case["brief_id"], revision=case["revision"],
                  mission_id=case["mission_id"], revision_label=case["label"])


def value_key(literal_or_text, datatype=None):
    """Typed value in comparable form: UTC ISO string for dateTime, canonical text else."""
    if hasattr(literal_or_text, "datatype"):
        datatype = literal_or_text.datatype
        if datatype == XSD.dateTime:
            value = literal_or_text.toPython()
            return "dateTime", value.astimezone(timezone.utc).isoformat()
        return "string", normalize(str(literal_or_text))
    if datatype == "dateTime":
        return "dateTime", datetime.fromisoformat(literal_or_text).astimezone(timezone.utc).isoformat()
    return "string", normalize(literal_or_text)


def graph_assertions(graph, brief, label):
    """Normalized assertions a brief revision supplies."""
    rows = []
    for node in graph.objects(brief, UGV.supplies):
        mission = graph.value(node, UGV.isAbout)
        factor = graph.value(node, UGV.concernsFactor)
        datatype, value = value_key(graph.value(node, UGV.typedValue))
        rows.append((label, str(graph.value(mission, UGV.missionId)),
                     str(graph.value(node, UGV.field)), str(graph.value(factor, UGV.factorName)),
                     datatype, value, str(graph.value(node, UGV.assertionStatus)),
                     str(graph.value(node, UGV.sourceLocation))))
    return rows


def key_assertions(case, entries):
    rows = []
    for field, paragraph, value in entries:
        spec = FIELD_BY_NAME[field]
        datatype, text = value_key(value, "dateTime" if spec.datatype == XSD.dateTime else None)
        rows.append((case["label"], case["mission_id"], field, spec.factor_name, datatype, text,
                     "active", f"{case['label']}, paragraph {paragraph}"))
    return rows


def expected_rows(case):
    """The answer key as normalized rows. Read only after extraction is committed."""
    if case["key"] != "individuals":
        return key_assertions(case, case["key"]), key_assertions(case, case.get("allowed", []))
    reference = Graph().parse(INDIVIDUALS)
    briefs = [b for b in reference.subjects(RDF.type, UGV.MissionBrief)
              if str(reference.value(b, UGV.briefId)) == case["brief_id"]
              and str(reference.value(b, UGV.revision)) == case["revision"]]
    if len(briefs) != 1:
        raise ValueError(f"Expected one reference brief for {case['label']}")
    label = str(briefs[0]).rsplit("#", 1)[1]
    return graph_assertions(reference, briefs[0], label), []


def compare(actual, expected, allowed=()):
    """Exact matches, then classify the rest as misclassified, wrongly sourced,
    wrong value, missing or extra."""
    actual, expected = Counter(actual), Counter(expected)
    correct = actual & expected
    extra, missing = list((actual - correct).elements()), list((expected - correct).elements())
    findings = []

    def pair(test, kind):
        for got in list(extra):
            for want in list(missing):
                if test(got, want):
                    findings.append({"kind": kind, "got": got, "expected": want})
                    extra.remove(got)
                    missing.remove(want)
                    break

    # Indexes: 2 field, 3 factor, 4 datatype, 5 value, 6 status, 7 source
    pair(lambda g, w: g[2] == w[2] and g[4:7] == w[4:7] and g[7] != w[7], "incorrect source")
    pair(lambda g, w: g[2] != w[2] and g[4:6] == w[4:6] and g[7] == w[7], "misclassified")
    pair(lambda g, w: g[2] == w[2] and g[7] == w[7] and g[4:7] != w[4:7], "wrong value or status")
    allowed = Counter(allowed)
    for got in extra:
        if allowed[got]:
            allowed[got] -= 1
            findings.append({"kind": "allowed extra", "got": got})
        else:
            findings.append({"kind": "extra", "got": got})
    findings += [{"kind": "missing", "expected": want} for want in missing]
    kinds = Counter(f["kind"] for f in findings)
    return {"correct": sum(correct.values()), "expected": sum(expected.values()),
            "missing": kinds["missing"], "extra": kinds["extra"],
            "misclassified": kinds["misclassified"], "incorrect_source": kinds["incorrect source"],
            "wrong_value": kinds["wrong value or status"], "allowed_extra": kinds["allowed extra"],
            "findings": findings}


def has_start_field(prompt):
    from briefs.extraction import PROMPTS
    from briefs.fields import SentenceLabelsV4
    return PROMPTS[prompt].response_model is SentenceLabelsV4


def make_store(kind):
    if kind == "memory":
        return MemoryBriefStore({SCHEMA_GRAPH: Graph().parse(ONTOLOGY)})
    store = FusekiBriefStore()
    if len(store.load(SCHEMA_GRAPH)) == 0:
        # Only the ontology; Scenario 1 individuals are never loaded by the evaluation.
        store.save(SCHEMA_GRAPH, Graph().parse(ONTOLOGY))
    return store


def server_info(model, base):
    import briefs.extraction as brief_extraction
    try:
        return brief_extraction.rag.server_info(base, model)
    except Exception as exc:  # noqa: BLE001 - recorded, not fatal for mocked runs
        return {"server_info_error": str(exc)}


def acceptance(case, raw_fields, rows, intake_result):
    """Case-specific checks from the handoff acceptance table."""
    expect, checks = case.get("expect", {}), {}
    if "intake" in expect:
        checks["intake status"] = intake_result["status"] == expect["intake"]
    findings = intake_result.get("findings", [])
    for field in expect.get("missing_fields", []):
        checks[f"{field} list empty in model output"] = raw_fields.get(field) == []
        checks[f"zero {field} assertions in RDF"] = not any(r[2] == field for r in rows)
        checks[f"intake reports missing {field}"] = any(
            f.get("kind") == "missing_field" and f.get("field") == field for f in findings)
    if "conflicts" in expect:
        deadlines = sorted(r[7] for r in rows if r[2] == "missionCompletionDeadline")
        checks["both deadlines kept with own sources"] = len(set(deadlines)) >= 2
        checks["intake reports the conflict"] = sum(
            f.get("kind") == "assertion_conflict" for f in findings) == expect["conflicts"]
    return checks


def run_case(name, case, store, *, namespace, prompt, model, base, caller=None):
    parsed = read_brief(BRIEFS / case["file"])
    registration = register(store, parsed, upload_for(case), namespace)
    empty_at_start = registration.assertions_before == 0 and not registration.existing
    kwargs = {"caller": caller} if caller else {}
    extraction = extract(parsed, model=model, prompt_version=prompt, base=base, **kwargs)
    committed = commit(store, registration, extraction, server=server_info(model, base))
    graph = store.load(registration.graph)
    rows = graph_assertions(graph, registration.brief, case["label"])
    intake_result, _ = intake(store, registration)
    expected, allowed = expected_rows(case)
    if not has_start_field(prompt):
        # Prompts without missionStartTime are not scored on it.
        expected = [r for r in expected if r[2] != START_TIME.name]
        allowed = [r for r in allowed if r[2] != START_TIME.name]
    score = compare(rows, expected, allowed)
    raw_fields = json.loads(extraction["six_field_json"]) if extraction["six_field_json"].startswith("{") else {}
    checks = {"mission data graph empty at start": empty_at_start,
              **acceptance(case, raw_fields, rows, intake_result)}
    response = extraction["response"]
    return {
        "case": name, "held_out": case.get("held_out_for") == prompt, "graph": registration.graph,
        "brief": str(registration.brief), "document_sha256": parsed.sha256,
        "prompt_version": prompt, "prompt_sha256": extraction["prompt_sha256"],
        "model": model, "request": response.get("request"), "seconds": response.get("seconds"),
        "usage": response.get("usage"), "finish_reason": response.get("finish_reason"),
        "thinking_present": response.get("thinking_present"),
        "raw_output": response["content"], "verification": extraction["verification"].as_dict(),
        "coverage": extraction["coverage"], "committed": committed,
        "assertions_in_rdf": assertion_count(graph, registration.brief),
        "intake": {"status": intake_result["status"],
                   "findings": [{k: f.get(k) for k in ("kind", "field", "message")}
                                for f in intake_result.get("findings", [])]},
        "score": score, "checks": checks,
    }


def summary_table(results):
    lines = ["| Case | Prompt | Correct | Missing | Extra | Miscl. | Bad source | Wrong value "
             "| Rejected | Intake | Checks | Seconds |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        s = r["score"]
        failed = [k for k, ok in r["checks"].items() if not ok]
        lines.append(
            f"| {r['case']}{' (held out)' if r['held_out'] else ''} | {r['prompt_version']} "
            f"| {s['correct']}/{s['expected']} | {s['missing']} | {s['extra']} "
            f"| {s['misclassified']} | {s['incorrect_source']} | {s['wrong_value']} "
            f"| {len(r['verification']['rejected'])} | {r['intake']['status']} "
            f"| {'pass' if not failed else 'FAIL: ' + '; '.join(failed)} | {r['seconds']} |")
    return "\n".join(lines)


def isolation(store, *, namespace, prompt, model, base, caller=None):
    """Revision isolation, retry without duplicates, and a revision conflict."""
    import briefs.index as brief_index
    from briefs.extraction import messages
    from briefs.rdf import RevisionConflict

    cases = load_cases()
    r1_case, r2_case = cases["BriefA_R1"], cases["BriefA_R2"]
    r1 = read_brief(BRIEFS / r1_case["file"])
    r2 = read_brief(BRIEFS / r2_case["file"])
    kwargs = {"caller": caller} if caller else {}
    checks, notes = {}, {}

    reg1 = register(store, r1, upload_for(r1_case), namespace)
    commit(store, reg1, extract(r1, model=model, prompt_version=prompt, base=base, **kwargs))
    before = len(store.load(reg1.graph))

    # Retry the identical upload: registration and commit both report existing records.
    retry = register(store, r1, upload_for(r1_case), namespace)
    again = commit(store, retry, extract(r1, model=model, prompt_version=prompt, base=base, **kwargs))
    checks["retry is recognized as the same revision"] = retry.existing
    checks["retry commits nothing"] = not again["committed"]
    checks["retry adds no triples"] = len(store.load(reg1.graph)) == before

    # A changed document under the same revision is refused.
    changed = replace(r1, sha256="0" * 64)
    try:
        register(store, changed, upload_for(r1_case), namespace)
        checks["changed document under same revision is refused"] = False
    except RevisionConflict as exc:
        checks["changed document under same revision is refused"] = True
        notes["revision conflict"] = str(exc)

    # The edited deadline is a distinct revision with its own passages.
    reg2 = register(store, r2, upload_for(r2_case), namespace)
    turns = messages(r2, prompt)
    user_text = turns[-1]["content"]
    checks["edited brief is a distinct revision and graph"] = (
        reg2.brief != reg1.brief and reg2.graph != reg1.graph)
    checks["new revision records it supersedes the earlier one"] = reg1.brief in reg2.supersedes
    checks["extraction input holds only the new revision's text"] = (
        "11:30:00Z" in user_text and "12:00:00Z" not in user_text)
    result2 = extract(r2, model=model, prompt_version=prompt, base=base, **kwargs)
    commit(store, reg2, result2)
    g1, g2 = store.load(reg1.graph), store.load(reg2.graph)
    d1 = [r for r in graph_assertions(g1, reg1.brief, "BriefA_R1") if r[2] == "missionCompletionDeadline"]
    d2 = [r for r in graph_assertions(g2, reg2.brief, "BriefA_R2") if r[2] == "missionCompletionDeadline"]
    checks["new revision deadline is 11:30 UTC"] = [r[5] for r in d2] == ["2026-11-26T11:30:00+00:00"]
    checks["earlier revision still holds its 12:00 deadline"] = [r[5] for r in d1] == ["2026-11-26T12:00:00+00:00"]
    checks["earlier evidence passage is inspectable"] = any(
        "12:00:00Z" in str(t) for t in g1.objects(None, B.text))

    # Retrieval for each revision returns only that revision's passages.
    index_root = brief_index.INDEX_ROOT / namespace
    brief_index.build(reg1.brief, "BriefA_R1", r1, root=index_root)
    brief_index.build(reg2.brief, "BriefA_R2", r2, root=index_root)
    hits = brief_index.search(reg2.brief, "When must the mission be complete?", k=6, root=index_root)
    checks["retrieval for the new revision returns only its passages"] = all(
        h["revision"] == str(reg2.brief) for h in hits)
    checks["top retrieval hit is the edited deadline"] = "11:30:00Z" in hits[0]["text"]
    notes["retrieval"] = [{k: h[k] for k in ("revision_label", "paragraph", "text", "score")}
                          for h in hits[:3]]
    return {"checks": checks, "notes": notes}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["run", "isolation", "coverage"])
    parser.add_argument("cases", nargs="*")
    parser.add_argument("--prompt", default=DEFAULT_PROMPT)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--store", choices=["fuseki", "memory"], default="fuseki")
    parser.add_argument("--namespace", help="staging graph namespace (default: eval-<UTC time>)")
    parser.add_argument("--out", type=Path, help="also write the results JSON here")
    args = parser.parse_args()
    if args.command == "coverage":
        print(coverage_markdown())
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    namespace = args.namespace or f"eval-{stamp}"
    store, base = make_store(args.store), ollama_base()
    record = {"timestamp_utc": stamp, "namespace": namespace, "store": args.store,
              "model": args.model, **server_info(args.model, base), "prompt": args.prompt}
    if args.command == "isolation":
        record["isolation"] = isolation(store, namespace=namespace, prompt=args.prompt,
                                        model=args.model, base=base)
        for name, ok in record["isolation"]["checks"].items():
            print(f"{'PASS' if ok else 'FAIL'}  {name}")
    else:
        cases = load_cases()
        names = args.cases or list(cases)
        results = []
        for name in names:
            result = run_case(name, cases[name], store, namespace=namespace,
                              prompt=args.prompt, model=args.model, base=base)
            results.append(result)
            print(summary_table([result]).splitlines()[-1], flush=True)
        record["results"] = results
        print()
        print(summary_table(results))
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    if args.out:
        args.out.write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str),
                            encoding="utf-8")


if __name__ == "__main__":
    main()
