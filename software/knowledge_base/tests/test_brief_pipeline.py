"""Pipeline tests: mocked model, in-memory store, the real planner (Aries) and reports.

These verify orchestration, staging, export and idempotency. Model quality is
measured separately with the local model (brief_eval.py, brief_pipeline.py).
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rdflib import URIRef

import briefs.pipeline as brief_pipeline
from briefs.documents import read_brief
from briefs.pipeline import Deps, run_sequential
from kg.client import ACTIVE_GRAPH, DRAFT_INDEX_GRAPH
from planner.inspection import S
from kg.namespaces import UGV
from tests.test_brief_extraction import BRIEFS, FakeEmbedder, fake_caller, labeled_answer, store

HAS_LANGGRAPH = importlib.util.find_spec("langgraph") is not None


def model_for(path):
    """A mocked model that answers perfectly for whichever brief it is sent."""
    def caller(turns, **kwargs):
        return fake_caller(labeled_answer(read_brief(path)))(turns)
    return caller


class PipelineTests(unittest.TestCase):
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
        self.root = root

    def state(self, name, brief_id, revision, mission, run_id=None, path=None):
        return {"file": str(path or BRIEFS / f"{name}.txt"), "brief_id": brief_id,
                "revision": revision, "mission_id": mission, "label": name,
                "snapshot": str(S.Snapshot1030), "namespace": "test",
                "model": "mock", "prompt": "v4", "run_id": run_id or name, "completed": []}

    def deps(self, path, **kwargs):
        return Deps(store=self.store, caller=model_for(path), index_root=self.root / "index",
                    **kwargs)

    def run_brief(self, name, brief_id, revision, mission, **kwargs):
        path = BRIEFS / f"{name}.txt"
        return run_sequential(self.state(name, brief_id, revision, mission, **kwargs),
                              self.deps(path))

    def test_successful_run_exports_three_reports(self):
        state = self.run_brief("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha")
        self.assertEqual(state["status"], "feasible", state)
        self.assertEqual(state["assertions"], 6)
        names = sorted(Path(p).name for p in state["exports"])
        self.assertEqual(names, ["candidate-report.md", "coa.md", "intake-report.md", "run.json"])
        folder = self.root / "exports" / "BriefA_R1"
        coa = (folder / "coa.md").read_text(encoding="utf-8")
        self.assertIn("| 1 | Move from Staging to Alpha |", coa)
        self.assertIn("| 2 | Observe Alpha |", coa)
        self.assertIn("| 3 | Move from Alpha to Staging |", coa)
        self.assertIn("pending (approval is a separate human action)", coa)
        report = (folder / "candidate-report.md").read_text(encoding="utf-8")
        self.assertIn("Sequential plan validation | pass", report)
        self.assertIn("Candidate structure | pass", report)
        self.assertIn("Completion deadline | unresolved", report)
        self.assertIn("Energy is outside the current model", report)
        intake = (folder / "intake-report.md").read_text(encoding="utf-8")
        self.assertIn("**Intake passed.**", intake)
        self.assertIn("BriefA_R1, paragraph 5", intake)
        self.assertEqual(len(self.store.load(ACTIVE_GRAPH)), 0)  # no promotion in the demo

    def test_blocked_intake_exports_findings_and_stops(self):
        state = self.run_brief("BriefAB_R1", "BRIEF-AlphaBravo", "1", "MissionAlphaBravo")
        self.assertEqual(state["status"], "blocked")
        self.assertNotIn("candidate_version_id", state)
        self.assertEqual([Path(p).name for p in state["exports"]], ["intake-report.md", "run.json"])
        intake = (self.root / "exports" / "BriefAB_R1" / "intake-report.md").read_text(encoding="utf-8")
        self.assertIn("**Intake blocked.**", intake)
        self.assertIn("missing field: terrain", intake)
        self.assertEqual(len(self.store.load(DRAFT_INDEX_GRAPH)), 0)

    def test_conflicting_deadlines_are_reported_with_both_sources(self):
        state = self.run_brief("BriefAB_R2", "BRIEF-AlphaBravo", "2", "MissionAlphaBravo")
        self.assertEqual(state["status"], "blocked")
        intake = (self.root / "exports" / "BriefAB_R2" / "intake-report.md").read_text(encoding="utf-8")
        self.assertIn("Conflicting active values for missionCompletionDeadline", intake)
        self.assertIn("BriefAB_R2, paragraph 5", intake)
        self.assertIn("BriefAB_R2, paragraph 7", intake)
        self.assertTrue(any(f["kind"] == "deadline_conflict" for f in state["builder_findings"]))

    def test_rerun_reuses_every_record(self):
        first = self.run_brief("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha", run_id="one")
        sizes = {name: len(graph) for name, graph in self.store.records.items()}
        second = self.run_brief("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha", run_id="two")
        self.assertEqual(second["candidate_version_id"], first["candidate_version_id"])
        self.assertEqual(second["intake_report_id"], first["intake_report_id"])
        self.assertEqual({name: len(graph) for name, graph in self.store.records.items()}, sizes)
        self.assertEqual(second["resumed"],
                         ["upload", "index", "extract", "derivation", "generate"])

    def test_resume_after_failure_writes_no_duplicates(self):
        path = BRIEFS / "BriefA_R1.txt"
        state = self.state("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha")
        deps = self.deps(path, fail_at="generate")
        with self.assertRaisesRegex(RuntimeError, "Injected failure in generate"):
            run_sequential(state, deps)
        resumed = run_sequential(state, deps)
        self.assertEqual(resumed["status"], "feasible")
        self.assertIn("extract", resumed["resumed"])
        staging = self.store.load("urn:is2:graph:staging:test:BRIEF-Alpha:r1")
        brief = URIRef(resumed["revision_iri"])
        self.assertEqual(len(set(staging.objects(brief, UGV.supplies))), 6)
        self.assertEqual(len(set(staging.objects(brief, UGV.hasIntakeReport))), 1)
        self.assertEqual(len(set(staging.objects(None, UGV.hasObjective))), 1)

    def test_unlinked_objective_blocks_before_generation(self):
        path = self.root / "BriefC_R1.txt"
        path.write_text(Path(BRIEFS / "BriefA_R1.txt").read_text(encoding="utf-8")
                        .replace("Observe Alpha", "Observe Charlie")
                        .replace("BriefA_R1", "BriefC_R1"), encoding="utf-8")
        state = run_sequential(self.state("BriefC_R1", "BRIEF-C", "1", "MissionC", path=path),
                               self.deps(path))
        self.assertEqual(state["status"], "blocked")
        self.assertIn("No objectives statement names a known inspection area", state["error"])
        self.assertNotIn("generate", state["completed"])
        intake = (self.root / "exports" / "BriefC_R1" / "intake-report.md").read_text(encoding="utf-8")
        self.assertIn("unlinked_objective", intake)

    def test_unreadable_upload_ends_with_an_error(self):
        path = self.root / "BriefX_R1.txt"
        path.write_bytes(b"")
        state = run_sequential(self.state("BriefX_R1", "BRIEF-X", "1", "MissionX", path=path),
                               self.deps(path))
        self.assertEqual(state["status"], "error")
        self.assertIn("UnreadableBrief", state["error"])
        self.assertEqual([Path(p).name for p in state["exports"]], ["run.json"])

    def test_same_revision_in_two_namespaces_still_plans(self):
        # An evaluation run and a pipeline run of the same revision share one store.
        path = BRIEFS / "BriefA_R1.txt"
        first = self.state("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha", run_id="eval")
        run_sequential({**first, "namespace": "eval"}, self.deps(path))
        second = run_sequential(self.state("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha"),
                                self.deps(path))
        self.assertEqual(second["status"], "feasible", second)
        self.assertNotEqual(second["revision_iri"], "urn:is2:brief:eval:BRIEF-Alpha:r1")

    @unittest.skipUnless(HAS_LANGGRAPH, "langgraph is not installed")
    def test_langgraph_checkpoint_resumes_after_failure(self):
        from langgraph.checkpoint.memory import InMemorySaver

        path = BRIEFS / "BriefA_R1.txt"
        deps = self.deps(path, fail_at="generate")
        app = brief_pipeline.build_graph(deps, InMemorySaver())
        config = {"configurable": {"thread_id": "t1"}}
        with self.assertRaises(RuntimeError):
            app.invoke(self.state("BriefA_R1", "BRIEF-Alpha", "1", "MissionAlpha"), config)
        self.assertEqual(list(app.get_state(config).next), ["generate"])
        state = app.invoke(None, config)
        self.assertEqual(state["status"], "feasible")
        self.assertEqual(state["completed"],
                         ["upload", "index", "extract", "verify", "stage", "generate", "export"])


if __name__ == "__main__":
    unittest.main()
