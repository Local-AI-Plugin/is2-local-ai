# Local AI Plug-In: Jena/Fuseki starter

Read `Implementation_Guide.md` for background, configuration, queries, reasoning choices, resource planning, and references.

## Native quick start

1. Install Java 21+ and extract Apache Jena Fuseki 6.2.0.
2. Open a terminal in this directory and start the server:

```bash
java -Xms128m -Xmx512m -jar /YOUR/PATH/apache-jena-fuseki-6.2.0/fuseki-server.jar --config=config.ttl --localhost
```

3. Keep that terminal running. In a second terminal here:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python client.py
python smoke.py
```

On Windows PowerShell activate with `.venv\Scripts\Activate.ps1` instead of `source`.

Open http://127.0.0.1:3030/ for the server UI. Wait for startup to finish before running the client.

## Docker alternative

Fuseki is the `fuseki` service of the root stack (`compose.yaml` at the repo root, built from this directory's `Dockerfile`). From the repo root:

```bash
docker compose up -d --build
docker compose logs -f fuseki
```

It listens on `127.0.0.1:3030`, so the host-side client works as above. Inside the stack, the `app` service reaches it as `http://fuseki:3030/kg`. Named volumes preserve database and server work-area data. Do not use `down -v` unless you intend to delete those volumes.

## Scope

- Synthetic tasks, evidence, and a proposed minimal vocabulary.
- TDB2 persistence and named graphs.
- Validation using an explicitly configured SHACL endpoint.
- Restricted subclass-based type materialization; not full RDFS or OWL reasoning.
- Fixed task lookup exposed as an optional Qwen-Agent tool.
- Bootstrap replaces demo schema/staging/accepted/inferred graphs. Use a disposable dataset.
- One trusted writer. Validation and promotion are separate requests.
- Query endpoints have no per-user authorization in this example. Keep access local.

## Optional agent

Install `qwen-agent`, set `LOCAL_MODEL_NAME` to an existing locally served model ID and `LOCAL_MODEL_URL` to its OpenAI-compatible endpoint, then run `python agent.py`. No model is bundled, downloaded, or started here.

## Validation performed

Native server/HTTP workflow tested with Fuseki 6.2.0, Java 21, Requests 2.34.2, RDFLib 7.6.0. Loading, SHACL acceptance/rejection, graph separation, type materialization, task lookup, invalid identifier rejection, and persistence after restart passed.

Docker build, live Qwen-Agent inference, and the guide's illustrative Java API fragment were not executed.

## KG query tests (UGV Scenario 1)

Standalone path, separate from RAG: **Fuseki → Python → Qwen**. Python runs a saved
competency-question (CQ) SPARQL query and gives Qwen only the rows. Qwen never writes SPARQL.

Data: `docs/knowledge/UGV_Mission_Planning_Ontology.rdf` (classes, restrictions) and
`docs/knowledge/UGV_Scenario_1_Individuals.rdf` (individuals). The files share no triples.
Both are needed, because Fuseki does not follow the Scenario file's `owl:imports`.

```bash
python load_kg.py      # REPLACES the schema and Scenario 1 staging graphs (see below)
python kg_smoke.py     # no LLM: expected CQ1.1 rows, name resolution, input rejection
```

#### Graphs

The default graph is not used. Each graph holds data at one stage of the workflow:

| Graph | Holds | Written by |
|---|---|---|
| `urn:is2:graph:schema` | The ontology | `load_kg.py` |
| `urn:is2:graph:staging:<name>` | One self-contained submission: briefs, missions, objectives, areas, tasks, vehicle profile and snapshot, plus their intake reports | `load_kg.py` (Scenario 1 is `staging:scenario-1`), intake check |
| `<draft version IRI>` | One draft COA version, its plan, the input it was planned from, and its candidate report | Planner |
| `urn:is2:graph:drafts` | Index of draft versions: staging graph, mission, review status | Planner |
| `urn:is2:graph:active` | Approved data only: the staging graph and the approved draft | Planner `decide` |

The saved CQ queries have no `GRAPH`/`FROM`. `kg_query.py` sends the schema and Scenario 1
staging graphs as the query's default graph (`default-graph-uri`), set by `CQ_GRAPHS`.
The demo graphs used by `client.py`/`smoke.py` are separate and untouched.

A dataset loaded by an older `load_kg.py` has both files in the default graph. Run
`python load_kg.py --drop-default` once to load the named graphs and empty it.

