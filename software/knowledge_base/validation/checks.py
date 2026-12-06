"""Independent intake and candidate checks with version-linked RDF reports."""

from datetime import datetime, timezone
from uuid import uuid4

from rdflib import Graph, Literal, RDF, SH, URIRef
from rdflib.util import from_n3

from kg.namespaces import UGV

from validation.shacl import V, iri, validate_input


def capability_conditions(graph, task):
    return {condition for requirement in graph.objects(task, UGV.hasRequirement)
            for condition in graph.objects(requirement, UGV.hasReadinessCondition)}


def task_prerequisite_conditions(graph, task):
    return {condition for prerequisite in graph.objects(task, UGV.hasPrerequisite)
            for condition in graph.objects(prerequisite, UGV.requiresState)}


def make_report(stage, validation, readiness=()):
    graph = Graph()
    graph.bind("ugv", UGV)
    report = URIRef(f"urn:uuid:{uuid4()}")
    record = iri(validation["record"])
    if stage == "intake":
        report_type, checked, backlink = (
            UGV.IntakeValidationReport, UGV.checkedBriefRevision, UGV.hasIntakeReport)
    else:
        report_type, checked, backlink = (
            UGV.CandidateValidationReport, UGV.checkedVersion, UGV.hasCandidateReport)
    graph.add((report, RDF.type, report_type))
    graph.add((report, checked, record))
    graph.add((record, backlink, report))
    graph.add((report, UGV.checkedAt, Literal(datetime.now(timezone.utc))))
    coverage = [f"{stage} input structure"]
    coverage.extend(dict.fromkeys(result.get("check_name", "Readiness") for result in readiness))
    graph.add((report, UGV.checkCoverage, Literal(", ".join(coverage))))
    status = validation["status"]
    findings = validation["findings"] or [{"message": validation.get("error", "Input conforms")}]
    entries = [(stage.capitalize() + " structure",
                {"conforms": "pass", "violations": "violation", "error": "error"}[status], finding)
               for finding in findings]
    entries.extend((result.get("check_name", "Readiness"), result["outcome"], result)
                   for result in readiness)
    for index, (name, outcome, finding) in enumerate(entries, 1):
        result = URIRef(f"{report}#{index}")
        graph.add((report, UGV.containsResult, result))
        graph.add((result, UGV.resultOf, report))
        graph.add((result, RDF.type, UGV.ValidationResult))
        graph.add((result, UGV.checkName, Literal(name)))
        graph.add((result, UGV.outcome, Literal(outcome)))
        graph.add((result, UGV.explanation, Literal(finding["message"])))
        for key, predicate in (("focus_node", SH.focusNode), ("path", SH.resultPath),
                               ("severity", SH.resultSeverity), ("condition", V.condition)):
            if key in finding:
                value = finding[key]
                term = from_n3(value) if value.startswith(("_:", '"')) else URIRef(value)
                graph.add((result, predicate, term))
        if finding.get("kind") == "missing_field":
            requirement = iri(finding["requirement"])
            graph.add((requirement, RDF.type, UGV.CompletenessRequirement))
            graph.add((result, RDF.type, UGV.MissingFieldResult))
            graph.add((result, UGV.unmetRequirement, requirement))
            graph.add((result, UGV.affectedSubject, iri(finding["subject"])))
            graph.add((result, UGV.missingField, Literal(finding["field"])))
        if finding.get("kind") == "assertion_conflict":
            graph.add((result, RDF.type, UGV.AssertionConflictResult))
            for assertion in finding["assertions"]:
                graph.add((result, UGV.conflictingAssertions, from_n3(assertion)))
    return graph


def candidate_readiness(graph, version):
    plan = graph.value(version, UGV.specifiesPlan)
    conditions = {condition for step in graph.objects(plan, UGV.containsStep)
                  for task in graph.objects(step, UGV.usesSpecification)
                  for condition in capability_conditions(graph, task)}
    return [{"condition": str(condition) if isinstance(condition, URIRef) else condition.n3(),
             "outcome": "unresolved",
             "message": f"Capability readiness for {condition} requires an evidence assessment"}
            for condition in sorted(conditions, key=str)]


def check_report(report_graph: Graph):
    """Check a generated report's record link and result backlinks before persisting it."""
    reports = {node for predicate in (UGV.containsResult, UGV.checkedBriefRevision,
                                      UGV.checkedVersion)
               for node in report_graph.subjects(predicate, None)}
    if len(reports) != 1:
        return {"status": "error", "record": None, "findings": [],
                "error": f"Expected one report node, found {len(reports)}"}
    return validate_input(report_graph, "report", reports.pop())


def check_intake(brief, revision, *, profile):
    """Return the intake outcome and RDF report for the submitted revision.

    `report_integrity` is the report-integrity check; persist the report only when it
    conforms.
    """
    result = validate_input(brief, "intake", iri(revision), profile=profile)
    report = make_report("intake", result)
    return result | {"report_integrity": check_report(report)}, report


def check_candidate(graph: Graph, version):
    """Return the candidate outcome and RDF report for the submitted draft version.

    Validation sees only the draft and the records it references, so other drafts in
    `graph` cannot add findings to this report.
    """
    version = iri(version)
    result = validate_input(graph, "candidate", version)
    readiness = []
    if result["status"] == "conforms":
        readiness = candidate_readiness(graph, version)
    report = make_report("candidate", result, readiness)
    return (result | {"readiness": readiness, "report_integrity": check_report(report)},
            report)
