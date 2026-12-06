"""Render intake-report.md, coa.md and candidate-report.md from persisted records.

Every value comes from a graph read back from the store: the staging graph (brief,
passages, extraction run, assertions, derivation, intake reports), the draft
version's graph (plan, pinned input, candidate report) and the drafts index.
Nothing is rendered from in-memory planner results.
"""

import json

from rdflib import RDF, URIRef

from briefs.rdf import B
from kg.client import DRAFT_INDEX_GRAPH
from planner.inspection import P
from kg.namespaces import UGV

COVERAGE_LIMITS = [
    "Deadline presence and single value are checked at intake.",
    "Deadline feasibility is unresolved: no duration estimates are modeled.",
    "Energy is outside the current model; the snapshot's energy reading is not used.",
    "Readiness readings are assumed to persist through the plan.",
]


def cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ") if value is not None else ""


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return lines


def results(graph, report):
    rows = []
    for result in graph.objects(report, UGV.containsResult):
        detail = []
        if (result, RDF.type, UGV.MissingFieldResult) in graph:
            detail.append(f"missing field: {graph.value(result, UGV.missingField)}")
        for assertion in sorted(graph.objects(result, UGV.conflictingAssertions), key=str):
            detail.append(f"{graph.value(assertion, UGV.typedValue)} "
                          f"({graph.value(assertion, UGV.sourceLocation)}: "
                          f"\"{graph.value(assertion, B.evidence)}\")")
        rows.append((str(graph.value(result, UGV.checkName)), str(graph.value(result, UGV.outcome)),
                     str(graph.value(result, UGV.explanation)), "; ".join(detail)))
    order = {"violation": 0, "error": 1, "unresolved": 2, "pass": 3}
    return sorted(rows, key=lambda r: (order.get(r[1], 4), r[0], r[2]))


def latest_intake_report(staging, brief):
    reports = list(staging.subjects(UGV.checkedBriefRevision, brief))
    return max(reports, key=lambda r: str(staging.value(r, UGV.checkedAt))) if reports else None


def intake_report(staging, brief, report=None):
    report = report or latest_intake_report(staging, brief)
    document = staging.value(brief, B.sourceDocument)
    run = staging.value(None, B.extractionOf, brief)
    lines = [f"# Intake report: {staging.value(brief, B.revisionLabel)}", ""]
    lines += table(["Record", "Value"], [
        ("Brief revision", f"`{brief}`"),
        ("Brief ID / revision", f"{staging.value(brief, UGV.briefId)} / {staging.value(brief, UGV.revision)}"),
        ("Source document", f"{staging.value(document, B.fileName)} "
                            f"({staging.value(document, B.mediaType)})"),
        ("Document SHA-256", f"`{staging.value(brief, B.documentHash)}`"),
        ("Supersedes", ", ".join(f"`{s}`" for s in staging.objects(brief, B.supersedes)) or "none"),
        ("Extraction", f"{staging.value(run, B.model)}, prompt {staging.value(run, B.promptVersion)} "
                       f"(`{str(staging.value(run, B.promptSha256))[:12]}`)" if run else "none"),
        ("Intake report", f"`{report}`" if report else "not run"),
        ("Checked at", staging.value(report, UGV.checkedAt) if report else ""),
    ])
    if report is not None:
        outcomes = {r[1] for r in results(staging, report)}
        verdict = "blocked" if outcomes & {"violation", "error"} else "passed"
        lines += ["", f"**Intake {verdict}.** Coverage: {staging.value(report, UGV.checkCoverage)}.",
                  "", "## Results", ""]
        lines += table(["Check", "Outcome", "Explanation", "Detail"], results(staging, report))
    lines += ["", "## Brief assertions", ""]
    rows = []
    for assertion in staging.objects(brief, UGV.supplies):
        rows.append((str(staging.value(assertion, UGV.field)),
                     str(staging.value(assertion, UGV.typedValue)),
                     str(staging.value(assertion, UGV.assertionStatus)),
                     str(staging.value(assertion, UGV.sourceLocation)),
                     str(staging.value(assertion, B.evidence))))
    lines += table(["Field", "Typed value", "Status", "Source", "Evidence"], sorted(rows))
    if run is not None:
        verification = json.loads(str(staging.value(run, B.verification)))
        coverage = json.loads(str(staging.value(run, B.coverage)))
        lines += ["", "## Extraction checks", ""]
        if verification["rejected"]:
            lines += table(["Field", "Rejected because", "Model entry"],
                           [(r["field"], r["reason"], json.dumps(r["entry"])[:160])
                            for r in verification["rejected"]])
        else:
            lines.append("No extracted record was rejected.")
        uncited = coverage.get("uncited_sentences", [])
        lines += ["", "Brief sentences not used by any assertion: "
                  + ("; ".join(f"[{s['paragraph']}] {s['sentence']}" for s in uncited) or "none")]
    derivation = URIRef(f"{brief}:derivation")
    findings = list(staging.subjects(B.findingOf, derivation))
    if findings:
        lines += ["", "## Mission builder findings", ""]
        lines += table(["Kind", "Blocking", "Message"],
                       [(str(staging.value(f, B.kind)), str(staging.value(f, B.blocking)),
                         str(staging.value(f, B.message))) for f in findings])
    return "\n".join(lines) + "\n"


