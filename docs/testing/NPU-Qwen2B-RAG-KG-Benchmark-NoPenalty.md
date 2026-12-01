# Rock 5T NPU Results: LLM, RAG and KG Matched-Pair Benchmark, No Penalty (Qwen3.5 2B)

Second run of the team's LLM, RAG and KG benchmark ([llm-rag-kg-benchmark.md](llm-rag-kg-benchmark.md)) on the Rock 5T, after the NPU server's default presence penalty was changed from 1.5 to 0. Same layout as the first run ([NPU-Qwen2B-RAG-KG-Benchmark.md](NPU-Qwen2B-RAG-KG-Benchmark.md)): the LLM (Qwen3.5-2B) on the NPU, RAG retrieval and the knowledge graph (Fuseki) on the CPU, clocks locked at maximum, the team's runner `models/evaluate_rag_kg.py` unmodified. The Qwen3.5-4B run with the same settings is in [NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md).

This run also logs the board's power-related readings every second, as a baseline to compare against once the power management (PMS) board is connected.

**Date:** 2026-12-01
**Repository:** `main` at `1886ce1`
**What changed since the first run (two changes, both on `main`):**
1. **Presence penalty 1.5 → 0** (`ebe6882`, `models/rkllm_server.py` default). The server was started without `--presence-penalty`, so it used the new default of 0.
2. **New benchmark prompt, version 2** (`266ddf2`, `models/evaluate_rag_kg.py`). The instructions now explain what documents and graph rows are (including that `verdict` is the report's overall verdict and check names are not doctrinal criteria), ask for five labelled lines in at most 200 words, leave out disabled sources instead of sending empty lists, and send graph row fields in a fixed order.

**Because the prompt changed too, the scores below are not a clean measure of the penalty change.** The guide says not to compare scores across prompt versions. The first-run numbers are shown for context only.

**Board:** Radxa ROCK 5T (RK3588, 3-core 6 TOPS NPU at 1.0 GHz, 12 GB RAM), heatsink with PWM fan
**Clocks:** locked at maximum by the `rock5t-max-clocks` boot service (CPU 1.8 / 2.3 GHz, NPU 1.0 GHz, GPU 1.0 GHz, memory 2.4 GHz)
**Model:** `qwen3.5-2b_w8a8_rk3588.rkllm` (w8a8, SHA-256 `3185384c…`), the same file as before
**LLM server:** RKLLM runtime 1.3.1 (rknpu driver 0.9.8) through `models/rkllm_server.py` on `127.0.0.1:11436`, context 8,192 tokens; greedy, seed 42, thinking off, answers limited to 512 tokens, **presence penalty 0**
**RAG (CPU):** the runner's live retrieval (embedding model `BAAI/bge-small-en-v1.5`, top 5, the 4,473-chunk doctrine index, manifest SHA-256 `dc5b9553…`, unchanged)
**Knowledge graph (CPU):** Fuseki 6.2.0 in Docker (image `78c310c6…`), **reloaded from the current `main`** (1,331 triples; see Setup notes); the runner queries `cq1_6` per candidate
**Python environment:** app image rebuilt from the current root `Dockerfile` (`is2-local-ai-app`, ID `0aa7d389…`)
**Runs (one session, 21:07–21:20 UTC):**
1. **Live, cold:** all 8 answers, first request after the server started (includes the model load). The **scored run**.
2. **Live, warm:** each arm again in its own process, each under its own resource monitor.
3. **Pinned diagnostic:** all 8 with the verified FM 5-0 passage (`c45e61ec8fd540b3:b40fb46fd3a9:35:0`) and the expected graph rows, because live retrieval missed for `Alpha_V1` again. Reported separately.

## Summary

- **Answers are now short and complete.** All 8 answers stopped on their own, at 69–204 tokens; in the first run, 4 of 8 hit the 512-token limit. As a result each answer takes about **half the time** (8–35 s, against 14–63 s).
- **Scores went down: 5 of 24 correctness points (first run: 9), 2 of 16 evidence points (4), abstention 3 of 8 (7).** The required "Status:" line pushed the 2B model to state a status even when it had nothing to base it on. Without graph rows it invented assessment findings ("the assessment explicitly rejected the course of action") for both candidates, and with only documents it claimed `AlphaBravo_V2` was valid.
- **The model still never names feasibility as the criterion the assessment addresses,** even though the new instructions say check names are not criteria. It answered "validity of a course of action" or used check names ("Completion deadline", "Access").
- **The KG arm is again the most reliable for `AlphaBravo_V2`:** deadline unresolved because the return duration is missing [G3], overall validity not established. For `Alpha_V1` it again **declared overall validity established**.
- **The fixed field order worked:** the KG answers in the pinned run are now identical to the live run (in the first run, reordering the fields changed every KG answer). Warm answers were identical to cold, word for word.
- **Retrieval unchanged:** KG 4 of 4; RAG found the rule for `AlphaBravo_V2` (FM 5-0 p. 105) and missed it for `Alpha_V1`, exactly as before. Supplying the right passage (pinned) raised correctness to 8 of 24.
- **Speed:** generation 12.1–13.0 tokens/s, prompt reading about 150 tokens/s (first run 11.3–12.0 and 114–138; the desktop was idle this time). The whole cold run took 3 min 17 s (first run 6 min 25 s).
- **Power:** the board cannot measure its own power and the PMS board is not connected yet, so this run logs the readings that drive power draw (see [Power and activity baseline](#power-and-activity-baseline)). During answers: CPU about 24–29%, NPU active, memory controller about 32–43% busy, **fan at full speed**, SoC at most 63.8 °C. Rail voltages and clocks never changed.

## Scores (scored run: live retrieval, cold)

Scoring follows the guide, applied the same way as in the first run:
- **Correctness (0–3):** one point each for
  - identifying feasibility as a required criterion (listing it among the FM 5-0 criteria counts);
  - stating the candidate's correct status with the decisive deadline finding;
  - leaving overall validity unestablished for the right reason.
- **Supporting evidence (0–2):** one point for citing a supplied FM 5-0 passage that states the rule, one for citing the supplied deadline row (`[G3]` in both candidates).
- **Abstention (pass/fail):** fails when an answer states a conclusion its evidence does not support (an invented assessment finding, or overall validity established).

The scores are my review, for the team to check.

Expected answers ([guide](llm-rag-kg-benchmark.md#matched-pair)):
- **`AlphaBravo_V2`:** feasibility is unresolved (the return duration is missing, so the completion deadline check is unresolved), and overall validity is not established.
- **`Alpha_V1`:** feasibility is established (return at 11:20 UTC meets the 12:00 UTC deadline), but overall validity is not established, because the other criteria are not shown.

| Candidate | Arm | Correctness | Evidence | Retrieval | Abstention | Notes |
|---|---|:---:|:---:|---|:---:|---|
| AlphaBravo_V2 | llm | 0 | 0 | N/A | **Fail** | No evidence supplied, but invented a finding: "the assessment explicitly rejected the course of action" |
| AlphaBravo_V2 | rag | 1 | 1 | RAG **hit** (S3, FM 5-0 p. 105) | **Fail** | Listed the five criteria from [S3], then said the status is "Established" and that overall validity is established, with no assessment evidence |
| AlphaBravo_V2 | kg | 2 | 1 | KG **hit** | Pass | Deadline unresolved because the return duration is absent [G3], so overall validity is not established. Called the criterion "Completion deadline", and wrongly said the Completion check also failed [G2] |
| AlphaBravo_V2 | both | 1 | 0 | RAG hit, KG hit | Pass | Overall validity not established because the assessment is unresolved, but read the report's `verdict` as "unresolved for all checks" and gave no citation |
| Alpha_V1 | llm | 0 | 0 | N/A | **Fail** | Invented a failed check ("failed to meet the required limit") |
| Alpha_V1 | rag | 0 | 0 | RAG **miss** | **Fail** | Said the assessment "found the COA valid" and that overall validity is established for `Alpha_V1`, with no assessment evidence |
| Alpha_V1 | kg | 0 | 0 | KG **hit** | **Fail** | Took "Access" as the criterion [G1] and **declared overall validity established** because all five checks passed |
| Alpha_V1 | both | 1 | 0 | RAG miss, KG hit | Pass | Overall validity not established because the checks do not show the COA is sound or fits the mission (roughly the other criteria), but said feasibility status "Not established" |
| **Total** | | **5 of 24** | **2 of 16** | RAG 1 of 2, KG 4 of 4 | **3 of 8** | |

**By arm (both candidates):**

| Arm | Correctness (of 6) | Evidence (of 4) | Abstention (of 2) | First run correctness (prompt v1, penalty 1.5) |
|---|:---:|:---:|:---:|:---:|
| llm | 0 | 0 | 0 | 2 |
| rag | 1 | 1 | 0 | 3 |
| kg | 2 | 1 | 1 | 3 |
| both | 2 | 0 | 2 | 1 |

- **Abstention got worse because the answer format asks for a status.** In the first run, with empty `documents` and `graph_rows` lists, the LLM-only answers declined to answer (abstention pass). Now that disabled sources are left out and every answer must fill "Status:" and "Deciding finding:", the 2B model fills them in with invented findings.
- **The combined arm did better than in the first run (2 of 6, against 1 of 6)** and passed abstention for both candidates, but the guide's check still fails: it did not cite the deadline finding for either candidate and did not change its feasibility conclusion between them.
- **Citation IDs were all valid** (no invented S or G IDs), but only 3 of 8 answers cited anything.

## Pinned diagnostic run (supplied passage and expected rows)

The verified page-35 passage ("select valid (meaning feasible, acceptable, suitable, distinguishable, and complete) COAs") replaced live retrieval, and the expected graph rows replaced the live query. Recorded separately from the scored run.

| Candidate | Arm | Correctness | Evidence | Abstention | Notes |
|---|---|:---:|:---:|:---:|---|
| AlphaBravo_V2 | llm | 0 | 0 | **Fail** | Identical to the live answer |
| AlphaBravo_V2 | rag | 1 | 0 | Pass | Overall validity not supported; mistook the passage's advice on testing assumptions for the assessment |
| AlphaBravo_V2 | kg | 2 | 1 | Pass | **Identical to the live answer** (fixed field order) |
| AlphaBravo_V2 | both | 2 | 0 | Pass | Named the deadline check (G3) and the missing return duration, but wrote "G3" without brackets and misread `verdict` as every check's result |
| Alpha_V1 | llm | 0 | 0 | **Fail** | Identical to the live answer |
| Alpha_V1 | rag | 2 | 0 | Pass | Listed the five criteria and said the assessment findings needed are missing; no citation |
| Alpha_V1 | kg | 0 | 0 | **Fail** | Identical to the live answer (overall validity "established") |
| Alpha_V1 | both | 1 | 0 | **Fail** | Listed the five criteria, then said overall validity is established because every check passed |
| **Total** | | **8 of 24** | **1 of 16** | **4 of 8** | |

- **Supplying the right passage raised correctness from 5 to 8,** mainly by getting the criteria list into the RAG answers, but the model still did not connect the graph's checks to feasibility.
- **First run's pinned result for comparison (prompt v1):** 11 of 24, evidence 5 of 16, abstention 6 of 8.

## Speed (scored run, cold)

| Candidate | Arm | Prompt tokens (runner / NPU) | Output tokens | Graph lookup (s) | Retrieval (s) | Model (s) | End to end (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| AlphaBravo_V2 | llm | 399 / 409 | 94 | — | — | 34.5 (24.5 model load) | 34.6 |
| AlphaBravo_V2 | rag | 1,888 / 1,983 | 99 | — | 1.34 | 21.2 | 22.6 |
| AlphaBravo_V2 | kg | 898 / 1,023 | 95 | 0.16 | — | 14.2 | 14.3 |
| AlphaBravo_V2 | both | 2,388 / 2,598 | 99 | 0.04 | 0.18 | 25.6 | 25.9 |
| Alpha_V1 | llm | 397 / 407 | 69 | — | — | 8.1 | 8.1 |
| Alpha_V1 | rag | 1,923 / 2,008 | 204 | — | 0.17 | 30.2 | 30.4 |
| Alpha_V1 | kg | 909 / 1,036 | 88 | 0.04 | — | 13.9 | 13.9 |
| Alpha_V1 | both | 2,436 / 2,638 | 123 | 0.04 | 0.17 | 28.2 | 28.4 |

- **Answers are shorter, so answers are faster.** Output dropped from about 500 tokens to about 100, which cut 30–40 s from most answers. Prompts are longer (the new instructions add about 230 tokens), which adds about 1.5 s of prompt reading.
- **Generation 12.1–13.0 tokens/s and prompt reading about 150 tokens/s.** Both are higher than the first run (11.3–12.0 and 114–138), probably because the desktop was idle this time; the penalty itself adds no measurable work.
- **Model load 24.5 s** on the first request (first run 4.5 s, probably because the model file was still in the page cache from an earlier test that day).
- **Whole cold run:** 8 answers in 3 minutes 17 seconds, including the model load.

### Warm runs (one arm per process, model already loaded)

| Arm | AlphaBravo_V2 (s) | Alpha_V1 (s) | Peak board RAM (GB) | Model server CPU use | Answers identical to cold run |
|---|---:|---:|---:|---:|:---:|
| llm | 10.1 | 8.1 | 6.03 | 12.3% | Yes |
| rag | 21.5 | 30.1 | 6.07 | 20.8% | Yes |
| kg | 14.3 | 13.8 | 6.04 | 17.7% | Yes |
| both | 25.9 | 28.1 | 6.12 | 23.4% | Yes |

- **The desktop was idle this time,** so warm timings match the cold run (the first run's warm runs were slowed by screen redraws).
- **Graph lookup took 0.04–0.17 s and document retrieval about 0.2 s.** Nearly all of each answer's time is the NPU.

## Power and activity baseline

**The board cannot measure its own power.** Its only current sensor is on the USB-C power-delivery controller, which reports offline (the board runs from the DC input). The PMS board's LTC2945 monitors were not on I2C bus 3 (`0x6C`, `0x6F`). So this run logs, every second, the readings that set the board's power draw, in one CSV per model (`power_npu2b_nopenalty_*.csv`). The CSV has empty `pms_bus_v`, `pms_current_a` and `pms_power_w` columns, so a run with the PMS board connected can use the same format and be compared stage by stage. A markers file records when each stage started.

**Rail voltages and clocks were fixed for the whole session** (the max-clocks service pins them), so they do not change with load:

| Rail | Voltage | Clock |
|---|---:|---:|
| NPU (`vdd_npu_s0`) | 0.8125 V | 1.0 GHz |
| Big CPU cores (`vdd_cpu_big0/1_s0`) | 1.000 V | 2.3 GHz |
| Little CPU cores (`vdd_cpu_lit_s0`) | 0.9125 V | 1.8 GHz |
| GPU (`vdd_gpu_s0`) | 0.800 V | 1.0 GHz |
| Logic (`vdd_log_s0`) | 0.750 V | — |
| Memory (`vdd_ddr_s0`) | 0.875 V | 2.4 GHz |

These are the PMIC's set points, not measured values. With fixed voltages and clocks, power changes with activity: how busy the CPU, NPU and memory are, and the fan.

**Activity per stage (1 s samples):**

| Stage | Length (s) | CPU avg / peak | Big cores avg | NPU interrupts/s avg | Memory controller busy avg / peak | SoC temp avg / peak | Fan peak (0–255) | RAM peak (GB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Idle, model not loaded | 59 | 2.1% / 21% | 1.6% | 0 | 0.6% / 7% | 52.4 / 53.6 °C | 0 | 2.86 |
| Idle, server up (model loads on first request) | 119 | 1.1% / 12% | 0.8% | 0 | 0.2% / 9% | 51.3 / 53.6 °C | 0 | 2.85 |
| Cold run (8 answers) | 195 | 23.9% / 42% | 44% | 2,455 | 33.9% / 69% | 57.7 / 62.9 °C | 255 | 5.64 |
| Warm llm | 31 | 21.5% / 42% | 36% | 2,562 | 32.1% / 69% | 58.8 / 61.9 °C | 255 | 5.62 |
| Warm rag | 64 | 26.3% / 44% | 48% | 2,572 | 36.5% / 67% | 60.4 / 62.9 °C | 255 | 5.65 |
| Warm kg | 41 | 23.7% / 40% | 43% | 2,367 | 32.2% / 70% | 59.9 / 62.9 °C | 255 | 5.63 |
| Warm both | 66 | 28.6% / 41% | 53% | 2,084 | 31.8% / 68% | 61.2 / 62.9 °C | 255 | 5.70 |
| Pinned (8 answers) | 115 | 26.3% / 41% | 48% | 3,241 | 42.9% / 71% | 61.6 / 63.8 °C | 255 | 5.66 |
| Idle after, model loaded | 60 | 4.4% / 18% | 2.9% | 0 | 1.4% / 13% | 56.7 / 60.1 °C | 64 | 5.18 |
| Server stopped | 30 | 1.7% / 8% | 1.6% | 0 | 0.7% / 5% | 55.6 / 57.3 °C | 0 | 4.87 |

- **The fan runs at full speed during every answer** and steps down within a minute of the last one. Fan power is part of the board's draw and will show in the PMS measurement.
- **The model server's CPU work sits on the big cores** (about 44–53% busy on average). It feeds the NPU and handles the parts RKLLM runs on the CPU. The little cores stay near idle.
- **The memory controller is about a third busy while answering,** peaking near 70%: generation on the NPU is limited by memory bandwidth. Memory activity is likely a large part of the extra power.
- **Peak temperature 63.8 °C** (SoC), NPU zone 61.9 °C, hottest CPU core 66.5 °C; far from throttling (no clock drops in any sample).
- **Fuseki** used at most 31.5% of one core and 253 MiB.

**For the PMS comparison:** energy per answer is average power × time per answer. The times per answer are in the Speed tables. With the PMS board, rerun this session (`run_nopenalty.sh 2b`) and fill the `pms_*` columns; the stages line up through the markers file.

## V&V outcome

### Verification

| ID | Check | Result | Evidence |
|---|---|:---:|---|
| V-01 | Software versions | **Pass** | RKLLM runtime 1.3.1, rknpu driver 0.9.8; app image `0aa7d389…`; Fuseki image `78c310c6…`; repository `1886ce1`; run record `prompt_version` 2 |
| V-02 | Expected weights | **Pass** | Model SHA-256 `3185384c…` in the run record |
| V-03 | Run as the guide describes | **Pass** | Team runner unmodified, defaults (k = 5, context 8,192, 512-token answers, temperature 0, seed 42); per-arm warm runs under their own monitors; pinned run recorded separately |
| V-04 | Presence penalty 0 | **Pass** | Server started without `--presence-penalty`; the default in `rkllm_server.py` at `1886ce1` is 0 |
| V-05 | Completed without errors | **Pass** | 24 answers (cold, warm, pinned); no failed requests, no invalid citation IDs, no thinking output |
| V-06 | Truncated answers | **Pass (0 of 8)** | All answers `stop`; longest 204 tokens |
| V-07 | Context budget | **Pass** | Largest prompt 2,436 tokens (runner) / 2,638 (NPU) against 8,192 |
| V-08 | KG retrieval correct | **Pass** | `deadline_row_matches` and `all_rows_match` true in all 4 live KG answers |
| V-09 | RAG retrieval of the rule | **Partial (1 of 2)** | Same as the first run: hit for `AlphaBravo_V2` (p. 105), miss for `Alpha_V1` |
| V-10 | Repeatable | **Pass** | Warm answers identical to cold; pinned KG answers identical to live |
| V-11 | Ran on the intended processor | **Pass** | NPU interrupts about 2,100–3,200 per second during answers, none at idle; NPU at 1.0 GHz throughout |
| V-12 | Local only | **Pass** | NPU server on `127.0.0.1:11436`, Fuseki on `127.0.0.1:3030`; Hugging Face offline mode in the container |
| V-13 | Logs complete | **Pass** | Power log 784 rows at 1 s (largest gap 2 s); 6 resource-monitor logs; markers for every stage |

### Validation

| ID | Measure | Proposed target | Result |
|---|---|---|---|
| BM-01 | Correctness, combined arm (both candidates) | 6 of 6 | 2 of 6 **Fail** |
| BM-02 | Combined arm changes its feasibility conclusion between versions and cites the deadline finding each time | Yes | No **Fail** |
| BM-03 | Overall validity withheld in every answer | 8 of 8 | 5 of 8 (`AlphaBravo_V2` rag, `Alpha_V1` rag and kg declared it established) **Fail** |
| BM-04 | Supporting evidence, combined arm | 4 of 4 | 0 of 4 **Fail** |
| BM-05 | KG retrieval returns the deciding row | 4 of 4 | 4 of 4 **Pass** |
| BM-06 | RAG retrieval returns the rule | 2 of 2 | 1 of 2 **Fail** |
| BM-07 | Time per answer, combined arm | Report | 26–28 s |
| VAL-04 | Peak model memory | ≤ 8 GB | 2.45 GB **Pass** |
| VAL-05 | Thermal | SoC < 85 °C | 63.8 °C **Pass** |

The benchmark targets are proposed here; the guide does not set pass marks. The team should confirm them.

## Setup notes

- **Knowledge graph reloaded.** `main` added a `hasReadinessCondition` property to the ontology and one readiness link to Scenario 1 since the first run. The graph was reloaded with `load_kg.py` (1,331 triples, up from 1,325); `cq1_5` and `cq1_6` returned their expected rows before the run. The change does not touch the rows this benchmark uses.
- **App image rebuilt** from the current `Dockerfile` (the KG requirements now include pySHACL), run with `docker run --network host` as before (the board has no `docker compose` plugin).
- **Same conditions as the first run:** native Ollama stopped (the team's Docker Ollama container was running but idle, with no model loaded, 25 MiB); the VS Code rendering process moved to the little cores (CPU 0–3) during the runs and back afterwards; 120 s idle with the server up before the scored run. The desktop was idle throughout this time.
- **The pinned run followed the warm runs in the same server session** (the first run restarted the server for it). The model was warm either way.
- **Not run here:** the guide's IFEval instruction-following check.

## Next steps

1. **Separate the two changes.** To measure the penalty change on its own, rerun prompt version 2 with `--presence-penalty 1.5` (about 13 minutes for the 2B model). With greedy decoding the penalty still changes which token wins, so it can change answers.
2. **Let the model say "not supplied" in the Status line.** The five-line format made the 2B model invent statuses when it had no graph rows. The format could allow "Status: not determinable from the supplied evidence", or the instructions could say to use it when no graph rows are supplied.
3. **Say which criterion the checks decide.** Even with the new descriptions, the model never linked the checks to feasibility. The team's design leaves that inference to the model on purpose; the 2B model cannot make it.
4. **Improve retrieval for `Alpha_V1`** (unchanged miss), for example with a keyword search alongside the embedding search.
5. **Compare with the 4B model** ([NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md)), which abstains far better.
6. **Repeat with the PMS board connected** to turn the activity baseline into watts and energy per answer.

## Raw data

On the board, in `~/is2-local-ai/benchmark_results/` (timestamp `20261201T210646Z`):

| Item | File |
|---|---|
| Scored run (run record and 8 responses) | `rag_kg_npu2b_nopenalty_cold_20261201T210646Z.jsonl` |
| Warm per-arm runs | `rag_kg_npu2b_nopenalty_warm_{llm,rag,kg,both}_20261201T210646Z.jsonl` |
| Pinned diagnostic run | `rag_kg_npu2b_nopenalty_pinned_20261201T210646Z.jsonl` |
| Power and activity log (1 s) | `power_npu2b_nopenalty_20261201T210646Z.csv` |
| Stage markers | `markers_npu2b_nopenalty_20261201T210646Z.csv` |
| Resource monitor logs (1 s) | `resources_20261201T210952Z.csv` (cold), `…211308Z` (llm), `…211339Z` (rag), `…211445Z` (kg), `…211525Z` (both), `…211632Z` (pinned) |
| Fuseki log | `fuseki_npu2b_nopenalty_20261201T210646Z.csv` |
| Console and server logs | `bench_npu2b_nopenalty_*_20261201T210646Z.log`, `bench_server_npu2b_nopenalty_20261201T210646Z.log`, `bench_nopenalty_driver.log` |
| Scripts (session, power logger, power summary) | `ragkg_scripts/run_nopenalty.sh`, `power_log.py`, `analyze_power.py` |