### Test 1: can Qwen explain known graph results?

```bash
python kg_query.py cq1_1 --rows-only   # rows + PASS/FAIL against queries/cq1_1.expected.json
python kg_query.py cq1_1               # rows, then Qwen's answer from those rows only
python kg_query.py cq1_1 --task "Observe an inspection area" --mission MissionAlphaBravo
```

Check the rows before reading the answer. If the rows are wrong, the problem is the
graph or the query. If the rows are right but the answer is wrong, the problem is the model.

### Test 2: can Qwen pick the right lookup?

```bash
python kg_agent.py                     # scores queries/paraphrases.json
python kg_agent.py "your question"
```

`query_kg` takes a `query_id` (enum from `queries/registry.json`) plus entity names. The code
resolves each name to exactly one IRI of the expected class (local name or label, escaped
literal) and fills the template's `{{param}}` with `<IRI>`, or `UNDEF` when omitted. Unknown
or ambiguous names come back to the model with the known names.

Runs are appended to `logs/kg_runs.jsonl` (gitignored).

### Adding a CQ

Put the working Protégé query in `queries/<id>.rq`, plus a `<id>_template.rq` with
`{{param}}` placeholders and `<id>.expected.json`. Then add an entry to `registry.json` and
paraphrases to `paraphrases.json`.

### LLM access

The scripts call Ollama's OpenAI-compatible API at `$OLLAMA_URL/v1` (default
`http://127.0.0.1:11434`) with `$KG_MODEL` (default `qwen3:4b-instruct-2507-q4_K_M`). They check
first and exit with a clear message if Ollama or the model is missing. The root stack's `ollama`
service serves both the host (`127.0.0.1:11434`) and the `app` service, so either works:

```bash
python kg_agent.py                                                     # host venv
docker compose run --rm app software/knowledge_base/kg_agent.py        # from the repo root
```

Only one Ollama can use the `local-ai-models` volume at a time: stop the standalone
`local-ai-ollama` container first. To compare LLM / RAG / KG / RAG + KG answers on the same
question, use `software/runtime/ask.py` (see [software/README.md](../README.md)).

### Caveats

- Fuseki runs no OWL reasoner. CQs that depend on entailments must encode them, as the
  `owl:hasValue` UNION branch in CQ1.1 does.
- Graph writes are separate requests with no transaction across graphs. Run one writer at a time.

## Local inspection input validation

`kg_checks.check_intake` takes the submitted graph, the exact brief
revision IRI, and the applicable `kg_validation.FieldRule` entries. Each rule
identifies a completeness requirement, its affected subject, the field, the
expected assertion class, and the value datatype. Use the rule flags for source
requirements and single-valued fields. Only active assertions linked by
`supplies` from the submitted revision count toward completeness.

Call `kg_checks.check_candidate(graph, version)` with an RDFLib graph that
contains the draft. Validation sees only the submitted version and the records
it references (its course of action, plan, steps, tasks, requirements,
prerequisites, conditions, and baseline), so other drafts in the same graph
cannot add findings to its report. Each check returns the outcome and an RDF
report graph that the caller can persist. A conforming candidate's capability
readiness conditions are marked unresolved pending an evidence assessment.

Both checks also run `kg_checks.check_report` on the generated report and
return its outcome as `report_integrity`. Persist the report only when that
status is `conforms`. `report_shapes.ttl` requires exactly one
`checkedBriefRevision` or `checkedVersion` link with its matching backlink, a
`checkedAt` timestamp, at least one `containsResult`, and a `resultOf` backlink
on every result.

`kg_validation.validate_input` accepts an RDFLib graph or inline Turtle.
It returns `conforms`, `violations`, or `error`. The `*_shapes.ttl` files are
the shapes the code loads; the `*_shapes.rdf` files are RDF/XML copies. The
`validate_kg_input` tool registered in `kg_agent.py` calls the same function
with inline Turtle, a stage, an exact record IRI, and the applicable intake
profile for intake checks.

Run the civilian equipment-inspection acceptance tests from the repository
root after installing the knowledge-base requirements.

```shell
python -m unittest discover -s software/knowledge_base -p test_kg_validation.py -v
```

### Inspection mission planner (Scenario 1)

The planner finds the staging graph that contains the brief revision and reads it
with the schema graph, so load them first. It needs `unified-planning` and `up-aries`
from `requirements.txt`.

