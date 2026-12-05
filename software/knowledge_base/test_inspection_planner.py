"""Exercise planner outcomes against the Scenario 1 ontology and individuals."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from rdflib import Graph, Literal, RDF, RDFS, URIRef, XSD

from client import (ACTIVE_GRAPH, DRAFT_INDEX_GRAPH, ROOT, SCENARIO_1_STAGING, SCHEMA_GRAPH,
                    STAGING_PREFIX)
from inspection_planner import P, S, InspectionPlanner
from kg_validation import UGV

DOCS = ROOT.parents[1] / "docs" / "knowledge"
SCHEMA = Graph().parse(DOCS / "UGV_Mission_Planning_Ontology.rdf")
SCENARIO = Graph().parse(DOCS / "UGV_Scenario_1_Individuals.rdf")


class MemoryStore:
    """Named graphs in memory, with the same methods as FusekiPlanningStore."""

    def __init__(self, schema, staging):
        self.records = {SCHEMA_GRAPH: schema, SCENARIO_1_STAGING: staging}

    def staging_graphs_with(self, brief):
        return [URIRef(name) for name, graph in self.records.items()
                if name.startswith(STAGING_PREFIX) and (brief, RDF.type, UGV.MissionBrief) in graph]

    def load(self, graph):
        return Graph() + self.records.get(str(graph), Graph())

    def save(self, graph, data):
        self.records[str(graph)] = Graph() + data

    def append(self, graph, data):
        self.records.setdefault(str(graph), Graph())
        self.records[str(graph)] += data  # in place, like a Graph Store POST


class InspectionPlannerTests(unittest.TestCase):
    def setUp(self):
        self.scenario = Graph() + SCENARIO  # the Scenario 1 staging graph
        self.store = MemoryStore(Graph() + SCHEMA, self.scenario)
        self.planner = InspectionPlanner(self.store)

    def generate(self, brief=S.BriefA_R1):
        return self.planner.generate(brief, S.Snapshot1030)

    def test_alpha_plan_and_review_edit(self):
        result = self.generate()
        self.assertEqual(result["status"], "feasible", result)
        self.assertEqual([step["action"] for step in result["steps"]],
                         ["move Staging Alpha", "observe Alpha", "move Alpha Staging"])
        self.assertEqual(result["mission_id"], str(S.MissionAlpha))
        self.assertEqual(result["evidence"],
                         {"CameraAvailableAtObservation": [str(S.CameraReady1030)]})
        self.assertEqual(result["unresolved_checks"], ["Completion deadline"])

        version = URIRef(result["candidate_version_id"])
        draft = self.store.load(version)
        parent = draft.value(version, UGV.versionOf)
        self.assertIn((S.MissionAlpha, UGV.hasCandidate, parent), draft)
        observe = URIRef(f"{version}#step-2")
        self.assertIn((observe, RDF.type, UGV.PlannedObservation), draft)
        self.assertEqual(draft.value(observe, UGV.observationSite), S.Alpha)
        self.assertEqual(draft.value(observe, UGV.usesSpecification), S.ObserveAreaTask)
        self.assertEqual(draft.value(observe, UGV.dependsOn), URIRef(f"{version}#step-1"))
        report = URIRef(result["candidate_report_id"])
        self.assertEqual(draft.value(report, UGV.checkedVersion), version)
        outcomes = {(str(draft.value(r, UGV.checkName)), str(draft.value(r, UGV.outcome)))
                    for r in draft.objects(report, UGV.containsResult)}
        self.assertIn(("Completion deadline", "unresolved"), outcomes)
        self.assertIn(("Readiness", "pass"), outcomes)
        self.assertNotIn((S.MissionAlpha, UGV.setsLimit, S.Reserve20Wh), draft)  # energy left out
        # The intake report is appended to the submission's staging graph.
        self.assertEqual(result["staging_graph"], SCENARIO_1_STAGING)
        intake_id = URIRef(result["intake_report_id"])
        self.assertEqual(self.scenario.value(intake_id, UGV.checkedBriefRevision), S.BriefA_R1)
        self.assertIn((S.BriefA_R1, UGV.hasIntakeReport, intake_id), self.scenario)
        # The draft is indexed as pending review, and no schema leaked into staging.
        index = self.store.load(DRAFT_INDEX_GRAPH)
        self.assertEqual(index.value(version, P.reviewStatus), Literal("pending"))
        self.assertEqual(index.value(version, P.stagingGraph), URIRef(SCENARIO_1_STAGING))
        self.assertNotIn((UGV.PlannedMovement, RDFS.subClassOf, UGV.PlannedTask), self.scenario)

        # A review edit uses the snapshot saved with the draft, not the live scenario.
        self.scenario.set((S.CameraReady1030, UGV.observedValue, Literal(False)))
        skipped = self.planner.revise(version, ["move Staging Alpha", "move Alpha Staging"])
        self.assertEqual(skipped["status"], "invalid_candidate", skipped)
        self.assertEqual(skipped["plan_validation"], "INVALID")
        self.assertEqual(skipped["candidate_structure"]["status"], "conforms")
        edited_version = URIRef(skipped["candidate_version_id"])
        edited = self.store.load(edited_version)
        self.assertEqual(edited.value(edited_version, P.revises), version)
        self.assertEqual(edited.value(edited_version, UGV.versionOf), parent)
        same = self.planner.revise(version, [s["action"] for s in result["steps"]])
        self.assertEqual(same["status"], "feasible", same)
        self.assertEqual(len(draft), len(self.store.load(version)))
        self.assertEqual(self.store.load(DRAFT_INDEX_GRAPH).value(edited_version, P.revises),
                         version)

    def test_approval_copies_staging_and_draft_into_active(self):
        result = self.generate()
        version = URIRef(result["candidate_version_id"])
        self.assertEqual(len(self.store.load(ACTIVE_GRAPH)), 0)  # nothing active before approval
        decided = self.planner.decide(version, "approved", "Reviewer A")
        self.assertEqual(decided["active_graph"], ACTIVE_GRAPH)

        active = self.store.load(ACTIVE_GRAPH)
        record = URIRef(decided["decision_id"])
        self.assertIn((S.BriefA_R1, RDF.type, UGV.MissionBrief), active)          # staging
        self.assertIn((version, RDF.type, UGV.COAVersion), active)                 # draft
        self.assertIn((URIRef(f"{version}#step-2"), UGV.observationSite, S.Alpha), active)
        self.assertIn((URIRef(result["candidate_report_id"]), UGV.checkedVersion, version), active)
        self.assertEqual(active.value(record, UGV.reviewedVersion), version)       # decision
        self.assertEqual(active.value(record, UGV.decision), Literal("approved"))
        self.assertEqual(active.value(record, UGV.decidedBy), Literal("Reviewer A"))
        self.assertNotIn((None, RDFS.subClassOf, None), active)                   # schema stays put
        self.assertIn((version, UGV.reviewedIn, record), self.store.load(version))
        index = self.store.load(DRAFT_INDEX_GRAPH)
        self.assertEqual(index.value(version, P.reviewStatus), Literal("approved"))
        with self.assertRaisesRegex(ValueError, "already approved"):
            self.planner.decide(version, "approved", "Reviewer A")

    def test_rejection_leaves_active_untouched(self):
        version = URIRef(self.generate()["candidate_version_id"])
        decided = self.planner.decide(version, "rejected", "Reviewer A")
        self.assertIsNone(decided["active_graph"])
        self.assertEqual(len(self.store.load(ACTIVE_GRAPH)), 0)
        self.assertEqual(self.store.load(DRAFT_INDEX_GRAPH).value(version, P.reviewStatus),
                         Literal("rejected"))
        self.assertEqual(self.store.load(version).value(
            URIRef(decided["decision_id"]), UGV.decision), Literal("rejected"))

    def test_approval_guards(self):
        version = URIRef(self.generate()["candidate_version_id"])
        invalid = self.planner.revise(version, ["move Staging Alpha", "move Alpha Staging"])
        with self.assertRaisesRegex(ValueError, "failed checks"):
            self.planner.decide(invalid["candidate_version_id"], "approved", "Reviewer A")
        with self.assertRaisesRegex(ValueError, "Decision must be"):
            self.planner.decide(version, "maybe", "Reviewer A")
        with self.assertRaisesRegex(ValueError, "Name the reviewer"):
            self.planner.decide(version, "approved", " ")
        with self.assertRaisesRegex(ValueError, "Unknown candidate"):
            self.planner.decide("urn:uuid:not-a-draft", "approved", "Reviewer A")
        # Input changed after planning: the draft no longer matches its submission.
        self.scenario.set((S.CameraReady1030, UGV.observedValue, Literal(False)))
        with self.assertRaisesRegex(ValueError, "staging graph changed"):
            self.planner.decide(version, "approved", "Reviewer A")
        self.assertEqual(len(self.store.load(ACTIVE_GRAPH)), 0)

    def test_brief_must_be_in_one_staging_graph(self):
        self.scenario.remove((S.BriefA_R1, RDF.type, UGV.MissionBrief))
        with self.assertRaisesRegex(ValueError, "exactly one staging graph"):
            self.generate()

    def test_alpha_bravo_revision_three_observes_both_areas(self):
        result = self.generate(S.BriefAB_R3)
        self.assertEqual(result["status"], "feasible", result)
        actions = [step["action"] for step in result["steps"]]
        self.assertEqual(len(actions), 5, actions)
        self.assertEqual({a for a in actions if a.startswith("observe")},
                         {"observe Alpha", "observe Bravo"})
        self.assertTrue(actions[0].startswith("move Staging"))
        self.assertTrue(actions[-1].endswith("Staging"))

    def test_brief_intake_findings_block_before_solver(self):
        self.planner.solve = Mock()
        for brief, kind in ((S.BriefAB_R1, "missing_field"), (S.BriefAB_R2, "assertion_conflict")):
            with self.subTest(brief=brief):
                result = self.generate(brief)
                self.assertEqual(result["status"], "blocked", result)
                self.assertTrue(any(f.get("kind") == kind for f in result["findings"]))
        self.planner.solve.assert_not_called()

    def test_unavailable_camera_is_infeasible(self):
        self.scenario.set((S.CameraReady1030, UGV.observedValue, Literal(False)))
        self.planner.solve = Mock()
        result = self.generate()
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["unmet_conditions"], ["CameraAvailableAtObservation"])
        self.planner.solve.assert_not_called()

    def test_unsupported_capability_is_infeasible(self):
        self.scenario.remove((S.InspectionPlatform, UGV.supportsCapability, S.CameraObservation))
        result = self.generate()
        self.assertEqual(result["status"], "infeasible")
        self.assertEqual(result["unmet_conditions"], ["supports_CameraObservation"])

    def test_missing_inputs_block_before_solver(self):
        self.planner.solve = Mock()
        cases = {
            "snapshot reading": (S.Snapshot1030, UGV.containsReading, S.CameraReady1030),
            "objectiveArea": (S.AssessAlpha, UGV.objectiveArea, S.Alpha),
        }
        for expected, triple in cases.items():
            with self.subTest(missing=expected):
                self.scenario.remove(triple)
                result = self.generate()
                self.assertEqual(result["status"], "blocked", result)
                self.assertTrue(any(expected in m for m in result["missing_inputs"]))
                self.scenario.add(triple)
        self.planner.solve.assert_not_called()

    def test_snapshot_must_describe_mission_vehicle(self):
        self.scenario.set((S.Snapshot1030, UGV.snapshotOf, S.OtherRover))
        with self.assertRaisesRegex(ValueError, "assigned vehicle"):
            self.generate()

    def test_non_boolean_condition_rejected(self):
        self.scenario.set((S.CameraAvailableAtObservation, UGV.requiredValue,
                           Literal("yes", datatype=XSD.string)))
        with self.assertRaisesRegex(ValueError, "Boolean state conditions"):
            self.generate()

    def test_unknown_review_step_rejected(self):
        version = self.generate()["candidate_version_id"]
        for steps in (["fly Staging Alpha"], ["move Staging Nowhere"], ["observe"]):
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                self.planner.revise(version, steps)

    def test_inconclusive_statuses_are_unresolved(self):
        for status in ("TIMEOUT", "UNSOLVABLE_INCOMPLETELY", "UNKNOWN"):
            with self.subTest(status=status):
                self.planner.solve = Mock(return_value=SimpleNamespace(
                    status=SimpleNamespace(name=status), plan=None))
                result = self.generate()
                self.assertEqual(result["status"], "unresolved")
                self.assertEqual(result["solver_status"], status)
                self.assertNotIn("candidate_version_id", result)

    def test_qwen_tool_delegates_with_exact_ids(self):
        from inspection_planner_tool import GenerateCOACandidate
        from kg_agent import make_bot

        with patch("kg_agent.Assistant") as assistant:
            make_bot()
        self.assertIn(GenerateCOACandidate.name, assistant.call_args.kwargs["function_list"])
        with patch("inspection_planner_tool.InspectionPlanner") as planner:
            planner.return_value.generate.return_value = {"status": "feasible"}
            response = GenerateCOACandidate().call(
                f'{{"brief_revision_id":"{S.BriefA_R1}","planning_snapshot_id":"{S.Snapshot1030}"}}')
        self.assertIn("feasible", response)
        planner.return_value.generate.assert_called_once_with(
            brief_revision_id=str(S.BriefA_R1), planning_snapshot_id=str(S.Snapshot1030))


if __name__ == "__main__":
    unittest.main()
