# Scenario 1 brief extraction: results

Results for [SCENARIO_1_EXTRACTION_SPEC.md](../SCENARIO_1_EXTRACTION_SPEC.md): local Qwen3.5-2B
reconstructs the brief-supplied assertions of `docs/knowledge/UGV_Scenario_1_Individuals.rdf`
from uploaded briefs (Milestone 1), and verified intake drives the existing draft and
reporting workflow (Milestone 2). Code and usage are in
[software/knowledge_base/README.md](../../software/knowledge_base/README.md#brief-extraction-scenario-1).

**Date:** 2026-12-05/06
**Machine:** development laptop (i7-1355U, 32 GB, CPU only), not the target board
**Model:** `qwen3.5:2b-q4_K_M` (Ollama 0.40.3, digest `1e2d21a4f03a…`, the same file as the Rock 5T runs)
**Backend and decoding:** Ollama `/api/chat`, Pydantic JSON schema as `format`, thinking off, temperature 0, seed 42, `num_ctx` 4096, `num_predict` 1024
**Prompt:** v4, fingerprint `24788e24ff20` (instruction, worked example, rendering and schema hashed together). Earlier versions are kept for comparison; a test pins their fingerprints.
**Store:** Jena Fuseki (Docker), one fresh staging graph per case; only the ontology in the schema graph

## Summary

- **Labeled briefs: perfect with every prompt.** All five labeled briefs (30 assertions) came back with correct fields, values, datatypes and source paragraphs, and no extras.
- **Unlabeled prose decides the prompt.** The handoff prompt (v1) got 7 of 19 prose assertions; a field-first prompt with definitions and an example (v2) got 11 of 19. The sentence-first prompt (v3) got **19 of 19**, including 7 of 7 on a held-out brief written before v3 was frozen.
- **v3 had one reproducible error:** it reported a start time ("The run starts at 10:30 UTC…") as a completion deadline. Intake caught it as a deadline conflict.
- **v4 fixes it with a schema change.** v4 adds an optional `missionStartTime` field (a `TimeAndDeadlinesAssertion` with an `xsd:dateTime` value). In two full runs over all nine briefs v4 got **58 of 58** assertions with **no extras**, including all three start times and **7 of 7** on a second held-out brief written before v4 was run. Both runs gave identical output.
- **All acceptance checks in the handoff table pass** with the local model.
- **Milestone 2 runs end to end with the local model:** a feasible draft with its three reports, a blocked intake, a conflicting-value case, a resume after an injected failure, and re-runs that write no duplicate records.

## How the prompt was chosen

The handoff prompt is illustrative, so it was the baseline, not the design. Tuning used
the seven briefs other than the held-out one; each change was tried with the local model.

| Trial | Change | Labeled | Prose | Outcome |
|---|---|---|---|---|
| v1 | Handoff prompt | Perfect | Poor | Copies whole paragraphs as evidence, shortens values ("no enemy activity"), files most prose sentences under `objectives` or `support`. |
| v2 | Field definitions from the ontology and use case, numbered rules, one worked example | Perfect | Better | Copies cleanly, but puts terrain and civil sentences under `support` and the start time under `objectives`. |
| — | One sentence per line, sentence-by-sentence instruction | Worse | Mixed | Copies the heading line "Objective" as evidence. |
| — | One request per field | Worse | Worse | 60–100 s per brief; misses civil and the second deadline; empty values. |
| — | Sentence-first: the model returns every sentence with a constrained list of fields | Broken | **Correct** | Prose classified correctly; labeled briefs fail because the heading line is glued to the sentence and paragraph numbers drift. |
| — | Paragraph ID on every line, heading as `(heading: …)` | Mixed | Correct | Headings returned as entries; the deadline sentence dropped. |
| v3 | Headings as `## Paragraph n: Heading`, one sentence per line; deadline defined with "by", "no later than", "must be complete"; `[]` reserved for sentences that fit no field, such as a start time; example includes a dated departure | **Perfect** | **Correct** | Frozen. One start time still read as a deadline. |
| v4 | v3 plus a `missionStartTime` field with its own copied `start` words; "A start time is never a deadline"; the example's departure labeled as a start time | **Perfect** | **Correct** | Shipped. Start times extracted, none read as deadlines. |

What helped the 2B model, in order of effect:

1. **Decide per sentence, not per field.** A six-field object makes the model scan the brief six times. It drifted to the first plausible field and dropped sentences from multi-sentence paragraphs. Returning each sentence in order, followed by its fields, keeps every decision next to the text it is about. `regroup()` turns the result into the same six fields.
2. **A constrained enum for field names.** The schema allows only the six names, so labels cannot be misspelled or invented.
3. **Markdown headers for structure.** `## Paragraph 3: Terrain` keeps the heading's meaning available while the model does not copy it into evidence.
4. **Definitions from the ontology and use case.** Explicit absence counts ("none are modeled"); a sentence can fit two fields; a start or departure time is not a completion deadline (use case CQ1.4); terrain includes weather (METT-TC (I), LAI-172).
5. **A worked example on an unrelated brief.** It shows the format and one sentence that fits no field. The example contains no Scenario 1 names or sentences (a test checks this).

6. **Give a confusable statement its own field (v4).** Telling the model what a start time is *not* was not enough; giving it a label to use instead was.

v4 sends about 1,080 prompt tokens (v3: 980, v1: 330) and generates about 390 (v3: 330,
v1: 440). On this laptop that is 61–68 s per brief (v3: 47 s, v1: 54 s); the second v4
run had less background load.

## Milestone 1: per-case extraction comparison (local model, v4)

Command: `python brief_eval.py run --prompt v4` (Fuseki, namespace `eval-20261206T174838Z`),
repeated with `--store memory`. Assertions are compared by revision, subject, field,
factor, typed value, status and source; RDF identifiers are ignored. Reference cases are
scored against the Scenario 1 individuals; the others against hand-checked keys in
[data/briefs/cases.json](../../software/knowledge_base/data/briefs/cases.json).

| Case | Key | Correct | Missing | Extra | Misclassified | Wrong source | Rejected | Intake | Seconds (run 1 / 2) |
|---|---|---|---|---|---|---|---|---|---|
| BriefA_R1 (labeled baseline) | Individuals | 6/6 | 0 | 0 | 0 | 0 | 0 | conforms | 96.9 / 51.7 |
| BriefAB_R1 (no terrain) | Individuals | 5/5 | 0 | 0 | 0 | 0 | 0 | violations: missing terrain | 58.2 / 41.7 |
| BriefAB_R2 (two deadlines) | Individuals | 7/7 | 0 | 0 | 0 | 0 | 0 | violations: deadline conflict | 87.8 / 61.4 |
| BriefAB_R3 | Individuals | 6/6 | 0 | 0 | 0 | 0 | 0 | conforms | 60.3 / 59.6 |
| BriefA_R2 (edited deadline) | Hand key | 6/6 | 0 | 0 | 0 | 0 | 0 | conforms | 51.7 / 59.6 |
| BriefAProse_R1 (paraphrased, reordered) | Hand key | 6/6 | 0 | 0 | 0 | 0 | 0 | conforms | 53.9 / 63.5 |
| BriefABProse_R1 (start-time distractor) | Hand key | 7/7 | 0 | 0 | 0 | 0 | 0 | conforms | 55.7 / 72.1 |
| BriefAProse_R2 (held out for v3) | Hand key | 8/8 | 0 | 0 | 0 | 0 | 0 | conforms | 67.8 / 70.5 |
| BriefABProse_R2 (held out for v4) | Hand key | 7/7 | 0 | 0 | 0 | 0 | 0 | conforms | 76.5 / 68.1 |

The three start times were extracted as `missionStartTime` with their own paragraphs:
10:30 (BriefABProse_R1, paragraph 1), 10:15 (BriefAProse_R2, paragraph 4) and 10:45
(BriefABProse_R2, paragraph 1, a sentence that is also the support statement). No start
time became a deadline. On the new held-out brief, v3 also got its six fields right with no
extra (v3 is not scored on start times).

The v3 results that led to v4 (namespace `eval-20261206T010627Z`): all labeled cases
perfect; prose 19/19 with one extra, the 10:30 start time read as a deadline in
BriefABProse_R1 in both full runs, which made intake report a conflict.

### Handoff acceptance criteria

| Case | Criterion | Result |
|---|---|---|
| BriefA_R1 labeled | Six correct assertions, six correct paragraphs, zero extras; "is modeled" and the UTC timestamp kept | **Pass.** `"No enemy activity is modeled."`; deadline `2026-11-26T12:00:00+00:00`^^`xsd:dateTime` |
| BriefAB_R1 | Terrain list empty; zero terrain assertions; intake identifies the omission | **Pass.** Model output `"terrain": []`; 0 `TerrainAssertion`; intake `missing_field` terrain |
| BriefAB_R2 | Noon and 12:30 deadlines kept with evidence from paragraphs 5 and 7; intake identifies the conflict | **Pass.** Both active, each with its own source; intake `assertion_conflict` |
| Unlabeled prose | Frozen prompt; paraphrased and reordered facts; paragraph IDs from the parser | **28/28 correct, 0 extras** with v4 over four prose briefs, two of them held out. Natural-language times ("12:00 UTC on 26 November 2026") typed as `xsd:dateTime`. |
| Revision isolation | Edited deadline is a distinct revision; retrieval and extraction use its passages; earlier evidence inspectable | **Pass, 12 of 12 checks** (`python brief_eval.py isolation`, below) |
| Empty start | Each evaluation starts with zero brief assertions | **Pass** for every case |

### Prompt comparison (local model, same cases)

Over the first eight briefs, scoring only the six intake fields:

| Prompt | Labeled (30) | Prose (19) | Extras | Rejected records | Mean s |
|---|---|---|---|---|---|
| v1 handoff | 30 | 7 | 3 | 7 | 54.2 |
| v2 field-first | 30 | 11 | 5 | 2 | 51.4 |
| v3 sentence-first | 30 | 19 | 1 | 0 | 47.3 |
| **v4 sentence-first + start time** | **30** | **19** | **0** | **0** | 61–68 |

v1 errors: in BriefABProse_R1 the model shortened every value, so verification rejected 7
records and only 1 of 6 survived. In both other prose briefs it filed the civil and support
sentences under objectives, and in the held-out brief it counted the switch-on time as an
objective. v2 errors: terrain and civil missed in BriefABProse_R1; the held-out brief's
objective sentences missed and the civil sentence filed under `enemyActivity`. Full
records: `eval-v1-a.json`, `eval-v2-a.json`.

### Revision isolation, retry and conflict (local model and real embeddings)

`python brief_eval.py isolation` ([isolation-v3.json](brief-extraction/isolation-v3.json)):

- An identical re-upload of BriefA_R1 is recognized, commits nothing and adds no triples.
- The same revision with different bytes is refused: "BriefA_R1 is already registered with document acdd664b2ef7; this upload is 000000000000. Upload a changed document as a new revision."
- BriefA_R2 (deadline edited to 11:30) gets its own brief IRI and staging graph, records that it supersedes BriefA_R1, and its extraction input contains only its own text.
- BriefA_R2 holds 11:30 UTC; BriefA_R1 still holds 12:00 UTC and its passage text.
- Retrieval scoped to BriefA_R2 returns only BriefA_R2 passages, with the edited deadline first (score 0.86).

## Milestone 2: pipeline demonstrations (local model, LangGraph, Fuseki)

Commands are in [pipeline/demo.sh](brief-extraction/pipeline/demo.sh); output is in
[pipeline/demo-log.txt](brief-extraction/pipeline/demo-log.txt). LangGraph 1.2.22 with a
SQLite checkpointer; namespace `demo3`; prompt v4.

| Run | Outcome | Exports |
|---|---|---|
| BriefA_R1 | `feasible`: move Staging→Alpha, observe Alpha, move Alpha→Staging | [intake-report](brief-extraction/pipeline/BriefA_R1/intake-report.md), [coa](brief-extraction/pipeline/BriefA_R1/coa.md), [candidate-report](brief-extraction/pipeline/BriefA_R1/candidate-report.md) |
| BriefAB_R1 | `blocked` at intake: missing terrain. Run ends after export. | [intake-report](brief-extraction/pipeline/BriefAB_R1/intake-report.md) |
| BriefAB_R2 | `blocked` at intake: conflicting deadlines, both shown with paragraph and evidence | [intake-report](brief-extraction/pipeline/BriefAB_R2/intake-report.md) |
| BriefAB_R3, failure injected in `generate` | First run stops after `stage`; the same thread resumes at `generate` and finishes `feasible` (5 steps, Alpha and Bravo) | [intake-report](brief-extraction/pipeline/BriefAB_R3/intake-report.md), [coa](brief-extraction/pipeline/BriefAB_R3/coa.md), [candidate-report](brief-extraction/pipeline/BriefAB_R3/candidate-report.md) |
| BriefA_R1 again, same thread | Returns the completed state | — |
| BriefA_R1 again, new thread | Reuses the same intake report and draft IDs; no graph changes size (staging 228 triples, drafts index 20, before and after) | — |

The candidate report keeps the sequence-validation result, the candidate SHACL result,
readiness and the unresolved deadline in one version-specific report, with the coverage
limits: deadline presence is checked at intake, deadline feasibility is unresolved
without durations, and energy is outside the model. Drafts stay `pending`; nothing is
written to the active graph.

### Where the non-brief records come from

The planner needs more than six assertions. These come from separately identified local
inputs, recorded by SHA-256 in each staging graph. The Scenario 1 individuals file is never
loaded:

| Record | Source |
|---|---|
| Mission, brief revision, `documentedBy` | Upload metadata |
| Objectives and `objectiveArea` | Mission builder: area IDs named in the active objectives assertion, linked to `scenario1_inputs/site.ttl` |
| `assignsVehicle` | Mission builder: the one profile vehicle ID named in the active support assertion |
| Tasks, requirements, conditions, capability | `scenario1_inputs/task_catalog.ttl` |
| Vehicle and platform | `scenario1_inputs/vehicle_profile_rover01.ttl` |
| Snapshot and readings | `scenario1_inputs/snapshot_1030.ttl` |
| Deadline `PlanningConstraint` | Mission builder: the single active deadline assertion |

A link that resolves to no record or several (for example "Observe Charlie") is a
blocking finding, exported before generation (tested).

## Verified locally versus mocked

| Evidence | Model |
|---|---|
| Per-case comparison, prompt comparison, repeat run, isolation, pipeline demonstrations | **Local Qwen3.5-2B** |
| `test_brief_extraction.py` (28 tests): parsing TXT, PDF and DOCX, unreadable input, verification rejections, deadline typing, adapter versus individuals, omission, conflict, retry, conflict on changed bytes, isolation, coverage table | Mocked model (tests the adapter only) |
| `test_brief_pipeline.py` (9 tests): pipeline with the real Aries planner and reports, blocked runs, re-run, resume, LangGraph checkpoint | Mocked model |
| PDF and DOCX extraction with the local model | **Not run.** Parsing is tested; only TXT briefs were sent to the model. |
| Start-time typing, regrouping and intake independence; v1–v3 fingerprints | Mocked model (`StartTimeTests`) |

## Limits and open points

- **Start times are recorded but not used.** The planner has no durations, so `missionStartTime` does not yet feed a feasibility check. It is what a deadline check would start from.
- **Run-to-run variation.** Under v3, identical requests at temperature 0 gave a different label for one sentence in one tuning run. The two v4 runs were identical, but score prompts over repeated runs, not single runs.
- **Small test set.** Eight briefs, three of them prose and one held out. Before relying on prose extraction, add more held-out prose briefs, especially with sentences that fit two fields.
- **Timing is laptop CPU only.** Measure on the Rock 5T before setting latency targets.
- **Provenance terms** (`urn:is2:brief-intake:`) are not ontology terms, like the planner's `p:` terms.
