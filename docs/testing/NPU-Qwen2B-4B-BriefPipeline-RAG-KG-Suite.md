# Rock 5T NPU Results: Brief Pipeline, RAG and KG Suite (Qwen3.5 2B and 4B)

First run of the Scenario 1 brief pipeline on the Rock 5T's NPU, together with a repeat of the team's LLM, RAG and KG matched-pair benchmark ([llm-rag-kg-benchmark.md](llm-rag-kg-benchmark.md)). Both NPU models were tested, Qwen3.5-2B and Qwen3.5-4B, with the board's power-related readings and temperatures logged every second throughout.

The brief tests follow [brief-extraction-results.md](brief-extraction-results.md), which ran on the development laptop's CPU, and its pipeline script `docs/testing/brief-extraction/pipeline/demo.sh`. The RAG/KG part repeats the 2026-12-01 runs ([NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md), [NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md)) with the same settings.

**Date:** 2026-12-08 (03:00–04:25 UTC)
**Repository:** `main` at `d3066ac` (includes PR #32, brief extraction on the RKLLM server)
**Board:** Radxa ROCK 5T (RK3588, 3-core 6 TOPS NPU at 1.0 GHz, 12 GB RAM), heatsink with PWM fan
**Clocks:** locked at maximum by the `rock5t-max-clocks` boot service (CPU 1.8 / 2.3 GHz, NPU 1.0 GHz, GPU 1.0 GHz, memory 2.4 GHz); no clock changed in any sample
**Models:** `qwen3.5-2b_w8a8_rk3588.rkllm` (SHA-256 `3185384c…`) and `qwen3.5-4b_w8a8_rk3588.rkllm` (SHA-256 `31ebf6a0…`), the same files as on 12-01
**LLM server:** RKLLM runtime 1.3.1 (rknpu driver 0.9.8) through `models/rkllm_server.py` on `127.0.0.1:11436`; greedy, seed 42, thinking off, presence penalty 0. Context 4,096 tokens for the brief tests (it must match the extractor's `num_ctx`) and 8,192 for RAG/KG, so the server was restarted between the two.
**Brief extraction:** prompt v4 (fingerprint `24788e24ff20`), `num_predict` 1,024. RKLLM cannot apply the JSON schema, so the output is unconstrained and the extractor recovers the JSON itself (`format_enforced: false`).
**Planner:** Aries 0.5.0, cross-compiled for linux/arm64 (see [Setup notes](#setup-notes))
**Knowledge graph:** Fuseki 6.2.0 (image `78c310c6…`), reloaded on 2026-12-07 from `main` into named graphs (schema 588 triples, Scenario 1 750 triples; default graph empty)
**Python environment:** app image built from the current `Dockerfile` plus the arm64 Aries wheel (`is2-local-ai-app:validate-aries`, ID `d2009eb9…`), run with `docker run --network host`

**Tests, per model:**

| Phase | Test | What it measures |
|---|---|---|
| A (context 4,096) | Brief extraction: `briefs.evaluate run --prompt v4`, all 9 briefs | Accuracy against the Scenario 1 individuals and hand-checked keys |
| A | Revision isolation: `briefs.evaluate isolation` | 12 acceptance checks: retry, conflict, supersession, retrieval scope |
| A | Pipeline cases (`demo.sh`): feasible, missing field, conflicting deadline, injected failure and resume, two re-runs | End to end from upload to exported reports, resume and no duplicate records |
| B (context 8,192) | RAG/KG matched pair: cold (all 8 answers), warm per arm, pinned diagnostic | Answer quality with no evidence, documents, graph rows and both |

Not run here: the IFEval instruction-following check.

## Summary

- **The brief pipeline runs end to end on the NPU with both models.** Every pipeline case gave its expected outcome: `BriefA_R1` and `BriefAB_R3` produce feasible plans with all three reports, `BriefAB_R1` is blocked for the missing terrain field and `BriefAB_R2` for its two conflicting deadlines. A run killed at the planning step resumed from its checkpoint, and re-runs wrote no new records.
- **Brief extraction: 4B 58 of 58, 2B 57 of 58.** Both models were perfect on the eight development briefs. On the held-out prose brief the 2B model labelled "Rover01 departs from staging at 10:45 UTC…, carrying its inspection camera" only as the start time, so `support` was missing and intake blocked the brief. The 4B model got it, as did the 2B q4 model on the laptop CPU (58 of 58). No extracted record was rejected by verification for either model.
- **Revision isolation: 12 of 12 checks pass** for both models.
- **Brief speed:** 2B 37–56 s per brief (mean 44 s), 4B 66–100 s (mean 83 s), after a cold first brief of 77 s and 125 s. The laptop CPU took 61–68 s with the 2B model. A full pipeline case (upload to exported reports) took about 1 minute on 2B and 1.5–2 minutes on 4B.
- **RAG/KG: all 48 answers are identical, word for word, to the 12-01 runs** (cold, warm and pinned, both models). The scores therefore stand as reported then, now confirmed as reproducible: **2B 5 of 24 correctness, 2 of 16 evidence, abstention 3 of 8; 4B 10 of 24, 2 of 16, 7 of 8.** Reloading the graph into named graphs did not change any graph row the benchmark uses.
- **Generation speed:** 2B about 12 tokens/s, 4B about 5–6 tokens/s; prompt reading about 145 and 55 tokens/s. The whole 2B cold RAG/KG run took 2 min 52 s (12-01: 3 min 17 s), the 4B run 7 min 25 s (7 min 47 s).
- **Temperature: SoC peak 61.9 °C (2B) and 62.8 °C (4B),** NPU 59.2 / 61.0 °C, hottest CPU core 64.7 / 65.6 °C. Far from throttling (85 °C); no clock drops.
- **Memory:** model server 2.41–2.46 GB (2B) and 5.15–5.27 GB (4B); board peak 6.29 GB and 8.54 GB of 12 GB.
- **Power:** the board still cannot measure its own power and the PMS board is not connected (nothing at `0x6C`/`0x6F` on I2C bus 3), so this run logs the activity that sets power draw, as on 12-01. Brief extraction keeps the NPU busier and the memory controller about half busy (about 50% on average), more than RAG/KG answering (about 30–40%). See [Power and activity](#power-and-activity).

## Brief extraction accuracy

Scored against the Scenario 1 individuals (`docs/knowledge/UGV_Scenario_1_Individuals.rdf`) and the hand-checked keys in `software/knowledge_base/data/briefs/cases.json`, as in [brief-extraction-results.md](brief-extraction-results.md). Each case starts with an empty staging graph (checked). Assertions are compared by revision, subject, field, factor, typed value, status and source.

| Case | Expected | 2B correct | 4B correct | Intake (2B / 4B) | Expected intake | 2B s | 4B s |
|---|---:|---:|---:|---|---|---:|---:|
| BriefA_R1 | 6 | 6 | 6 | conforms / conforms | conforms | 77.0 (cold) | 124.5 (cold) |
| BriefAB_R1 | 5 | 5 | 5 | violations / violations | violations (terrain missing) | 40.5 | 65.5 |
| BriefAB_R2 | 7 | 7 | 7 | violations / violations | violations (1 conflict) | 49.4 | 88.9 |
| BriefAB_R3 | 6 | 6 | 6 | conforms / conforms | conforms | 41.0 | 73.9 |
| BriefA_R2 | 6 | 6 | 6 | conforms / conforms | conforms | 41.1 | 72.1 |
| BriefAProse_R1 | 6 | 6 | 6 | conforms / conforms | conforms | 43.3 | 77.8 |
| BriefABProse_R1 | 7 | 7 | 7 | conforms / conforms | conforms | 37.0 | 97.5 |
| BriefAProse_R2 | 8 | 8 | 8 | conforms / conforms | conforms | 56.0 | 99.5 |
| BriefABProse_R2 (held out) | 7 | **6** | 7 | **violations** / conforms | conforms | 46.7 | 88.0 |
| **Total** | **58** | **57** | **58** | 2B 8 of 9, 4B 9 of 9 as expected | | 432 | 788 |

- **No extras, misclassifications, wrong sources, wrong values or rejected records** for either model. Every answer stopped on its own (no truncation).
- **The 2B miss:** in `BriefABProse_R2`, paragraph 1 has one sentence that fits two fields, the start time and the vehicle supporting the mission. The 2B NPU model gave it only `missionStartTime`. With no `support` assertion, intake reported the field missing. This is the held-out brief written to test v4, so it is the case most likely to show a weaker model's limits.
- **The 4B model added one allowed extra** on the same brief (the return-deadline sentence also filed under `objectives`); the key lists it as acceptable, so it is not an error.
- **Laptop CPU for comparison** (2B q4_K_M on Ollama, 2026-12-06): 58 of 58 in two runs. The 2B NPU model is an 8-bit (w8a8) conversion of the same model, and RKLLM cannot constrain the output to the JSON schema, so the two are not identical setups.

**Speed per brief:**

| | 2B NPU | 4B NPU | 2B laptop CPU (12-06) |
|---|---:|---:|---:|
| Seconds per brief (after the first) | 37–56, mean 44 | 66–100, mean 83 | 61–68 |
| First brief (includes model load) | 77 (8.3 s load) | 125 (52.7 s load) | — |
| Prompt tokens | 1,140–1,192 | 1,140–1,192 | about 1,080 |
| Output tokens | 337–562 | 225–380 | about 390 |
| Generation (tokens/s) | 11.5–12.2 | 4.6–5.1 | — |
| Prompt reading (tokens/s) | 139–147 | 49–55 | — |

The 4B model writes shorter outputs (fewer sentence entries with fields left empty), which partly offsets its slower generation.

### Revision isolation (acceptance checks)

All 12 checks pass for both models: a retry is recognized and commits nothing; a changed document under the same revision is refused; an edited brief becomes a new revision and graph that records what it supersedes; extraction sees only the new revision's text; the new deadline is 11:30 UTC while the earlier revision keeps 12:00; and retrieval for the new revision returns only its own passages, with the edited deadline as the top hit.

## Pipeline cases (Milestone 2)

The cases of `demo.sh`, run with `python -m briefs.pipeline` (LangGraph with the SQLite checkpointer) in a fresh namespace per model.

| Case | Expected | 2B result | 4B result | 2B s | 4B s |
|---|---|---|---|---:|---:|
| `BriefA_R1` | Feasible plan, 3 reports | **feasible**: move Staging→Alpha, observe Alpha, move Alpha→Staging | **feasible**, same plan | 59 | 101 |
| `BriefAB_R1` | Blocked: terrain missing | **blocked**, "Missing required field terrain" | **blocked**, same | 54 | 87 |
| `BriefAB_R2` | Blocked: two deadlines | **blocked**, conflicting 12:00 and 12:30 UTC deadlines, each traced to its paragraph | **blocked**, same | 65 | 111 |
| `BriefAB_R3` with a failure injected at `generate` | Run stops at `generate` | stopped with `Injected failure in generate` | same | 54 | 93 |
| `BriefAB_R3` again, same thread | Resumes at `generate`, feasible | "Resuming thread … at ['generate']", **feasible**: 5 steps through Alpha and Bravo | same | 9 | 8 |
| `BriefA_R1` again, same thread | Returns the completed state | "Thread … already completed" | same | 4 | 5 |
| `BriefA_R1` again, new thread | Reuses every record | reused upload, index, extract, derivation, generate | same | 5 | 4 |

**Candidate reports** for the feasible plans: candidate structure **pass**, readiness **pass** (camera available at the observation), sequential plan validation **VALID**, completion deadline **unresolved** (no duration estimates are modelled, as documented).

**No duplicate records** (triples per staging graph, same for both models):

| After | BriefA r1 | BriefAB r1 | BriefAB r2 | BriefAB r3 |
|---|---:|---:|---:|---:|
| Injected failure in `AB_R3` | 228 | 226 | 255 | 226 |
| Resume of `AB_R3` | 228 | 226 | 255 | **237** (intake report added) |
| Both `A_R1` re-runs | 228 | 226 | 255 | 237 |

The drafts index grew by exactly one draft for the resume (5 triples) and not at all for the re-runs.

## RAG/KG matched pair

Run exactly as on 12-01: the team's runner `models/evaluate_rag_kg.py` unmodified, prompt version 2, k = 5, context 8,192, 512-token answers, live retrieval for the scored cold run, then each arm warm in its own process, then the pinned diagnostic (verified FM 5-0 passage and expected graph rows).

**Every answer matched the 12-01 run word for word:**

| Run | 2B identical to 12-01 | 4B identical to 12-01 | Prompts identical |
|---|:---:|:---:|:---:|
| Cold (scored) | 8 of 8 | 8 of 8 | Yes |
| Warm, per arm | 8 of 8 (and identical to cold) | 8 of 8 (and identical to cold) | Yes |
| Pinned | 8 of 8 | 8 of 8 | Yes |

So the scoring in the 12-01 reports applies unchanged:

| Model | Correctness | Evidence | Abstention | Pinned correctness | KG retrieval | RAG retrieval of the rule |
|---|---:|---:|---:|---:|---:|---:|
| 2B | 5 of 24 | 2 of 16 | 3 of 8 | 8 of 24 | 4 of 4 | 1 of 2 |
| 4B | 10 of 24 | 2 of 16 | 7 of 8 | 11 of 24 | 4 of 4 | 1 of 2 |

The findings stand: the 4B model abstains far better when it has no graph rows, both models declare `Alpha_V1` overall valid from the graph rows alone, neither names feasibility as the criterion the assessment decides, and retrieval still misses the FM 5-0 rule for `Alpha_V1`. The 4B model again cited `[G1]` when no graph rows were supplied (3 of 8 cold answers). Per-answer notes are in the 12-01 reports.

The identical answers also show that the graph reload into named graphs (2026-12-07) returned the same rows as the old default-graph layout: `deadline_row_matches` and `all_rows_match` were true in every live KG answer.

### Speed (cold, scored run)

| Candidate | Arm | Prompt tokens (runner / NPU) | 2B output | 2B end to end (s) | 4B output | 4B end to end (s) |
|---|---|---:|---:|---:|---:|---:|
| AlphaBravo_V2 | llm | 399 / 409 | 94 | 14.6 (4.6 load) | 97 | 76.6 (52.8 load) |
| AlphaBravo_V2 | rag | 1,888 / 1,983 | 99 | 21.4 | 116 | 57.7 |
| AlphaBravo_V2 | kg | 898 / 1,023 | 95 | 14.2 | 107 | 37.7 |
| AlphaBravo_V2 | both | 2,388 / 2,598 | 99 | 26.5 | 105 | 67.3 |
| Alpha_V1 | llm | 397 / 407 | 69 | 8.0 | 98 | 23.7 |
| Alpha_V1 | rag | 1,923 / 2,008 | 204 | 31.1 | 118 | 57.6 |
| Alpha_V1 | kg | 909 / 1,036 | 88 | 13.8 | 103 | 36.6 |
| Alpha_V1 | both | 2,436 / 2,638 | 123 | 28.2 | 132 | 73.4 |
| **Whole run** | | | | **2 min 52 s** | | **7 min 25 s** |

- **2B:** generation 11.8–13.4 tokens/s, prompt reading 143–152 tokens/s. 12-01: 12.1–13.0 and about 150.
- **4B:** generation 5.2–6.0 tokens/s, prompt reading 55–56 tokens/s. 12-01: 4.6–5.3 and 52–55.
- **Graph lookup** took 0.02–0.40 s and document retrieval 0.17–1.14 s (the first retrieval loads the embedding model). Nearly all of each answer is NPU time.
- **Warm answers** took 8.0–30.0 s (2B) and 23.7–77.3 s (4B), within a second of the cold times apart from the model load.

## Power and activity

**The board cannot measure its own power.** Its only current sensor is on the USB-C power-delivery controller, which reads offline when the board runs from the DC input, and the PMS board's LTC2945 monitors are still not on I2C bus 3. As on 12-01, `power_log.py` recorded every second the readings that set the board's power draw: PMIC rail voltages, clocks, CPU, NPU and memory activity, temperatures, fan and RAM. The CSV has empty `pms_bus_v`, `pms_current_a` and `pms_power_w` columns, so a run with the PMS board can be compared stage by stage. A markers file records when each stage started.

**Rail voltages and clocks were fixed for the whole session** (identical to 12-01): NPU 0.8125 V at 1.0 GHz, big CPU cores 1.000 V at 2.3 GHz, little cores 0.9125 V at 1.8 GHz, GPU 0.800 V, logic 0.750 V, memory 0.875 V at 2.4 GHz. These are PMIC set points, not measurements. With voltages and clocks fixed, power changes with activity and the fan.

### Qwen3.5-2B, per stage (1 s samples)

| Stage | Length (s) | CPU avg / peak | Big cores avg | NPU interrupts/s avg | Memory controller busy avg / peak | SoC temp avg / peak (°C) | Fan peak (0–255) | Fan at full | RAM peak (GB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Idle, model not loaded | 60 | 4.8% / 28% | 6% | 0 | 1.4% / 10% | 44.1 / 45.3 | 0 | 0% | 3.33 |
| Idle, server up | 60 | 3.5% / 17% | 5% | 0 | 1.6% / 7% | 43.8 / 45.3 | 0 | 0% | 3.33 |
| Brief extraction (9 briefs) | 450 | 26.4% / 59% | 39% | 3,991 | 50.4% / 72% | 55.3 / 61.9 | 255 | 3% | 5.55 |
| Revision isolation | 143 | 23.5% / 47% | 38% | 4,001 | 49.2% / 71% | 58.6 / 61.9 | 255 | 14% | 5.84 |
| Pipeline `A_R1` | 59 | 21.7% / 45% | 36% | 3,238 | 40.7% / 70% | 58.0 / 61.0 | 255 | 7% | 5.87 |
| Pipeline `AB_R1` | 54 | 21.7% / 42% | 36% | 3,018 | 37.7% / 70% | 57.9 / 60.1 | 255 | 9% | 5.86 |
| Pipeline `AB_R2` | 65 | 21.6% / 40% | 36% | 3,602 | 44.3% / 71% | 58.2 / 61.9 | 255 | 6% | 6.08 |
| Pipeline `AB_R3` (failure injected) | 54 | 20.6% / 40% | 36% | 3,457 | 43.0% / 70% | 58.2 / 61.9 | 255 | 9% | 6.08 |
| Resume and re-runs (no model call) | 18 | 13.8–19.2% | 21–30% | 0 | 1.5–4.4% | 55.6–56.7 / 57.3 | 0 | 0% | 5.90 |
| Idle, RAG/KG server up | 120 | 1.7% / 19% | 1% | 0 | 0.6% / 14% | 47.4 / 50.8 | 0 | 0% | 3.21 |
| RAG/KG cold (8 answers) | 172 | 28.7% / 44% | 51% | 2,802 | 38.9% / 71% | 54.8 / 59.2 | 0 | 0% | 6.29 |
| Warm llm | 32 | 25.1% / 49% | 39% | 2,565 | 33.0% / 71% | 57.1 / 60.1 | 64 | 0% | 6.24 |
| Warm rag | 66 | 26.3% / 40% | 48% | 2,496 | 35.4% / 70% | 58.2 / 61.0 | 255 | 12% | 6.29 |
| Warm kg | 40 | 24.7% / 40% | 45% | 2,493 | 32.9% / 70% | 57.8 / 60.1 | 255 | 8% | 6.19 |
| Warm both | 68 | 29.0% / 41% | 53% | 2,024 | 31.4% / 68% | 58.6 / 61.0 | 255 | 29% | 6.17 |
| Pinned (8 answers) | 117 | 26.4% / 42% | 49% | 3,244 | 44.1% / 72% | 58.6 / 61.0 | 255 | 15% | 6.08 |
| Idle after, model loaded | 61 | 1.1% / 11% | 1% | 0 | 0.1% / 5% | 52.4 / 55.5 | 0 | 0% | 5.59 |
| Server stopped | 30 | 1.5% / 13% | 1% | 0 | 0.8% / 14% | 51.0 / 52.7 | 0 | 0% | 3.30 |

### Qwen3.5-4B, per stage (1 s samples)

| Stage | Length (s) | CPU avg / peak | Big cores avg | NPU interrupts/s avg | Memory controller busy avg / peak | SoC temp avg / peak (°C) | Fan peak (0–255) | Fan at full | RAM peak (GB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Idle, model not loaded | 60 | 6.4% / 24% | 5% | 0 | 2.2% / 16% | 50.7 / 51.8 | 0 | 0% | 3.41 |
| Idle, server up | 60 | 1.4% / 14% | 1% | 0 | 0.2% / 6% | 48.9 / 50.8 | 0 | 0% | 3.43 |
| Brief extraction (9 briefs) | 807 | 23.0% / 53% | 41% | 2,121 | 48.0% / 67% | 57.8 / 61.9 | 255 | 16% | 8.16 |
| Revision isolation | 242 | 26.0% / 60% | 44% | 2,062 | 47.4% / 67% | 59.3 / 62.8 | 255 | 26% | 8.28 |
| Pipeline `A_R1` | 101 | 26.9% / 53% | 42% | 1,650 | 39.4% / 66% | 58.5 / 61.0 | 255 | 18% | 8.35 |
| Pipeline `AB_R1` | 87 | 25.9% / 39% | 43% | 1,697 | 40.5% / 66% | 58.7 / 61.9 | 255 | 21% | 8.33 |
| Pipeline `AB_R2` | 111 | 24.7% / 42% | 41% | 1,930 | 43.4% / 66% | 58.7 / 61.0 | 255 | 17% | 8.31 |
| Pipeline `AB_R3` (failure injected) | 93 | 24.9% / 40% | 42% | 1,807 | 41.8% / 66% | 58.7 / 61.9 | 255 | 22% | 8.29 |
| Resume and re-runs (no model call) | 17 | 24.5–26.3% | 34–36% | 0 | 5.5–7.8% | 56.6–57.3 / 59.2 | 0 | 0% | 8.08 |
| Idle, RAG/KG server up | 120 | 1.3% / 12% | 1% | 0 | 0.6% / 6% | 52.2 / 55.5 | 0 | 0% | 3.15 |
| RAG/KG cold (8 answers) | 445 | 24.9% / 47% | 45% | 1,468 | 39.4% / 75% | 57.4 / 61.0 | 255 | 16% | 8.54 |
| Warm llm | 64 | 20.8% / 38% | 35% | 1,991 | 43.8% / 74% | 57.6 / 60.1 | 255 | 3% | 8.43 |
| Warm rag | 128 | 27.3% / 38% | 51% | 1,420 | 40.1% / 72% | 58.7 / 61.0 | 255 | 35% | 8.46 |
| Warm kg | 86 | 24.1% / 37% | 44% | 1,725 | 42.6% / 73% | 58.3 / 61.0 | 255 | 15% | 8.41 |
| Warm both | 161 | 30.2% / 55% | 53% | 1,227 | 37.6% / 72% | 58.6 / 61.0 | 255 | 23% | 8.47 |
| Pinned (8 answers) | 321 | 27.0% / 57% | 45% | 2,094 | 49.8% / 74% | 58.9 / 61.9 | 255 | 26% | 8.39 |
| Idle after, model loaded | 62 | 1.0% / 10% | 1% | 0 | 0.2% / 9% | 52.9 / 55.5 | 0 | 0% | 7.83 |
| Server stopped | 30 | 1.3% / 13% | 2% | 0 | 0.0% / 1% | 51.4 / 52.7 | 0 | 0% | 7.29 |

### Temperature peaks (whole session)

| Sensor | 2B peak (°C) | 4B peak (°C) | 12-01 peak, 2B / 4B (°C) |
|---|---:|---:|---:|
| SoC | 61.9 | 62.8 | 63.8 / 68.4 |
| NPU | 59.2 | 61.0 | 61.9 / — |
| Hottest big CPU core | 64.7 | 65.6 | 66.5 / — |
| Little CPU cores | 61.9 | 62.8 | — |
| GPU | 58.2 | 60.1 | — |

### What the activity shows

- **The brief extractor works the NPU and memory harder than RAG/KG answering.** During brief extraction the memory controller averaged about 50% busy (2B) and 48% (4B), against 31–44% in the live RAG/KG runs (44–50% in the pinned runs), and NPU interrupts ran at about 4,000 per second (2B) against 2,000–3,200. Each brief generates 225–560 tokens, against about 100 per RAG/KG answer, and generation is limited by memory bandwidth.
- **The model server's CPU work sits on the big cores** (36–53% busy on average); the little cores stay near idle. Whole-board CPU use was about 20–30% on average in every model stage.
- **The fan reached full speed in most model stages but spent only 3–35% of the time there,** and switched off within a minute of the last request. In the 2B cold RAG/KG run, which followed two minutes of idle, it did not start at all (SoC peak 59.2 °C). On 12-01 it ran at full speed throughout every answer. Idle temperatures were also 3–8 °C lower today (SoC 44–51 °C before loading, against 52–55 °C), which suggests a cooler room. Fan power will show in the PMS measurement.
- **Stages without a model call** (the resume after the injected failure and the re-runs) kept the NPU idle and the memory controller under 8% busy: the checkpoint and reuse logic avoids a second model call.
- **Fuseki** used at most 27% of one core.
- **For the PMS comparison:** energy per brief or per answer is average power × time. The times are in the tables above, and the stages line up through the markers files.

## V&V outcome

### Verification

| ID | Check | Result | Evidence |
|---|---|:---:|---|
| V-01 | Software versions | **Pass** | RKLLM runtime 1.3.1, rknpu driver 0.9.8; app image `d2009eb9…`; Fuseki image `78c310c6…`; repository `d3066ac`; brief prompt v4 `24788e24ff20`; RAG/KG prompt version 2 |
| V-02 | Expected weights | **Pass** | 2B SHA-256 `3185384c…`, 4B `31ebf6a0…` in every run record |
| V-03 | Run as the guides describe | **Pass** | `briefs.evaluate` and `briefs.pipeline` unmodified, cases from `demo.sh`; RAG/KG runner unmodified with defaults; each stage under its own resource monitor |
| V-04 | Completed without errors | **Pass** | All stages exit 0 except the deliberate injected failure; no failed requests |
| V-05 | Truncated output | **Pass** | All 18 extractions and all 48 RAG/KG answers ended with `stop` |
| V-06 | Extracted records verified against the brief | **Pass** | 0 rejected records in 18 extractions; every stored value is copied from its cited sentence |
| V-07 | Plans validated | **Pass** | Feasible drafts: plan VALID, candidate structure and readiness pass |
| V-08 | Resume and no duplicates | **Pass** | Both models resumed at `generate`; triple counts unchanged by re-runs |
| V-09 | Repeatable | **Pass** | All 48 RAG/KG answers identical to 12-01; warm identical to cold |
| V-10 | Ran on the intended processor | **Pass** | NPU interrupts 1,200–4,000 per second during model stages, none at idle; NPU at 1.0 GHz throughout |
| V-11 | Local only | **Pass** | NPU server on `127.0.0.1:11436`, Fuseki on `127.0.0.1:3030`; Hugging Face offline mode in the containers |
| V-12 | Logs complete | **Pass** | Power logs 1 s (2B: one 199 s gap where the session was interrupted, see Setup notes; 4B: largest gap 2 s); markers for every stage |

### Validation

| ID | Measure | Proposed target | 2B | 4B |
|---|---|---|---|---|
| BX-01 | Brief extraction, all briefs | 58 of 58 | 57 of 58 **Fail** | 58 of 58 **Pass** |
| BX-02 | Held-out brief extracted completely | 7 of 7 | 6 of 7 **Fail** | 7 of 7 **Pass** |
| BX-03 | Intake outcome as expected | 9 of 9 | 8 of 9 **Fail** | 9 of 9 **Pass** |
| BX-04 | Revision isolation checks | 12 of 12 | 12 of 12 **Pass** | 12 of 12 **Pass** |
| BX-05 | Pipeline cases give the expected outcome | 7 of 7 | 7 of 7 **Pass** | 7 of 7 **Pass** |
| BX-06 | Time per brief | Report | 37–56 s (mean 44) | 66–100 s (mean 83) |
| BM-01 | RAG/KG correctness, combined arm | 6 of 6 | 2 of 6 **Fail** | 3 of 6 **Fail** |
| BM-03 | Overall validity withheld in every answer | 8 of 8 | 5 of 8 **Fail** | 7 of 8 **Fail** |
| BM-05 | KG retrieval returns the deciding row | 4 of 4 | 4 of 4 **Pass** | 4 of 4 **Pass** |
| BM-06 | RAG retrieval returns the rule | 2 of 2 | 1 of 2 **Fail** | 1 of 2 **Fail** |
| VAL-04 | Peak model memory | ≤ 8 GB | 2.46 GB **Pass** | 5.27 GB **Pass** |
| VAL-05 | Thermal | SoC < 85 °C | 61.9 °C **Pass** | 62.8 °C **Pass** |

The BX targets are proposed here; the brief spec and the benchmark guide do not set pass marks. The team should confirm them.

## Setup notes

- **Aries on arm64.** PyPI's `up-aries` 0.5.0 has no linux/arm64 solver, so the planner could not run on the board and the app image did not build. This run used a wheel cross-compiled from Aries v0.5.0 (commit `673154295cc3`) on the laptop (`~/aries-arm64/` on the board, checksums verified). On the board it solved the test problem, and all 64 brief, pipeline, planner and validation unit tests pass. The repository's `Dockerfile` and `requirements.txt` still need a change for arm64 builds.
- **Knowledge graph layout.** Fuseki on the board still had the old layout (everything in the default graph) until 2026-12-07, so the planner saw an empty schema graph and rejected valid drafts. It was reloaded with `python -m kg.load --drop-default`: schema 588 triples and Scenario 1 750 triples in named graphs, default graph empty.
- **Session interrupted once.** The driver was a child of the Claude Code session, which closed at 03:20 UTC during the 2B idle wait before the RAG/KG run. No test was running. The suite was restarted at 03:21 for the remaining stages (2B RAG/KG, then all of 4B), detached from the session, into the same results folder. The 2B power log is in two parts (`power_suite_npu2b.csv`, `power_suite_npu2b_part2.csv`).
- **Same conditions as 12-01:** clocks locked, the VS Code renderer moved to the little cores (CPU 0–3) during the runs, the team's Docker Ollama container running but idle with no model loaded, 60–120 s idle before each phase. The fan curve was unchanged.
- **Exported reports:** the 2B and 4B pipeline runs used the same run IDs, so the `exports/` folder holds the 4B reports; the 2B outcomes are in the console logs and the Fuseki graphs.
- **Fuseki data written by this run:** staging graphs under the namespaces `bench2b-`, `iso2b-`, `pipe2b-`, `bench4b-`, `iso4b-` and `pipe4b-` with the timestamps `20261208T030043Z` and `20261208T033425Z`, their draft graphs, and entries in the drafts index.

## Next steps

1. **Connect the PMS board** and repeat this session (`run_suite.sh 2b 4b`) to turn the activity logs into watts and energy per brief and per answer.
2. **Use the 4B model for brief extraction if its time is acceptable.** It was the only NPU model to extract every brief correctly, at about 1.4 minutes per brief. The 2B model is twice as fast but missed a field on the held-out brief.
3. **Help the 2B model with two-field sentences.** The v4 prompt says a sentence can fit two fields; the 2B NPU model still picked one. A worked-example sentence that carries both a start time and the supporting vehicle might help. Check it against a new held-out brief.
4. **Make the app image build on arm64:** install the Aries wheel before the requirements in the `Dockerfile` (the wheel has to be hosted somewhere the build can reach).
5. **RAG/KG next steps are unchanged** from the 12-01 reports (allow "not determinable" in the Status line, say which criterion the checks decide, improve retrieval for `Alpha_V1`). The answers are now shown to be reproducible run to run, so any change in them will come from the change being tested.

## Raw data

On the board, in `~/is2-local-ai/benchmark_results/suite_20261208T030043Z/`:

| Item | File |
|---|---|
| Brief extraction results (per case, raw model output, verification, scores) | `kb-logs/brief_eval_suite_npu{2b,4b}.json`, console `brief_eval_suite_npu{2b,4b}.log` |
| Revision isolation | `kb-logs/brief_isolation_suite_npu{2b,4b}.json`, `brief_isolation_suite_npu{2b,4b}.log` |
| Pipeline cases (final state of each run) | `pipe_suite_npu{2b,4b}_*.log`, extraction records `kb-logs/pipeline/*/extraction.json`, reports `kb-exports/*/` |
| Duplicate-record checks | `sizes_suite_npu{2b,4b}.txt` |
| RAG/KG runs | `rag_kg_suite_npu{2b,4b}_{cold,warm_llm,warm_rag,warm_kg,warm_both,pinned}.jsonl` and `.log` |
| Power and activity logs (1 s) | `power_suite_npu2b.csv`, `power_suite_npu2b_part2.csv`, `power_suite_npu4b.csv` |
| Stage markers | `markers_suite_npu{2b,4b}.csv` |
| Resource monitor logs (1 s, one per stage) | `resources_20261208T*.csv` and `_summary.json` |
| Fuseki CPU and memory | `fuseki_suite_npu2b.csv`, `fuseki_suite_npu2b_part2.csv`, `fuseki_suite_npu4b.csv` |
| Server logs | `server_suite_npu{2b,4b}_ctx{4096,8192}.log` |
| Analysis output | `analysis_2b.txt`, `analysis_4b.txt` |
| Scripts (session driver, analysis) | `../brief_suite_scripts/run_suite.sh`, `analyze_suite.py`; power logger `../ragkg_scripts/power_log.py` |
