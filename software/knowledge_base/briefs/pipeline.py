"""Upload a brief and run it through extraction, evidence checks, staging, the
existing generation service and report export.

Nodes, in order (LangGraph StateGraph, or run_sequential() without LangGraph):

  upload    parse the file once, register the revision (hash, passages)
  index     index the revision's passages in local RAG (scoped to that revision)
  extract   call the local model with the complete brief; save the raw response
  verify    regroup and verify every record against the parsed passages; with
            review=True the run pauses here (status awaiting_review) until the
            operator commits the review (briefs/review.py)
  stage     commit verified assertions; derive mission records from local inputs
  generate  InspectionPlanner.generate(): it runs intake (once) and, when intake
            passes, plans, validates and saves a pending draft
  export    render intake-report.md, coa.md, candidate-report.md from the store

State holds identifiers and file references only: the revision, staging graph,
snapshot, extraction record file, intake report, candidate version and report.

Retry and resume: every node checks the store first. Re-running a revision reuses
its registration, committed assertions, derivation, intake report and draft, so no
record is written twice. With LangGraph, a SQLite checkpointer also lets a failed
run resume from the last completed node (same --thread).

Approval and promotion to the active graph stay separate human actions
(inspection_planner.py decide).

  python -m briefs.pipeline briefs/BriefA_R1.txt --brief-id BRIEF-Alpha --revision 1 \
      --mission-id MissionAlpha --label BriefA_R1
"""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import TypedDict

from rdflib import URIRef

import briefs.index as brief_index
from briefs.documents import UnreadableBrief, read_brief
from briefs.extraction import (DEFAULT_MODEL, DEFAULT_PROMPT, PROMPTS, SENTENCE_FIRST, call_model,
                              json_payload, messages, ollama_base, prompt_fingerprint, regroup,
                              sentence_coverage, verify)
from briefs.fields import response_schema
from briefs.mission import SCENARIO_1_INPUTS, stage_mission
from briefs.rdf import FusekiBriefStore, RevisionConflict, Upload, commit, register
from briefs.reports import export, latest_intake_report
from briefs.review import Review, gate, preview
from kg.client import DRAFT_INDEX_GRAPH, ROOT
from planner.inspection import S, InspectionPlanner, P
from kg.namespaces import UGV

RUNS = ROOT / "logs" / "pipeline"
EXPORTS = ROOT / "exports"
CHECKPOINTS = ROOT / "logs" / "pipeline_checkpoints.sqlite"
NODES = ("upload", "index", "extract", "verify", "stage", "generate", "export")


class PipelineState(TypedDict, total=False):
    # Inputs
    file: str
    brief_id: str
    revision: str
    mission_id: str
    label: str
    snapshot: str
    namespace: str
    model: str
    prompt: str
    run_id: str
    review: bool              # pause after verify for operator review
    # References written by nodes
    revision_iri: str
    staging_graph: str
    document_sha256: str
    index: str
    extraction_file: str
    review_file: str
    resumed: list
    assertions: int
    builder_findings: list
    intake_report_id: str
    candidate_version_id: str
    candidate_report_id: str
    status: str
    error: str
    exports: list
    completed: list


@dataclass
class Deps:
    store: object = field(default_factory=FusekiBriefStore)
    caller: object = call_model
    index_root: Path = brief_index.INDEX_ROOT
    embedder: object = None
    inputs: tuple = SCENARIO_1_INPUTS
    planner: object = None
    fail_at: str | None = None  # test hook: raise once in this node
    progress: object = None  # progress(run_id, phase): finer steps within a node (UI)

    def planner_for(self):
        return self.planner or InspectionPlanner(self.store)


def upload_of(state):
    return Upload(brief_id=state["brief_id"], revision=state["revision"],
                  mission_id=state["mission_id"], revision_label=state.get("label"))


def registration_of(state, deps):
    parsed = read_brief(state["file"])
    return parsed, register(deps.store, parsed, upload_of(state), state["namespace"])


def record_file(state, name):
    return RUNS / state["run_id"] / name


def done(state, node, **updates):
    return {**updates, "completed": [*state.get("completed", []), node]}


def maybe_fail(deps, node):
    if deps.fail_at == node:
        deps.fail_at = None
        raise RuntimeError(f"Injected failure in {node}")


# Nodes ---------------------------------------------------------------------------------

def upload(state, deps):
    maybe_fail(deps, "upload")
    try:
        parsed, registration = registration_of(state, deps)
    except (UnreadableBrief, RevisionConflict, ValueError) as exc:
        return done(state, "upload", status="error", error=f"{type(exc).__name__}: {exc}")
    resumed = ["upload"] if registration.existing else []
    return done(state, "upload", revision_iri=str(registration.brief),
                staging_graph=registration.graph, document_sha256=parsed.sha256,
                resumed=resumed)


def index(state, deps):
    maybe_fail(deps, "index")
    parsed = read_brief(state["file"])
    report = deps.progress and (lambda phase: deps.progress(state["run_id"], phase))
    manifest = brief_index.build(state["revision_iri"], upload_of(state).label, parsed,
                                 root=deps.index_root, model=deps.embedder, progress=report)
    resumed = state.get("resumed", []) + (["index"] if manifest["reused"] else [])
    return done(state, "index", index=str(brief_index.index_dir(state["revision_iri"],
                                                                deps.index_root)),
                resumed=resumed)


