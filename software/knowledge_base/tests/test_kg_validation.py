import json
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from rdflib import Graph, Literal, Namespace, RDF, XSD

from kg.namespaces import UGV

from validation.shacl import FieldRule, validate_input
from validation.checks import (
    capability_conditions, check_candidate, check_intake, check_report,
    task_prerequisite_conditions,
)

EX = Namespace("urn:inspection:")
PROFILE = (FieldRule(EX.requireBay, EX.inspection, "inspectionBay",
                     UGV.CiviliansAndInfrastructureAssertion, XSD.string, single_valued=True),)


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.graph = Graph().parse(Path(__file__).with_name("fixtures") / "inspection_fixture.ttl")

    def test_checks_return_linked_reports_and_unresolved_readiness(self):
        intake_result, intake = check_intake(self.graph, EX.brief1, profile=PROFILE)
        result, candidate = check_candidate(self.graph, EX.draft)
        self.assertEqual(intake_result["status"], "conforms", intake_result)
        self.assertEqual(result["status"], "conforms", result)
        self.assertEqual(result["readiness"][0]["outcome"], "unresolved")
        self.assertIsNotNone(intake.value(predicate=UGV.checkedBriefRevision, object=EX.brief1))
        report = candidate.value(predicate=UGV.checkedVersion, object=EX.draft)
        self.assertIsNotNone(report)
        readiness = candidate.value(predicate=UGV.checkName, object=Literal("Readiness"))
        self.assertEqual(candidate.value(readiness, UGV.resultOf), report)
        self.assertEqual(candidate.value(readiness, UGV.outcome), Literal("unresolved"))
        self.assertEqual(capability_conditions(self.graph, EX.inspect), {EX.calibrated})
        self.assertEqual(task_prerequisite_conditions(self.graph, EX.inspect), {EX.bayOpen})

    def test_other_revisions_cannot_supply_missing_fields(self):
        result, report_graph = check_intake(self.graph, EX.brief2, profile=PROFILE)
        self.assertEqual(result["status"], "violations", result)
        result_node = report_graph.value(predicate=RDF.type, object=UGV.MissingFieldResult)
        self.assertEqual(report_graph.value(result_node, UGV.unmetRequirement), EX.requireBay)
        self.assertEqual(report_graph.value(result_node, UGV.affectedSubject), EX.inspection)
        report = report_graph.value(result_node, UGV.resultOf)
        self.assertEqual(report_graph.value(report, UGV.checkedBriefRevision), EX.brief2)

    def test_baseline_violation_is_linked_to_exact_draft(self):
        self.graph.remove((EX.draft, UGV.planningBaseline, None))
        result, report = check_candidate(self.graph, EX.draft)
        self.assertEqual(result["status"], "violations", result)
        self.assertTrue(any(row.get("path") == str(UGV.planningBaseline)
                            for row in result["findings"]))
        self.assertIsNotNone(report.value(predicate=UGV.checkedVersion, object=EX.draft))

    def test_candidate_scope_is_the_submitted_draft(self):
        # A second, broken draft and an unrelated task share the graph.
        self.graph.add((EX.draft2, RDF.type, UGV.COAVersion))
        self.graph.add((EX.draft2, UGV.specifiesPlan, EX.plan2))
        self.graph.add((EX.plan2, RDF.type, UGV.Plan))
        self.graph.add((EX.otherTask, UGV.hasRequirement, EX.untypedRequirement))
        result, _ = check_candidate(self.graph, EX.draft)
        self.assertEqual(result["status"], "conforms", result)
        other, _ = check_candidate(self.graph, EX.draft2)
        focus = {row.get("focus_node") for row in other["findings"]}
        self.assertIn(str(EX.draft2), focus)
        self.assertIn(str(EX.plan2), focus)
        self.assertNotIn(str(EX.untypedRequirement), focus)

    def test_candidate_scope_keeps_wrongly_typed_references(self):
        # A referenced record is still checked when its type is wrong.
        self.graph.remove((EX.measurement, RDF.type, UGV.CapabilityRequirement))
        result, _ = check_candidate(self.graph, EX.draft)
        self.assertIn(str(EX.measurement),
                      {row.get("focus_node") for row in result["findings"]})
        # A second version claiming the same plan breaks the plan's backlink.
        self.graph.add((EX.draft2, UGV.specifiesPlan, EX.plan))
        result, _ = check_candidate(self.graph, EX.draft)
        self.assertTrue(any(row.get("focus_node") == str(EX.plan) for row in result["findings"]))

    def test_generated_reports_pass_integrity(self):
        for result, _ in (check_intake(self.graph, EX.brief1, profile=PROFILE),
                          check_intake(self.graph, EX.brief2, profile=PROFILE),
                          check_candidate(self.graph, EX.draft)):
            self.assertEqual(result["report_integrity"]["status"], "conforms",
                             result["report_integrity"])

    def test_report_integrity_detects_broken_links(self):
        _, report = check_candidate(self.graph, EX.draft)
        node = report.value(predicate=UGV.checkedVersion, object=EX.draft)
        first = next(report.objects(node, UGV.containsResult))

        broken = Graph() + report
        broken.remove((first, UGV.resultOf, None))
        self.assertEqual(check_report(broken)["status"], "violations")

        broken = Graph() + report
        broken.add((EX.stray, RDF.type, UGV.ValidationResult))
        broken.add((EX.stray, UGV.resultOf, node))
        self.assertEqual(check_report(broken)["status"], "violations")

        broken = Graph() + report
        broken.remove((EX.draft, UGV.hasCandidateReport, None))
        self.assertEqual(check_report(broken)["status"], "violations")

        broken = Graph() + report
        broken.remove((node, UGV.containsResult, None))
        broken.remove((None, UGV.resultOf, None))
        self.assertEqual(check_report(broken)["status"], "violations")

        broken = Graph() + report
        broken.add((node, UGV.checkedBriefRevision, EX.brief1))
        self.assertEqual(check_report(broken)["status"], "violations")

    def test_readiness_checks_both_ends_and_allows_zero_or_more(self):
        initial = self.graph
        initial.add((EX.measurement, UGV.hasReadinessCondition, EX.bayOpen))
        self.assertEqual(validate_input(initial, "candidate", EX.draft)["status"], "conforms")
        initial.remove((EX.measurement, UGV.hasReadinessCondition, None))
        self.assertEqual(validate_input(initial, "candidate", EX.draft)["status"], "conforms")
        initial.add((EX.measurement, UGV.hasReadinessCondition, EX.measure))
        findings = validate_input(initial, "candidate", EX.draft)["findings"]
        self.assertTrue(any(row.get("path") == str(UGV.hasReadinessCondition) for row in findings))
        initial.remove((EX.measurement, RDF.type, UGV.CapabilityRequirement))
        findings = validate_input(initial, "candidate", EX.draft)["findings"]
        self.assertTrue(any(row["focus_node"] == str(EX.measurement) and "path" not in row
                            for row in findings))

    def test_profile_checks_content_and_conflicts(self):
        self.graph.add((EX.brief1, UGV.supplies, EX.second))
        for _, predicate, value in list(self.graph.triples((EX.location, None, None))):
            self.graph.add((EX.second, predicate, value))
        self.graph.set((EX.second, UGV.typedValue, Literal(42)))
        self.graph.set((EX.second, RDF.type, UGV.MissionAssertion))
        self.graph.remove((EX.second, UGV.sourceLocation, None))
        result = validate_input(self.graph, "intake", EX.brief1, profile=PROFILE)
        self.assertEqual(result["status"], "violations", result)
        self.assertEqual({row.get("path") for row in result["findings"]},
                         {str(UGV.typedValue), str(UGV.sourceLocation), None})
        self.assertTrue(any(row.get("kind") == "assertion_conflict" for row in result["findings"]))

    def test_tool_delegates_and_parse_or_shape_errors_are_distinct(self):
        from qwen_agent.tools.base import TOOL_REGISTRY

        from kg.agent import make_bot
        from validation.tool import ValidateKGInput

        self.assertIs(TOOL_REGISTRY["validate_kg_input"], ValidateKGInput)
        with patch("kg.agent.Assistant") as assistant:
            make_bot()
        self.assertIn("validate_kg_input", assistant.call_args.kwargs["function_list"])
        payload = {"stage": "intake", "record": EX.brief1,
                   "turtle": self.graph.serialize(format="turtle"),
                   "profile": [asdict(rule) for rule in PROFILE]}
        tool = ValidateKGInput()
        self.assertEqual(json.loads(tool.call(json.dumps(payload)))["status"], "conforms")
        payload["turtle"] = "@invalid"
        self.assertEqual(json.loads(tool.call(json.dumps(payload)))["status"], "error")
        with TemporaryDirectory() as path:
            (Path(path) / "candidate_shapes.ttl").write_text(
                "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
                "<urn:is2:validation:Candidate> a sh:NodeShape ; sh:property [ ] .",
                encoding="utf-8")
            result = validate_input(self.graph, "candidate", EX.draft, shape_dir=path)
        self.assertEqual(result["status"], "error", result)
        self.assertEqual(result["findings"], [])


if __name__ == "__main__":
    unittest.main()
