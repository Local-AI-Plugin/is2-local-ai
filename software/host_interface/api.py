"""Operator console: a FastAPI backend over the brief pipeline, plus the static UI.

One operator uploads a brief, reviews and confirms the extracted fields, commits,
reads the candidate report and decides on the COA. The pipeline itself lives in
knowledge_base/briefs/pipeline.py; this module only drives it:

  POST /api/runs                          upload a brief; runs upload..verify, then pauses
  GET  /api/runs/{id}                     run status and per-step progress
  GET  /api/runs/{id}/intake              fields, source passages, intake preview, commit gate
  PATCH/DELETE /api/runs/{id}/entries/{e} edit or remove a value (POST .../revert to undo)
  POST /api/runs/{id}/fields/{f}/entries  add a value to a field
  PUT  /api/runs/{id}/fields/{f}/confirmed
  POST /api/runs/{id}/commit              409 while locked; else runs stage..export
  GET  /api/runs/{id}/candidate           candidate report
  GET  /api/runs/{id}/coa                 course of action and review status
  POST /api/runs/{id}/decision            approve or reject (InspectionPlanner.decide)
  GET  /api/runs/{id}/exports/{name}      intake-report.md, coa.md, candidate-report.md
  DELETE /api/runs/{id}                   clear the run's brief revision (briefs.clear):
                                          its graphs, index, runs and exports

Every review change re-runs the intake check on an in-memory copy (briefs.review);
nothing reaches the knowledge graph before commit.

  uvicorn api:app --app-dir software/host_interface --host 127.0.0.1 --port 8000
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "knowledge_base"))

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel, ValidationError  # noqa: E402
from rdflib import RDFS, URIRef  # noqa: E402

import briefs.pipeline as pipeline  # noqa: E402
from briefs.clear import ClearRefused, clear_revision  # noqa: E402
from briefs.documents import read_brief  # noqa: E402
from briefs.extraction import DEFAULT_MODEL, DEFAULT_PROMPT  # noqa: E402
from briefs.fields import EXTRACTED_FIELDS, FIELD_BY_NAME, FIELDS  # noqa: E402
from briefs.rdf import NEEDS_CLARIFICATION, Upload, typed_value  # noqa: E402
from briefs.reports import COVERAGE_LIMITS, local, ordered_steps, results  # noqa: E402
from briefs.review import Review, ReviewError  # noqa: E402
from kg.client import DRAFT_INDEX_GRAPH  # noqa: E402
from kg.namespaces import UGV  # noqa: E402
from planner.inspection import DECISIONS, P, S  # noqa: E402

LABELS = {"objectives": "Objectives", "enemyActivity": "Enemy activity", "terrain": "Terrain",
          "support": "Support", "missionCompletionDeadline": "Completion deadline",
          "missionStartTime": "Start time", "civilInfrastructure": "Civil infrastructure"}
REQUIRED = {f.name for f in FIELDS}
SUFFIXES = {".pdf", ".docx", ".txt"}
EXPORT_NAMES = {"intake-report.md", "coa.md", "candidate-report.md"}
# What the console shows while a node (or a phase reported within one) runs.
PHASE_TEXT = {"upload": "Reading the brief", "weights": "Loading weights",
              "chunks": "Indexing chunks", "extract": "Extracting mission details",
              "verify": "Checking the extraction against the brief",
              "stage": "Loading Knowledge Graph",
              "generate": "Making Intake Checks and planning the COA",
              "export": "Writing reports"}


class Value(BaseModel):
    value: str


class Confirmation(BaseModel):
    confirmed: bool


class Decision(BaseModel):
    decision: str
    note: str = ""


def stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class Runs:
    """Pipeline runs for one operator. State is saved to runs/<id>/state.json before
    each node, so a restarted server still shows every run; one worker thread per run."""

    def __init__(self, deps):
        self.deps = deps
        self.current = {}  # run id -> node running now
        self.phase = {}  # run id -> node, or a finer phase it reported (PHASE_TEXT)
        self.threads = {}  # run id -> its latest worker thread
        self.states = {}   # run id -> latest state (state.json is its durable copy)
        self.locks = {}
        self.guard = threading.Lock()

    def folder(self, run_id):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", run_id):
            raise HTTPException(404, "Unknown run")
        return pipeline.RUNS / run_id

    def lock(self, run_id):
        with self.guard:
            return self.locks.setdefault(run_id, threading.Lock())

    def load(self, run_id):
        """The latest state: from memory while this server runs, else from disk."""
        folder = self.folder(run_id)
        if run_id in self.states:
            return dict(self.states[run_id])
        path = folder / "state.json"
        if not path.exists():
            raise HTTPException(404, "Unknown run")
        return json.loads(path.read_text(encoding="utf-8"))

    def save(self, state):
        state = json.loads(json.dumps(state, default=str))
        self.states[state["run_id"]] = state
        folder = self.folder(state["run_id"])
        folder.mkdir(parents=True, exist_ok=True)
        # Write then rename, so a reader never sees a half-written file.
        temporary = folder / f"state.{threading.get_ident()}.tmp"
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        for attempt in range(20):
            try:
                os.replace(temporary, folder / "state.json")
                return
            except PermissionError:  # Windows: a reader has the file open
                time.sleep(0.05)
        temporary.unlink(missing_ok=True)

    def busy(self, run_id):
        return run_id in self.current

    def start(self, state, start="upload"):
        run_id = state["run_id"]
        self.current[run_id] = start
        self.phase[run_id] = start
        self.save(state)

        def on_node(name, current):
            if name:
                self.current[run_id] = name
                self.phase[run_id] = name
            self.save(current)

        def work():
            try:
                pipeline.run_sequential(state, self.deps, start=start, on_node=on_node)
            except Exception as exc:  # keep the run visible with its error
                failed = {**self.load(run_id), "status": "error",
                          "error": f"{type(exc).__name__}: {exc}"}
                self.save(failed)
            finally:
                self.current.pop(run_id, None)
                self.phase.pop(run_id, None)

        thread = threading.Thread(target=work, name=f"run-{run_id}", daemon=True)
        self.threads[run_id] = thread
        thread.start()
        return thread

    def join(self, timeout=None):
        """Wait for every worker (tests, shutdown)."""
        for thread in list(self.threads.values()):
            thread.join(timeout)

    def forget(self, run_id):
        """Remove a run's records (its folder and exports) from disk and memory."""
        self.states.pop(run_id, None)
        self.threads.pop(run_id, None)
        for folder in (self.folder(run_id), pipeline.EXPORTS / run_id):
            shutil.rmtree(folder, ignore_errors=True)

    def list(self):
        if not pipeline.RUNS.exists():
            return []
        states = [self.load(p.parent.name) for p in pipeline.RUNS.glob("*/state.json")]
        return sorted(states, key=lambda s: s["run_id"], reverse=True)