def already_committed(state, deps):
    graph = deps.store.load(state["staging_graph"])
    return any(True for _ in graph.objects(URIRef(state["revision_iri"]), UGV.supplies))


def extract(state, deps):
    maybe_fail(deps, "extract")
    if already_committed(state, deps):
        return done(state, "extract", resumed=state.get("resumed", []) + ["extract"])
    parsed = read_brief(state["file"])
    version = PROMPTS[state["prompt"]]
    turns = messages(parsed, state["prompt"])
    response = deps.caller(turns, model=state["model"], base=ollama_base(),
                           schema=response_schema(version.response_model))
    path = record_file(state, "extraction.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"revision": state["revision_iri"], "model": state["model"],
                                "prompt_version": state["prompt"],
                                "prompt_sha256": prompt_fingerprint(state["prompt"]),
                                "messages": turns, "response": response}, indent=2),
                    encoding="utf-8")
    return done(state, "extract", extraction_file=str(path))


def verify_node(state, deps):
    maybe_fail(deps, "verify")
    if not state.get("extraction_file"):
        return done(state, "verify")
    record = json.loads(Path(state["extraction_file"]).read_text(encoding="utf-8"))
    parsed = read_brief(state["file"])
    content, unassigned = json_payload(record["response"]["content"]), []
    model = PROMPTS[record["prompt_version"]].response_model
    if model in SENTENCE_FIRST:
        content, unassigned = regroup(content, model)
    verification = verify(parsed, content)
    record.update(six_field_json=content, verification=verification.as_dict(),
                  coverage=sentence_coverage(parsed, verification, unassigned))
    Path(state["extraction_file"]).write_text(json.dumps(record, indent=2), encoding="utf-8")
    if state.get("review"):
        path = record_file(state, "review.json")
        if not path.exists():
            Review.from_extraction(record).save(path)
        return done(state, "verify", status="awaiting_review", review_file=str(path))
    return done(state, "verify")


class StoredVerification:
    """Verification rebuilt from the extraction record file."""

    def __init__(self, data):
        from briefs.extraction import Record
        self.data = data
        self.accepted = [Record(**r) for r in data["accepted"]]

    def as_dict(self):
        return self.data


def stored_extraction(state):
    """The extraction record stage commits, with its verification rebuilt."""
    record = json.loads(Path(state["extraction_file"]).read_text(encoding="utf-8"))
    return {**record, "verification": StoredVerification(record["verification"])}


def review_status(state, deps, review):
    """Preview what committing `review` would produce, and whether commit is allowed."""
    _, registration = registration_of(state, deps)
    checked = preview(deps.store, registration, stored_extraction(state), review,
                      state["snapshot"], deps.inputs)
    return checked, gate(review, checked)


def stage(state, deps):
    maybe_fail(deps, "stage")
    parsed, registration = registration_of(state, deps)
    resumed = list(state.get("resumed", []))
    if state.get("extraction_file"):
        review = None
        if state.get("review_file"):
            review = Review.load(state["review_file"])
            if not review.committed:
                return done(state, "stage", status="error",
                            error="The operator review has not been committed")
        committed = commit(deps.store, registration, stored_extraction(state), review=review)
        if not committed["committed"]:
            resumed.append("commit")
    findings, created = stage_mission(deps.store, registration, state["snapshot"], deps.inputs)
    if not created:
        resumed.append("derivation")
    graph = deps.store.load(registration.graph)
    count = len(set(graph.objects(registration.brief, UGV.supplies)))
    blocking = [f for f in findings if f["blocking"]]
    updates = {"assertions": count, "builder_findings": findings, "resumed": resumed}
    if blocking:
        updates["status"] = "blocked"
        updates["error"] = "; ".join(f["message"] for f in blocking)
    return done(state, "stage", **updates)


def existing_generation(state, deps):
    """A draft or intake report from an earlier run of this exact revision."""
    index = deps.store.load(DRAFT_INDEX_GRAPH)
    for version in index.subjects(P.stagingGraph, URIRef(state["staging_graph"])):
        draft = deps.store.load(version)
        if (str(draft.value(version, P.briefRevision)) == state["revision_iri"]
                and str(draft.value(version, UGV.planningBaseline)) == state["snapshot"]
                and draft.value(version, P.revises) is None):
            return {"status": str(index.value(version, P.candidateStatus)),
                    "candidate_version_id": str(version),
                    "candidate_report_id": str(draft.value(version, UGV.hasCandidateReport)),
                    "intake_report_id": str(draft.value(version, P.intakeReport))}
    staging = deps.store.load(state["staging_graph"])
    report = latest_intake_report(staging, URIRef(state["revision_iri"]))
    if report is not None:
        failed = {str(staging.value(r, UGV.outcome))
                  for r in staging.objects(report, UGV.containsResult)} & {"violation", "error"}
        if failed:
            return {"status": "blocked", "intake_report_id": str(report)}
    return None