```sh
S1=https://example.org/is2/ugv-mission-planning/scenario-1
python load_kg.py
python inspection_planner.py generate "$S1#BriefA_R1" "$S1#Snapshot1030"
python kg_agent.py "Generate an inspection candidate for brief $S1#BriefA_R1 and snapshot $S1#Snapshot1030"
```

Inputs come from the graph:

- **Mission:** the one mission `ugv:documentedBy` the brief revision.
- **Areas to observe:** each mission objective's `ugv:objectiveArea`.
- **Tasks:** the mission's assigned tasks. The task that `ugv:supportsObjective`
  the objectives is the observation task. The other is the movement task.
- **Starting state:** each Boolean `ugv:StateCondition` the tasks need, through
  prerequisites or capability readiness, compared with the snapshot reading
  that has the same `ugv:subject` and `ugv:property`. The vehicle's platform must
  also support each required capability.
- **Start and finish:** `Staging`, the exercise assumption in Scenario 1.

Generation runs the intake check first. It checks the six brief categories
and requires a single active completion deadline, then appends that report to
the staging graph.
`BriefAB_R1` (missing terrain) and `BriefAB_R2` (conflicting deadlines) return
`blocked`. Other outcomes:

| Status | Meaning |
|---|---|
| `feasible` | Aries found a plan that validates. The response has the steps, evidence, and the draft and report IDs. |
| `blocked` | An intake finding, or a missing objective area or snapshot reading. |
| `infeasible` | A needed condition is false in the snapshot, or the platform lacks a capability. Aries does not run. |
| `unresolved` | The solver result was inconclusive. |

Each draft is saved with its candidate report in its own graph named by the
draft ID, and listed in the drafts index as `pending`. Steps are `ugv:PlannedMovement` and `ugv:PlannedObservation`
records linked by `ugv:dependsOn`. The draft also pins the mission, tasks,
conditions and snapshot it was planned from. Energy is not modeled. The
completion deadline is reported as `unresolved` because there are no duration
estimates.

To test a review edit, pass a returned draft ID and the edited steps. The
revision is checked against the input pinned with the earlier draft, even if
the staging graph has changed since. Skipping the observation makes the
candidate invalid:

```sh
python inspection_planner.py revise CANDIDATE_VERSION_IRI "move Staging Alpha" "move Alpha Staging"
```

A reviewer then approves or rejects a pending version:

```sh
python inspection_planner.py decide CANDIDATE_VERSION_IRI approved --by "Reviewer name"
python -m unittest test_inspection_planner -v
```

Every decision is recorded as a `ugv:ApprovalDecision` in the draft graph and the
index. Approval also copies into the active graph:

- the whole staging graph, and
- the draft's own records: COA, version, plan, steps, candidate report and decision.

The draft's pinned input is not copied, because the staging graph already holds
those facts. Approval is refused when the candidate report has a `violation` or
`error`, or when the staging graph no longer matches the pinned input. In that
case, generate a new draft.

The Scenario 1 staging graph holds both missions and the hand-written COAs, so
approving one Scenario 1 draft copies all of them into the active graph. A real
submission would hold one brief package.

The application can call `generate()`, `revise()` and `decide()` on
`InspectionPlanner` directly. The Qwen tool exposes generation only, so approval
stays a human step.

## Brief extraction (Scenario 1)

Local Qwen3.5-2B reads an uploaded mission brief and fills the six METT-TC brief
fields the intake check requires. Every extracted record is verified against the
parsed document before it becomes RDF. Results with the local model, the prompt
comparison and exported reports are in
[docs/testing/brief-extraction-results.md](../../docs/testing/brief-extraction-results.md).

