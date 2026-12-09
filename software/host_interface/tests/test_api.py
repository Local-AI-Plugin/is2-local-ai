"""Operator console API: upload -> review -> commit -> candidate -> COA -> decision.

Mocked model and in-memory store (as in knowledge_base/tests); the real planner runs.
Run from software/knowledge_base:  python -m unittest discover -s ../host_interface/tests
"""

import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "knowledge_base"))

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import briefs.pipeline as brief_pipeline  # noqa: E402
from briefs.pipeline import Deps  # noqa: E402
from kg.client import ACTIVE_GRAPH, DRAFT_INDEX_GRAPH, STAGING_PREFIX  # noqa: E402
from tests.test_brief_extraction import BRIEFS, FakeEmbedder, store  # noqa: E402
from tests.test_brief_pipeline import model_for  # noqa: E402

BRIEF = BRIEFS / "BriefA_R1.txt"
FORM = {"brief_id": "BRIEF-Alpha", "revision": "1", "mission_id": "MissionAlpha",
        "label": "BriefA_R1"}


class ApiTests(unittest.TestCase):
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
        self.deps = Deps(store=store(), caller=model_for(BRIEF), index_root=root / "index")
        app = api.create_app(self.deps)
        self.client = TestClient(app)
        # Cleanups run last-in first-out: workers finish before patches and files go.
        self.addCleanup(app.state.runs.join, 300)

    def wait(self, run_id, until, timeout=300):
        deadline = time.time() + timeout
        while time.time() < deadline:
            run = self.client.get(f"/api/runs/{run_id}").json()
            if run["status"] in until:
                return run
            time.sleep(0.2)
        self.fail(f"Run stayed {run['status']}")

    def upload(self, form=FORM, name="BriefA_R1.txt"):
        return self.client.post("/api/runs", data=form,
                                files={"file": (name, BRIEF.read_bytes(), "text/plain")})

    def paused_run(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        run = self.wait(response.json()["run_id"], {"awaiting_review", "error"})
        self.assertEqual(run["status"], "awaiting_review", run)
        return run["run_id"]

    def confirm_all(self, run_id):
        view = None
        for field in self.client.get(f"/api/runs/{run_id}/intake").json()["fields"]:
            view = self.client.put(f"/api/runs/{run_id}/fields/{field['name']}/confirmed",
                                   json={"confirmed": True}).json()
        return view

    def test_upload_rejects_bad_metadata_and_file_types(self):
        self.assertEqual(self.upload({**FORM, "brief_id": "bad id"}).status_code, 422)
        self.assertEqual(self.upload(name="brief.exe").status_code, 422)

    def test_upload_pauses_for_review_with_steps(self):
        phases, report = [], self.deps.progress
        self.deps.progress = lambda run_id, phase: (phases.append(phase), report(run_id, phase))
        run_id = self.paused_run()
        self.assertEqual(phases, ["weights", "chunks"])  # reported from within index
        run = self.client.get(f"/api/runs/{run_id}").json()
        self.assertIsNone(run["phase"])  # only while running
        steps = {s["name"]: s["state"] for s in run["steps"]}
        self.assertEqual(steps, {"upload": "done", "index": "done", "extract": "done",
                                 "verify": "done", "stage": "paused", "generate": "todo",
                                 "export": "todo"})
        view = self.client.get(f"/api/runs/{run_id}/intake").json()
        self.assertEqual([f["status"] for f in view["fields"]],
                         ["to review"] * 6 + ["empty"])
        self.assertEqual(len(view["passages"]), 6)
        self.assertEqual(view["gate"], {"locked": True, "reasons": ["Confirm 7 more fields"]})

    def test_commit_is_refused_while_locked(self):
        run_id = self.paused_run()
        response = self.client.post(f"/api/runs/{run_id}/commit")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["detail"]["reasons"], ["Confirm 7 more fields"])

    def test_edit_reruns_intake_and_clears_confirmation(self):
        run_id = self.paused_run()
        self.confirm_all(run_id)
        view = self.client.get(f"/api/runs/{run_id}/intake").json()
        deadline = next(f for f in view["fields"] if f["name"] == "missionCompletionDeadline")
        entry = deadline["entries"][0]["id"]
        view = self.client.patch(f"/api/runs/{run_id}/entries/{entry}",
                                 json={"value": "1400Z"}).json()
        deadline = next(f for f in view["fields"] if f["name"] == "missionCompletionDeadline")
        self.assertEqual(deadline["status"], "edited")
        self.assertIsNotNone(deadline["entries"][0]["clarification"])
        self.assertEqual(view["gate"]["reasons"], ["Fix 1 blocking result", "Confirm 1 more field"])
        view = self.client.post(f"/api/runs/{run_id}/entries/{entry}/revert").json()
        self.assertEqual(view["checks"]["blocking"], [])
        self.assertEqual(self.client.patch(f"/api/runs/{run_id}/entries/{entry}",
                                           json={"value": " "}).status_code, 409)

    def test_full_flow_to_approved_coa(self):
        run_id = self.paused_run()
        view = self.client.post(f"/api/runs/{run_id}/fields/missionStartTime/entries",
                                json={"value": "2026-11-26T09:00:00Z"}).json()
        start = next(f for f in view["fields"] if f["name"] == "missionStartTime")
        self.assertEqual(start["entries"][0]["origin"], "operator")
        view = self.confirm_all(run_id)
        self.assertFalse(view["gate"]["locked"], view["gate"])

        self.assertEqual(self.client.post(f"/api/runs/{run_id}/commit").status_code, 202)
        run = self.wait(run_id, {"feasible", "unresolved", "blocked", "error",
                                 "infeasible", "invalid_candidate"})
        self.assertEqual(run["status"], "feasible", run)
        self.assertTrue(all(s["state"] == "done" for s in run["steps"]))
        self.assertEqual(run["exports"], ["candidate-report.md", "coa.md", "intake-report.md"])
        # The review is closed once committed.
        self.assertEqual(self.client.put(f"/api/runs/{run_id}/fields/terrain/confirmed",
                                         json={"confirmed": False}).status_code, 409)

        candidate = self.client.get(f"/api/runs/{run_id}/candidate").json()
        self.assertEqual([r["check"] for r in candidate["unresolved"]], ["Completion deadline"])
        coa = self.client.get(f"/api/runs/{run_id}/coa").json()
        self.assertEqual([s["action"] for s in coa["steps"]],
                         ["Move from Staging to Alpha", "Observe Alpha",
                          "Move from Alpha to Staging"])
        self.assertEqual(coa["review_status"], "pending")

        decided = self.client.post(f"/api/runs/{run_id}/decision",
                                   json={"decision": "approved", "note": "Deadline is ample."})
        self.assertEqual(decided.status_code, 200, decided.text)
        coa = self.client.get(f"/api/runs/{run_id}/coa").json()
        self.assertEqual(coa["review_status"], "approved")
        self.assertEqual(coa["decision"]["note"], "Deadline is ample.")
        self.assertEqual(self.client.post(f"/api/runs/{run_id}/decision",
                                          json={"decision": "rejected"}).status_code, 409)
        exported = self.client.get(f"/api/runs/{run_id}/exports/coa.md")
        self.assertIn("approved", exported.text)
        self.assertIn('filename="MissionAlpha_BriefA_R1_coa.md"',
                      exported.headers["content-disposition"])
        self.assertEqual(self.client.get(f"/api/runs/{run_id}/exports/run.json").status_code, 404)

    def test_a_wrong_revision_label_fails_at_upload(self):
        form = {**FORM, "brief_id": "BriefA_R1"}
        del form["label"]  # derived label BriefA_R1_R1; the brief states BriefA_R1
        response = self.upload(form)
        self.assertEqual(response.status_code, 201, response.text)
        run = self.wait(response.json()["run_id"], {"error"})
        self.assertIn("Enter 'BriefA_R1' as the revision label", run["error"])
        states = {s["name"]: s["state"] for s in run["steps"]}
        self.assertEqual(states["upload"], "error")
        self.assertEqual(states["index"], "todo")
        self.assertFalse(run["has_review"])

    def test_clear_lets_an_approved_revision_start_again(self):
        run_id = self.paused_run()
        self.client.post(f"/api/runs/{run_id}/fields/missionStartTime/entries",
                         json={"value": "2026-11-26T09:00:00Z"})
        self.confirm_all(run_id)
        self.assertEqual(self.client.post(f"/api/runs/{run_id}/commit").status_code, 202)
        run = self.wait(run_id, {"feasible", "unresolved", "error", "blocked"})
        self.assertEqual(run["status"], "feasible", run)
        self.assertEqual(self.client.post(f"/api/runs/{run_id}/decision",
                                          json={"decision": "approved"}).status_code, 200)
        graph = run["staging_graph"]
        self.assertTrue(len(self.deps.store.load(ACTIVE_GRAPH)))
        # A second run of the same revision resumes it: nothing to review.
        again = self.upload().json()["run_id"]
        self.assertFalse(self.wait(again, {"feasible", "awaiting_review", "error"})["has_review"])

        cleared = self.client.delete(f"/api/runs/{run_id}")
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(sorted(cleared.json()["removed_runs"]), sorted([run_id, again]))
        self.assertEqual(self.client.get("/api/runs").json(), [])
        self.assertEqual(self.client.get(f"/api/runs/{run_id}").status_code, 404)
        self.assertNotIn(graph, self.deps.store.graphs(STAGING_PREFIX))
        self.assertEqual(len(self.deps.store.load(ACTIVE_GRAPH)), 0)
        self.assertEqual(len(self.deps.store.load(DRAFT_INDEX_GRAPH)), 0)
        # Uploading the same brief now starts from scratch and pauses for review.
        self.paused_run()

    def test_clear_removes_a_run_that_failed_at_upload(self):
        response = self.upload({**FORM, "label": "BriefA_R9"})
        run_id = response.json()["run_id"]
        self.wait(run_id, {"error"})
        self.assertEqual(self.client.delete(f"/api/runs/{run_id}").json(),
                         {"removed_runs": [run_id], "cleared": None})
        self.assertEqual(self.client.get("/api/runs").json(), [])

    def test_bare_address_serves_the_console_without_caching(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.headers["cache-control"], "no-cache")

    def test_unknown_run_ids_are_404(self):
        self.assertEqual(self.client.get("/api/runs/nope").status_code, 404)
        self.assertEqual(self.client.get("/api/runs/..%2F..%2Fetc").status_code, 404)


if __name__ == "__main__":
    unittest.main()