def generate(state, deps):
    maybe_fail(deps, "generate")
    previous = existing_generation(state, deps)
    if previous:
        return done(state, "generate", resumed=state.get("resumed", []) + ["generate"],
                    **previous)
    result = deps.planner_for().generate(state["revision_iri"], state["snapshot"])
    updates = {"status": result["status"], "intake_report_id": result.get("intake_report_id")}
    for key in ("candidate_version_id", "candidate_report_id"):
        if result.get(key):
            updates[key] = result[key]
    if result["status"] not in {"feasible", "blocked", "infeasible", "unresolved",
                                "invalid_candidate"}:
        updates["error"] = result.get("error") or result.get("reason")
    return done(state, "generate", **updates)


def export_node(state, deps):
    maybe_fail(deps, "export")
    directory = EXPORTS / state["run_id"]
    paths = []
    if state.get("staging_graph"):
        paths = export(deps.store, directory, staging_graph=state["staging_graph"],
                       brief=state["revision_iri"], version=state.get("candidate_version_id"))
    directory.mkdir(parents=True, exist_ok=True)
    summary = {k: v for k, v in state.items() if k != "completed"}
    (directory / "run.json").write_text(json.dumps(summary, indent=2, default=str),
                                        encoding="utf-8")
    return done(state, "export", exports=paths + [str(directory / "run.json")])


NODE_FUNCTIONS = {"upload": upload, "index": index, "extract": extract, "verify": verify_node,
                  "stage": stage, "generate": generate, "export": export_node}


def next_node(state, node):
    """Routing: errors and blocked staging go straight to export; intake owns its gate."""
    if node == "export":
        return None
    if node in ("upload", "stage") and state.get("status") in {"error", "blocked"}:
        return "export"
    if node == "verify" and state.get("status") == "awaiting_review":
        return None  # resume with run_sequential(..., start="stage") after commit
    return NODES[NODES.index(node) + 1]


def run_sequential(state, deps, start="upload", on_node=None):
    """Run the nodes in order without LangGraph (no checkpoint; store-level idempotency).

    `start` resumes a paused run (after review, "stage"). `on_node(name, state)` is
    called before each node runs and after the last, with name None.
    """
    node = start
    while node:
        if on_node:
            on_node(node, state)
        state = {**state, **NODE_FUNCTIONS[node](state, deps)}
        node = next_node(state, node)
    if on_node:
        on_node(None, state)
    return state


def build_graph(deps, checkpointer=None):
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(PipelineState)
    for name in NODES:
        graph.add_node(name, lambda state, fn=NODE_FUNCTIONS[name]: fn(state, deps))
    graph.add_edge(START, "upload")
    for name in NODES[:-1]:
        graph.add_conditional_edges(name, lambda state, node=name: next_node(state, node) or END)
    graph.add_edge("export", END)
    return graph.compile(checkpointer=checkpointer)


def initial_state(args):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    label = args.label or f"{args.brief_id}_R{args.revision}"
    return {"file": str(Path(args.file).resolve()), "brief_id": args.brief_id,
            "revision": args.revision, "mission_id": args.mission_id, "label": label,
            "snapshot": args.snapshot, "namespace": args.namespace, "model": args.model,
            "prompt": args.prompt, "run_id": args.run_id or f"{stamp}-{label}",
            "completed": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file")
    parser.add_argument("--brief-id", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--mission-id", required=True)
    parser.add_argument("--label")
    parser.add_argument("--snapshot", default=str(S.Snapshot1030))
    parser.add_argument("--namespace", default="brief")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, choices=sorted(PROMPTS))
    parser.add_argument("--run-id", help="export folder name (default: time and label)")
    parser.add_argument("--thread", help="LangGraph thread ID; reuse it to resume a run")
    parser.add_argument("--sequential", action="store_true",
                        help="run without LangGraph (no checkpoint)")
    parser.add_argument("--fail-at", choices=NODES, help="test hook: fail once in this node")
    args = parser.parse_args()
    deps = Deps(fail_at=args.fail_at)
    if args.sequential:
        state = run_sequential(initial_state(args), deps)
    else:
        from langgraph.checkpoint.sqlite import SqliteSaver

        CHECKPOINTS.parent.mkdir(exist_ok=True)
        thread = args.thread or f"{args.namespace}:{args.brief_id}:r{args.revision}:{args.snapshot}"
        config = {"configurable": {"thread_id": thread}}
        with SqliteSaver.from_conn_string(str(CHECKPOINTS)) as saver:
            app = build_graph(deps, saver)
            snapshot = app.get_state(config)
            if snapshot.next:  # an interrupted run: resume from the last checkpoint
                print(f"Resuming thread {thread} at {list(snapshot.next)}")
                state = app.invoke(None, config)
            elif snapshot.values.get("completed", [])[-1:] == ["export"]:
                print(f"Thread {thread} already completed; returning its state")
                state = snapshot.values
            else:
                state = app.invoke(initial_state(args), config)
    print(json.dumps({k: v for k, v in state.items() if k not in ("file",)}, indent=2,
                     default=str))


if __name__ == "__main__":
    main()