def create_app(deps=None):
    deps = deps or pipeline.Deps()
    runs = Runs(deps)
    deps.progress = lambda run_id, phase: runs.phase.__setitem__(run_id, phase)
    app = FastAPI(title="IS2 operator console")
    app.state.runs = runs

    def summary(state):
        completed = state.get("completed", [])
        running = runs.current.get(state["run_id"])
        status = state.get("status")
        steps = []
        for name in pipeline.NODES:
            if name in completed:
                step = "done"
            elif running == name:
                step = "running"
            elif status == "awaiting_review" and name == "stage":
                step = "paused"
            else:
                step = "todo"
            steps.append({"name": name, "state": step})
        if status == "error" and not running:
            # A node that reports an error is completed and routes to export, which
            # writes the failure report; a node that raised never completed.
            if completed[-1:] == ["export"] and len(completed) > 1:
                failed = next(s for s in steps if s["name"] == completed[-2])
            else:
                failed = next((s for s in steps if s["state"] == "todo"), None)
            if failed:
                failed["state"] = "error"
        return {"run_id": state["run_id"], "brief_id": state["brief_id"],
                "revision": state["revision"], "mission_id": state["mission_id"],
                "label": state.get("label"), "file_name": Path(state["file"]).name,
                "revision_label": pipeline.upload_of(state).label,
                "staging_graph": state.get("staging_graph"),
                "status": "running" if running else status, "error": state.get("error"),
                "phase": PHASE_TEXT.get(runs.phase.get(state["run_id"])) if running else None,
                "steps": steps, "candidate_version_id": state.get("candidate_version_id"),
                "has_review": bool(state.get("review_file")),
                "exports": sorted(Path(p).name for p in state.get("exports", [])
                                  if Path(p).name in EXPORT_NAMES)}

    def review_for(state):
        if not state.get("review_file"):
            raise HTTPException(409, "This run has no review: its brief revision was "
                                     "committed by an earlier run")
        return Review.load(state["review_file"])

    def intake_view(state, review):
        checked, gate = pipeline.review_status(state, runs.deps, review)
        parsed = read_brief(state["file"])
        record = json.loads(Path(state["extraction_file"]).read_text(encoding="utf-8"))
        fields = []
        for spec in EXTRACTED_FIELDS:
            entries = []
            for entry in review.entries:
                if entry.field != spec.name:
                    continue
                _, status, note = typed_value(spec, entry.value)
                entries.append({"id": entry.id, "value": entry.value, "origin": entry.origin,
                                "paragraph": entry.paragraph, "evidence": entry.evidence,
                                "extracted": entry.extracted, "edited": entry.edited,
                                "removed": entry.removed,
                                "clarification": note if status == NEEDS_CLARIFICATION else None})
            live = [e for e in entries if not e["removed"]]
            changed = any(e["edited"] or e["removed"] or e["origin"] == "operator"
                          for e in entries)
            if spec.name in review.confirmed:
                status = "confirmed"
            elif changed:
                status = "edited"
            elif any(e["clarification"] for e in live):
                status = "clarify"
            elif not live:
                status = "missing" if spec.name in REQUIRED else "empty"
            else:
                status = "to review"
            fields.append({"name": spec.name, "label": LABELS[spec.name],
                           "factor": spec.factor_name, "required": spec.name in REQUIRED,
                           "confirmed": spec.name in review.confirmed, "status": status,
                           "entries": entries})
        return {"run_id": state["run_id"], "committed": review.committed,
                "fields": fields,
                "passages": [{"paragraph": p.paragraph, "heading": p.heading,
                              "sentences": p.sentences} for p in parsed.passages],
                "uncited": record.get("coverage", {}).get("uncited_sentences", []),
                "rejected": record["verification"].get("rejected", []),
                "checks": checked, "gate": gate}

    def change(run_id, action):
        """Apply one review change under the run's lock and return the new view."""
        with runs.lock(run_id):
            state = runs.load(run_id)
            review = review_for(state)
            try:
                action(review)
            except ReviewError as exc:
                raise HTTPException(409, str(exc))
            review.save(state["review_file"])
            return intake_view(state, review)

    def draft_of(state):
        version = state.get("candidate_version_id")
        if not version:
            raise HTTPException(409, f"No candidate for this run (status: {state.get('status')})")
        return URIRef(version), runs.deps.store.load(version)

    @app.get("/api/health")
    def health():
        return {"model": DEFAULT_MODEL, "prompt": DEFAULT_PROMPT}

    @app.get("/api/runs")
    def list_runs():
        return [summary(s) for s in runs.list()]

    @app.post("/api/runs", status_code=201)
    async def create_run(file: UploadFile = File(...), brief_id: str = Form(...),
                         revision: str = Form(...), mission_id: str = Form(...),
                         label: str | None = Form(None)):
        try:
            upload = Upload(brief_id=brief_id, revision=revision, mission_id=mission_id,
                            revision_label=label or None)
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]["msg"])
        name = Path(file.filename or "").name
        if Path(name).suffix.lower() not in SUFFIXES:
            raise HTTPException(422, "Upload a PDF, DOCX or TXT brief")
        run_id = f"{stamp()}-{upload.label}"
        folder = runs.folder(run_id) / "upload"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(await file.read())
        state = {"file": str(path), "brief_id": brief_id, "revision": revision,
                 "mission_id": mission_id, "label": upload.label,
                 "snapshot": str(S.Snapshot1030), "namespace": "brief",
                 "model": DEFAULT_MODEL, "prompt": DEFAULT_PROMPT, "run_id": run_id,
                 "review": True, "completed": []}
        runs.start(state)
        return summary(state)

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return summary(runs.load(run_id))

    @app.delete("/api/runs/{run_id}")
    def clear_run(run_id: str):
        """Clear the run's brief revision so the document can be uploaded again from
        scratch: every run of that revision, its exports, search index and knowledge
        graph records (including an approved COA). A run that never registered its
        revision (it failed at upload) is just removed."""
        state = runs.load(run_id)
        graph = state.get("staging_graph")
        affected = [s["run_id"] for s in runs.list()
                    if s["run_id"] == run_id or (graph and s.get("staging_graph") == graph)]
        if any(runs.busy(r) for r in affected):
            raise HTTPException(409, "A run of this revision is still working")
        cleared = None
        if graph:
            try:
                cleared = clear_revision(runs.deps.store, graph, runs.deps.index_root)
            except ClearRefused as exc:
                raise HTTPException(409, str(exc))
        for r in affected:
            runs.forget(r)
        return {"removed_runs": affected, "cleared": cleared}

    @app.get("/api/runs/{run_id}/intake")
    def get_intake(run_id: str):
        with runs.lock(run_id):
            state = runs.load(run_id)
            return intake_view(state, review_for(state))

    @app.patch("/api/runs/{run_id}/entries/{entry_id}")
    def edit_entry(run_id: str, entry_id: str, body: Value):
        return change(run_id, lambda r: r.edit(entry_id, body.value))

    @app.post("/api/runs/{run_id}/entries/{entry_id}/revert")
    def revert_entry(run_id: str, entry_id: str):
        return change(run_id, lambda r: r.revert(entry_id))

    @app.delete("/api/runs/{run_id}/entries/{entry_id}")
    def remove_entry(run_id: str, entry_id: str):
        return change(run_id, lambda r: r.remove(entry_id))

    @app.post("/api/runs/{run_id}/fields/{field}/entries")
    def add_entry(run_id: str, field: str, body: Value):
        return change(run_id, lambda r: r.add(field, body.value))

    @app.put("/api/runs/{run_id}/fields/{field}/confirmed")
    def confirm_field(run_id: str, field: str, body: Confirmation):
        if field not in FIELD_BY_NAME:
            raise HTTPException(404, "Unknown field")
        return change(run_id, lambda r: r.confirm(field, body.confirmed))

    @app.post("/api/runs/{run_id}/commit", status_code=202)
    def commit(run_id: str):
        with runs.lock(run_id):
            state = runs.load(run_id)
            if runs.busy(run_id):
                raise HTTPException(409, "The run is busy")
            review = review_for(state)
            if state.get("status") != "awaiting_review":
                raise HTTPException(409, f"The run is not awaiting review "
                                         f"(status: {state.get('status')})")
            _, gate = pipeline.review_status(state, runs.deps, review)
            if gate["locked"]:
                raise HTTPException(409, {"message": "Commit is locked",
                                          "reasons": gate["reasons"]})
            review.committed = True
            review.save(state["review_file"])
            state = {**state, "status": None, "error": None}
            runs.start(state, start="stage")
            return summary(state)

    @app.get("/api/runs/{run_id}/candidate")
    def get_candidate(run_id: str):
        state = runs.load(run_id)
        version, draft = draft_of(state)
        report = draft.value(version, UGV.hasCandidateReport)
        rows = [{"check": c, "outcome": o, "explanation": e, "detail": d}
                for c, o, e, d in results(draft, report)]
        index = runs.deps.store.load(DRAFT_INDEX_GRAPH)
        return {"version": str(version), "report": str(report),
                "candidate_status": str(index.value(version, P.candidateStatus)),
                "checked_at": str(draft.value(report, UGV.checkedAt)),
                "coverage": str(draft.value(report, UGV.checkCoverage)),
                "intake_report": str(draft.value(version, P.intakeReport)),
                "results": rows,
                "unresolved": [r for r in rows if r["outcome"] == "unresolved"],
                "blocking": [r for r in rows if r["outcome"] in {"violation", "error"}],
                "coverage_limits": COVERAGE_LIMITS}

    @app.get("/api/runs/{run_id}/coa")
    def get_coa(run_id: str):
        state = runs.load(run_id)
        version, draft = draft_of(state)
        plan = draft.value(version, UGV.specifiesPlan)
        mission = draft.value(None, UGV.hasCandidate, draft.value(version, UGV.versionOf))
        steps = []
        for position, step in enumerate(ordered_steps(draft, plan), 1):
            task = draft.value(draft.value(step, UGV.usesSpecification), UGV.taskName)
            if draft.value(step, UGV.movementOrigin) is not None:
                action = (f"Move from {local(draft.value(step, UGV.movementOrigin))} "
                          f"to {local(draft.value(step, UGV.movementDestination))}")
            else:
                action = f"Observe {local(draft.value(step, UGV.observationSite))}"
            steps.append({"position": position, "action": action,
                          "task": str(task) if task else ""})
        objectives = [{"condition": str(draft.value(o, UGV.desiredCondition)),
                       "area": local(draft.value(o, UGV.objectiveArea))}
                      for o in sorted(draft.objects(mission, UGV.hasObjective), key=str)]
        limits = [{"value": str(draft.value(c, UGV.limitValue)),
                   "description": str(draft.value(c, UGV.description))}
                  for c in draft.objects(mission, UGV.setsLimit)]
        index = runs.deps.store.load(DRAFT_INDEX_GRAPH)
        decision = None
        record = index.value(version, P.decision)
        if record is not None:
            decision = {"decision": str(draft.value(record, UGV.decision)),
                        "decided_by": str(draft.value(record, UGV.decidedBy)),
                        "decided_at": str(draft.value(record, UGV.decidedAt)),
                        "note": str(draft.value(record, RDFS.comment) or "")}
        return {"version": str(version), "mission_id": str(draft.value(mission, UGV.missionId)),
                "vehicle": local(draft.value(mission, UGV.assignsVehicle)),
                "candidate_status": str(index.value(version, P.candidateStatus)),
                "review_status": str(index.value(version, P.reviewStatus)),
                "steps": steps, "objectives": objectives, "deadlines": limits,
                "decision": decision}

    @app.post("/api/runs/{run_id}/decision")
    def decide(run_id: str, body: Decision):
        if body.decision not in DECISIONS:
            raise HTTPException(422, f"Decision must be one of {DECISIONS}")
        with runs.lock(run_id):
            state = runs.load(run_id)
            version, _ = draft_of(state)
            try:
                result = runs.deps.planner_for().decide(str(version), body.decision,
                                                        "operator", note=body.note)
            except ValueError as exc:
                raise HTTPException(409, str(exc))
            # Re-render the exports so coa.md shows the decision.
            pipeline.export_node(state, runs.deps)
            return result

    @app.get("/api/runs/{run_id}/exports/{name}")
    def get_export(run_id: str, name: str):
        runs.load(run_id)  # validates the run
        if name not in EXPORT_NAMES:
            raise HTTPException(404, "Unknown export")
        path = pipeline.EXPORTS / run_id / name
        if not path.exists():
            raise HTTPException(404, "Not exported yet")
        # Mission and revision in the name, so downloads from different runs differ.
        state = runs.load(run_id)
        label = pipeline.upload_of(state).label
        return FileResponse(path, media_type="text/markdown",
                            filename=f"{state['mission_id']}_{label}_{name}")

    @app.middleware("http")
    async def no_stale_ui(request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    static = HERE / "static"
    if static.exists():
        app.mount("/", StaticFiles(directory=static, html=True), name="static")
    return app


def __getattr__(name):
    # `uvicorn api:app` builds the app on first use, so importing this module (tests)
    # does not construct the default Fuseki-backed dependencies.
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