def ordered_steps(draft, plan):
    steps = list(draft.objects(plan, UGV.containsStep))
    after = {draft.value(s, UGV.dependsOn): s for s in steps}
    current = next((s for s in steps if draft.value(s, UGV.dependsOn) is None), None)
    ordered = []
    while current is not None and current not in ordered:
        ordered.append(current)
        current = after.get(current)
    return ordered + sorted(set(steps) - set(ordered), key=str)


def local(node):
    return str(node).rsplit("#", 1)[-1] if node is not None else ""


def coa(draft, index, version):
    version = URIRef(version)
    plan = draft.value(version, UGV.specifiesPlan)
    mission = draft.value(None, UGV.hasCandidate, draft.value(version, UGV.versionOf))
    lines = [f"# Course of action: {draft.value(mission, UGV.missionId)}", ""]
    lines += table(["Record", "Value"], [
        ("Draft version", f"`{version}`"),
        ("Mission", f"`{mission}`"),
        ("Brief revision", f"`{draft.value(version, P.briefRevision)}`"),
        ("Planning baseline", f"`{draft.value(version, UGV.planningBaseline)}`"),
        ("Candidate status", index.value(version, P.candidateStatus)),
        ("Review status", f"{index.value(version, P.reviewStatus)} (approval is a separate human action)"),
        ("Candidate report", f"`{draft.value(version, UGV.hasCandidateReport)}`"),
    ])
    lines += ["", "## Steps", ""]
    rows = []
    for position, step in enumerate(ordered_steps(draft, plan), 1):
        if (step, RDF.type, UGV.PlannedMovement) in draft:
            action = (f"Move from {local(draft.value(step, UGV.movementOrigin))} "
                      f"to {local(draft.value(step, UGV.movementDestination))}")
        else:
            action = f"Observe {local(draft.value(step, UGV.observationSite))}"
        task = draft.value(step, UGV.usesSpecification)
        rows.append((position, action, draft.value(task, UGV.taskName),
                     local(draft.value(step, UGV.dependsOn)) or "start"))
    lines += table(["#", "Step", "Task specification", "After"], rows)
    lines += ["", "## Objectives", ""]
    lines += [f"- {draft.value(o, UGV.desiredCondition)} (area {local(draft.value(o, UGV.objectiveArea))})"
              for o in sorted(draft.objects(mission, UGV.hasObjective), key=str)]
    return "\n".join(lines) + "\n"


def candidate_report(draft, version):
    version = URIRef(version)
    report = draft.value(version, UGV.hasCandidateReport)
    lines = [f"# Candidate report", ""]
    lines += table(["Record", "Value"], [
        ("Candidate report", f"`{report}`"),
        ("Checked version", f"`{draft.value(report, UGV.checkedVersion)}`"),
        ("Intake report", f"`{draft.value(version, P.intakeReport)}`"),
        ("Checked at", draft.value(report, UGV.checkedAt)),
        ("Coverage", draft.value(report, UGV.checkCoverage)),
    ])
    lines += ["", "## Results", ""]
    lines += table(["Check", "Outcome", "Explanation", "Detail"], results(draft, report))
    unresolved = [r for r in results(draft, report) if r[1] == "unresolved"]
    lines += ["", "## Unresolved findings", ""]
    lines += [f"- {r[0]}: {r[2]}" for r in unresolved] or ["- none"]
    lines += ["", "## Coverage limits", ""] + [f"- {limit}" for limit in COVERAGE_LIMITS]
    return "\n".join(lines) + "\n"


def export(store, directory, *, staging_graph, brief, version=None):
    """Write the reports for one run and return their paths."""
    directory.mkdir(parents=True, exist_ok=True)
    staging = store.load(staging_graph)
    written = {"intake-report.md": intake_report(staging, URIRef(brief))}
    if version:
        draft = store.load(version)
        index = store.load(DRAFT_INDEX_GRAPH)
        written["coa.md"] = coa(draft, index, version)
        written["candidate-report.md"] = candidate_report(draft, version)
    paths = []
    for name, text in written.items():
        (directory / name).write_text(text, encoding="utf-8")
        paths.append(str(directory / name))
    return paths