| File | Role |
|---|---|
| `brief_documents.py` | Parse TXT, text PDF or DOCX once into passages with stable paragraph IDs, headings and original locators. Unreadable input raises `UnreadableBrief`. |
| `brief_fields.py` | The six fields (shared with the planner's `INTAKE_FIELDS`), the Pydantic response schemas, and the property coverage table for every ontology property. |
| `brief_extraction.py` | Prompts v1–v3, the Ollama call (structured output, thinking off, temperature 0, seed 42), evidence verification and deadline typing. |
| `brief_rdf.py` | Revision registration and the deterministic RDF adapter. |
| `brief_index.py` | One local RAG index per brief revision. |
| `brief_mission.py` | Mission records derived from verified assertions and the local inputs in `scenario1_inputs/`. |
| `brief_reports.py` | `intake-report.md`, `coa.md` and `candidate-report.md`, rendered from stored graphs. |
| `brief_pipeline.py` | LangGraph orchestration from upload to export. |
| `brief_eval.py` | Evaluation against the Scenario 1 individuals and hand-checked keys. |
| `briefs/` | Test briefs and `cases.json` (upload metadata and answer keys). |

### What Qwen produces, and what it does not

Qwen chooses which sentence belongs to which field, the paragraph it came from and,
for the deadline, the copied date and time. Everything else has another producer:
the brief ID, revision and mission come from upload metadata; field-to-class and
field-to-factor mapping, datatypes, source locations, status and IRIs come from the
adapter; areas, tasks, vehicle and snapshot come from local inputs. `python
brief_eval.py coverage` prints the table for every ontology property, and a test
checks that it covers the ontology exactly.

Verification rejects any record whose evidence is not one or more whole sentences
of the paragraph it cites (dropped words, a heading, the wrong paragraph), or whose
value is not copied from that evidence. The stored evidence and string values are
the source text, not the model's copy. A deadline becomes `xsd:dateTime` only with
an explicit date, time and UTC zone. Otherwise it is stored as a string with status
`needsClarification`, so intake reports the deadline as missing.

### Prompts

| Version | Shape | Notes |
|---|---|---|
| v1 | Six-field JSON | The handoff prompt, verbatim. Baseline. |
| v2 | Six-field JSON | Field definitions with inclusion and exclusion cues, numbered rules, one worked example on an unrelated brief. |
| v3 | Sentence-first | The brief as `## Paragraph n: Heading` headers with one sentence per line. The model returns every sentence in order with the fields it fits (a constrained enum) and the copied deadline words; `regroup()` turns that into the six fields. |
| v4 (default) | Sentence-first | v3 plus the optional `missionStartTime` field and copied `start` words, so start and departure times are not read as deadlines. |

The prompt, worked example and schema are fixed for every revision and are hashed
into each extraction record. The worked examples describe an unrelated harbour
inspection, so no Scenario 1 content is in the prompt.

### Start times

From v4, start and departure times are extracted as `missionStartTime`: a
`ugv:TimeAndDeadlinesAssertion` with an `xsd:dateTime` value, like the deadline. It is
optional: intake does not require it, and as a different field it cannot conflict with
the completion deadline. The planner does not use it yet (no durations are modeled).
v1–v3 are kept unchanged, and a test pins their fingerprints to the recorded results.

### Revisions and graphs

Each uploaded revision is registered in its own staging graph,
`urn:is2:graph:staging:<namespace>:<briefId>:r<revision>`, with its document hash,
passages, extraction run, assertions and, after staging, the local inputs and
derived mission records. Uploading the same revision again with the same file is a
retry and writes nothing. The same revision with a changed file raises
`RevisionConflict`: give it a new revision number. The new revision records which
earlier revisions it supersedes, and those stay unchanged and inspectable.

### Evaluate extraction (Milestone 1)

```sh
python brief_eval.py run                  # all cases, fresh graphs, prompt v3, Fuseki
python brief_eval.py run BriefA_R1 --prompt v1
python brief_eval.py run --store memory   # no Fuseki
python brief_eval.py isolation            # edited revision, retrieval scope, retry, conflict
python -m unittest test_brief_extraction test_brief_pipeline -v
```

Each case starts with an empty mission data graph (checked). Only the ontology is
loaded into the schema graph; the Scenario 1 individuals are read only when the
results are compared. Runs append to `logs/brief_eval.jsonl`.

### Run the pipeline (Milestone 2)

```sh
python brief_pipeline.py briefs/BriefA_R1.txt --brief-id BRIEF-Alpha --revision 1 \
    --mission-id MissionAlpha --label BriefA_R1
```

The planner's `generate()` runs intake once. Blocked intake exports
`intake-report.md` and ends. A draft also exports `coa.md` and
`candidate-report.md` (sequence validation, candidate SHACL result and unresolved
findings from one version-specific report). Reports go to `exports/<run>/`.
Approval and promotion stay separate: `inspection_planner.py decide`.

Run the same command again with the same `--thread` to resume an interrupted run
from its last checkpoint (`logs/pipeline_checkpoints.sqlite`). Re-running a
completed revision reuses its records instead of writing new ones. `--sequential`
runs the same nodes without LangGraph.
