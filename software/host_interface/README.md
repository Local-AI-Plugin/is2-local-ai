# Operator console

A browser UI for one operator to take a mission brief from upload to a COA decision:

1. **Upload** a brief (PDF, DOCX or TXT) with its brief ID, revision and mission ID.
   The pipeline parses, indexes and extracts it on the board, verifies every record
   against the brief, then **pauses before anything is written to the knowledge graph**.
2. **Intake**: review each extracted field next to its source paragraph. Edit, remove
   or add values. Every change re-runs the intake check on an in-memory copy of what
   would be committed. **Commit** stays locked until every field is confirmed and no
   result blocks; editing a confirmed field clears its confirmation.
3. **Candidate report**: the planner's checks on the generated COA, with unresolved
   findings (such as deadline feasibility) called out for the operator's judgment.
4. **COA**: the plan steps and mission details; approve or reject with a note.
   Approval goes through `InspectionPlanner.decide` and copies the records into the
   active graph.

`api.py` is a FastAPI app over `knowledge_base/briefs/pipeline.py`; `static/` is plain
HTML, CSS and JS with no build step and no external requests, so it works offline on
the Rock 5T. Endpoints are listed at the top of `api.py`.

## How operator edits are recorded

Nothing from the review reaches the knowledge graph until commit
(`knowledge_base/briefs/review.py`). At commit, stage writes:

- the extracted records as before; an edited one keeps status `superseded` (and
  `b:supersededBy` the operator value), a removed one `withdrawn`;
- each operator value as its own assertion with `b:enteredBy "operator"`,
  `b:replaces` the record it edits, and a `sourceLocation` such as
  `Operator entry; see BriefA_R1, paragraph 5` (or `Operator entry` for an added value);
- a `b:OperatorReview` record listing every confirmed field.

Intake and the mission builder count only `active` assertions, so the reports show
both what the model extracted and what the operator committed.

Blocking results: intake violations or errors (a missing required field, conflicting
deadlines, a deadline that does not parse) and blocking mission builder findings
(an objective naming no known area, no or several vehicles). Unresolved checks and
values that need clarification do not block.

## Starting again

The console opens on a home page: upload a brief, or continue one already loaded.
A brief revision is written once, so uploading the same document again resumes it.
To start over, use **Clear** on the home page (`DELETE /api/runs/{id}`,
`knowledge_base/briefs/clear.py`). It removes every run of that revision, their
reports, its search index, its staging graph and draft COAs, and an approved COA's
records in the active graph (rebuilt from the approvals that remain). A revision that
a later revision supersedes must be cleared after that later one.

## Run

Fuseki and the model server must be running, as for `briefs/pipeline.py`.

```sh
pip install -r software/knowledge_base/requirements.txt -r software/host_interface/requirements.txt
python -m uvicorn api:app --app-dir software/host_interface --host 127.0.0.1 --port 8000
```

Run these with the project venv's Python (activate it first, or call
`<venv>\Scripts\python.exe` directly); a bare `uvicorn` is only on PATH inside an
activated venv.

Open http://127.0.0.1:8000. Runs are kept under `knowledge_base/logs/pipeline/<run>/`
(`state.json`, `extraction.json`, `review.json`) and reports under
`knowledge_base/exports/<run>/`.

## Test

From `software/knowledge_base` (mocked model, in-memory store, real planner):

```sh
python -m unittest tests.test_brief_review
python -m unittest discover -s ../host_interface/tests
```

## Not yet covered

- **Request revision** of a COA. Committed assertions are written once per brief
  revision, so a revision means a new brief revision or a planner revise; the flow is
  still to be decided.
- Fonts: the UI uses Inter and JetBrains Mono when installed, else system fonts.
