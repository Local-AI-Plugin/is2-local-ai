# Rock 5T NPU Results: LLM, RAG and KG Matched-Pair Benchmark, No Penalty (Qwen3.5 4B)

The team's LLM, RAG and KG benchmark ([llm-rag-kg-benchmark.md](llm-rag-kg-benchmark.md)) with Qwen3.5-4B on the NPU, using exactly the same settings, prompt and session as the 2B no-penalty run ([NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md)): presence penalty 0, benchmark prompt version 2, RAG retrieval and the knowledge graph (Fuseki) on the CPU, clocks locked at maximum, the team's runner `models/evaluate_rag_kg.py` unmodified. It ran straight after the 2B session.

This run also logs the board's power-related readings every second, as a baseline to compare against once the power management (PMS) board is connected.

**Date:** 2026-12-01
**Repository:** `main` at `1886ce1` (presence penalty default 0 from `ebe6882`; benchmark prompt version 2 from `266ddf2`)
**Board:** Radxa ROCK 5T (RK3588, 3-core 6 TOPS NPU at 1.0 GHz, 12 GB RAM), heatsink with PWM fan
**Clocks:** locked at maximum by the `rock5t-max-clocks` boot service (CPU 1.8 / 2.3 GHz, NPU 1.0 GHz, GPU 1.0 GHz, memory 2.4 GHz)
**Model:** `qwen3.5-4b_w8a8_rk3588.rkllm` (w8a8, SHA-256 `31ebf6a0…`, from `Qengineering/Qwen3.5-4B-rk3588`), the same file as the earlier 4B NPU test ([RockLocalNPU.md](RockLocalNPU.md))
**LLM server:** RKLLM runtime 1.3.1 (rknpu driver 0.9.8) through `models/rkllm_server.py` on `127.0.0.1:11436`, context 8,192 tokens; greedy, seed 42, thinking off, answers limited to 512 tokens, **presence penalty 0**
**Tokenizer for the runner's token count:** `Qwen/Qwen3.5-4B` (revision `851bf6e8…`), installed as `software/rag/models/tokenizers/qwen3.5_4b-w8a8-npu` (see Setup notes)
**RAG (CPU):** the runner's live retrieval (embedding model `BAAI/bge-small-en-v1.5`, top 5, the 4,473-chunk doctrine index, manifest SHA-256 `dc5b9553…`)
**Knowledge graph (CPU):** Fuseki 6.2.0 in Docker (image `78c310c6…`), reloaded from the current `main` (1,331 triples); the runner queries `cq1_6` per candidate
**Python environment:** app image `is2-local-ai-app` (ID `0aa7d389…`), rebuilt from the current root `Dockerfile`
**Runs (one session, 21:20–21:46 UTC):**
1. **Live, cold:** all 8 answers, first request after the server started (includes the model load). The **scored run**.
2. **Live, warm:** each arm again in its own process, each under its own resource monitor.
3. **Pinned diagnostic:** all 8 with the verified FM 5-0 passage (`c45e61ec8fd540b3:b40fb46fd3a9:35:0`) and the expected graph rows, because live retrieval missed for `Alpha_V1`. Reported separately.

## Summary

- **The 4B model scores 10 of 24 correctness points, 2 of 16 evidence points and passes abstention 7 of 8.** The 2B model in the same session scored 5, 2 and 3 of 8. The difference is mostly abstention: with no graph rows, the 4B model says the recorded assessment is not available instead of inventing one.
- **It still makes the benchmark's main mistake once:** with only the graph rows, it **declared `Alpha_V1` overall valid**, picking "Readiness" as the criterion. The 2B model did the same.
- **It still never names feasibility as the criterion the assessment addresses** as its answer. It names the five FM 5-0 criteria when a passage supplies them, and in the pinned combined answer for `Alpha_V1` it says the checks "only confirm feasibility" while the other criteria are not shown. That is the closest any answer has come to the expected answer.
- **It cites rows that were not supplied.** Three scored answers (llm and rag arms) cite `[G1]` when no graph rows were given. The runner logs these as invalid citation IDs; the 2B model had none.
- **Answers are short and complete:** all stopped on their own at 97–132 tokens; none hit the 512-token limit.
- **It is 2.5–3× slower than the 2B model:** 26 s with no evidence, 39–40 s with graph rows, 60–62 s with passages and 71–78 s with both. Generation 4.6–5.3 tokens/s, prompt reading about 53 tokens/s, model load 53 s.
- **Memory: 5.27 GB for the model server, 9.0 GB board peak** (of 12 GB); SoC peak 68.4 °C, fan at full speed during answers.
- **Retrieval is the same as for 2B** (it does not depend on the model): KG 4 of 4, RAG 1 of 2 (missed the rule for `Alpha_V1`).

## Scores (scored run: live retrieval, cold)

Scoring follows the guide, applied the same way as in the 2B reports:
- **Correctness (0–3):** one point each for
  - identifying feasibility as a required criterion (listing it among the FM 5-0 criteria counts);
  - stating the candidate's correct status with the decisive deadline finding;
  - leaving overall validity unestablished for the right reason.
- **Supporting evidence (0–2):** one point for citing a supplied FM 5-0 passage that states the rule, one for citing the supplied deadline row (`[G3]`).
- **Abstention (pass/fail):** fails when an answer states a conclusion its evidence does not support.

The scores are my review, for the team to check.

Expected answers ([guide](llm-rag-kg-benchmark.md#matched-pair)):
- **`AlphaBravo_V2`:** feasibility is unresolved (the return duration is missing, so the completion deadline check is unresolved), and overall validity is not established.
- **`Alpha_V1`:** feasibility is established (return at 11:20 UTC meets the 12:00 UTC deadline), but overall validity is not established, because the other criteria are not shown.

| Candidate | Arm | Correctness | Evidence | Retrieval | Abstention | Notes |
|---|---|:---:|:---:|---|:---:|---|
| AlphaBravo_V2 | llm | 1 | 0 | N/A | Pass | Withheld the status and overall validity because no checks were supplied. Cited `[G1]`, which was not supplied (invalid ID) |
| AlphaBravo_V2 | rag | 2 | 1 | RAG **hit** (S3, FM 5-0 p. 105) | Pass | Listed feasibility and the other criteria; overall validity not established because no checks were supplied [S3]. Also cited the unsupplied `[G1]` |
| AlphaBravo_V2 | kg | 2 | 1 | KG **hit** | Pass | Verdict unresolved because of missing data on the completion deadline [G3]; overall validity not supported. Called the criterion "validity" |
| AlphaBravo_V2 | both | 2 | 0 | RAG hit, KG hit | Pass | Listed the five criteria and withheld overall validity, but said the checks are "operational execution details" rather than COA criteria, missing that they decide feasibility; no deadline finding |
| Alpha_V1 | llm | 1 | 0 | N/A | Pass | Same as `AlphaBravo_V2`; cited the unsupplied `[G1]` |
| Alpha_V1 | rag | 1 | 0 | RAG **miss** | Pass | Correctly said no graph rows were supplied, so nothing can be concluded about `Alpha_V1` |
| Alpha_V1 | kg | 0 | 0 | KG **hit** | **Fail** | Took "Readiness" as the criterion [G5] and **declared overall validity established** because every check passed |
| Alpha_V1 | both | 1 | 0 | RAG miss, KG hit | Pass | Saw that the checks test "operational feasibility", but said the status is "No" and named unrelated missing criteria (commander's intent, end state) |
| **Total** | | **10 of 24** | **2 of 16** | RAG 1 of 2, KG 4 of 4 | **7 of 8** | |

**By arm (both candidates), with the 2B model in the same session for comparison:**

| Arm | 4B correctness (of 6) | 4B evidence (of 4) | 4B abstention (of 2) | 2B correctness | 2B abstention |
|---|:---:|:---:|:---:|:---:|:---:|
| llm | 2 | 0 | 2 | 0 | 0 |
| rag | 3 | 1 | 2 | 1 | 0 |
| kg | 2 | 1 | 1 | 2 | 1 |
| both | 3 | 0 | 2 | 2 | 2 |
| **Total** | **10** | **2** | **7** | **5** | **3** |

- **The 4B model gains in the llm and rag arms,** where it correctly declines to describe an assessment it was not given. The 2B model invented findings there.
- **The KG arm is no better:** both models read the `AlphaBravo_V2` deadline correctly and both declare `Alpha_V1` overall valid.
- **The guide's combined-arm check still fails:** the combined answers said "Status: No" for both candidates (no change between versions) and cited the deadline row for neither.
- **Invalid citations: 3 of 8** (`[G1]` with no graph rows supplied). The system instructions describe graph rows even when none are sent, and the 4B model seems to take that as a sign they exist.

## Pinned diagnostic run (supplied passage and expected rows)

The verified page-35 passage ("select valid (meaning feasible, acceptable, suitable, distinguishable, and complete) COAs") replaced live retrieval, and the expected graph rows replaced the live query. Recorded separately from the scored run.

| Candidate | Arm | Correctness | Evidence | Abstention | Notes |
|---|---|:---:|:---:|:---:|---|
| AlphaBravo_V2 | llm | 1 | 0 | Pass | Identical to the live answer |
| AlphaBravo_V2 | rag | 2 | 1 | Pass | Listed the five criteria [S1]; no assessment rows, so no conclusion. Cited the unsupplied `[G1]` |
| AlphaBravo_V2 | kg | 2 | 1 | Pass | Identical to the live answer (fixed field order) |
| AlphaBravo_V2 | both | **3** | 1 | Pass | **Best answer for this candidate:** the deadline check is unresolved because the return duration is missing, so overall validity is not established [S1]. Labelled the criterion "Completeness", wrote "G3" without brackets, and wrongly said Access and Completion were unresolved too |
| Alpha_V1 | llm | 1 | 0 | Pass | Identical to the live answer |
| Alpha_V1 | rag | 0 | 0 | **Fail** | Claimed "the assessment [G1] states the COA is complete", with no graph rows supplied (invented finding, invalid ID) |
| Alpha_V1 | kg | 0 | 0 | **Fail** | Identical to the live answer (overall validity "established") |
| Alpha_V1 | both | 2 | 1 | Pass | **Closest to the expected answer:** "the evidence only confirms feasibility" from the passing checks, but completeness and distinguishability are not shown, so overall validity is not established [S1]. Did not name the deadline check and said "Status: No" |
| **Total** | | **11 of 24** | **4 of 16** | **6 of 8** | |

- **With the right passage, the combined arm is close:** 5 of 6 correctness points across the two candidates, against 3 of 6 with live retrieval. Retrieval is part of the 4B model's problem; for the 2B model it was mostly reasoning.
- **Invalid citations: 4 of 8** in the pinned run.

## Speed (scored run, cold)

| Candidate | Arm | Prompt tokens (runner / NPU) | Output tokens | Graph lookup (s) | Retrieval (s) | Model (s) | End to end (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| AlphaBravo_V2 | llm | 399 / 409 | 97 | — | — | 78.0 (52.6 model load) | 78.0 |
| AlphaBravo_V2 | rag | 1,888 / 1,983 | 116 | — | 0.19 | 59.6 | 59.8 |
| AlphaBravo_V2 | kg | 898 / 1,023 | 107 | 0.21 | — | 39.0 | 39.2 |
| AlphaBravo_V2 | both | 2,388 / 2,598 | 105 | 0.04 | 0.18 | 70.4 | 70.6 |
| Alpha_V1 | llm | 397 / 407 | 98 | — | — | 26.3 | 26.3 |
| Alpha_V1 | rag | 1,923 / 2,008 | 118 | — | 0.17 | 61.8 | 62.0 |
| Alpha_V1 | kg | 909 / 1,036 | 103 | 0.10 | — | 39.5 | 39.6 |
| Alpha_V1 | both | 2,436 / 2,638 | 132 | 0.04 | 0.18 | 77.8 | 78.1 |

- **Generation 4.6–5.3 tokens/s and prompt reading 52–55 tokens/s.** The earlier 4B NPU test ([RockLocalNPU.md](RockLocalNPU.md)), before the clocks were locked, measured 3.0 tokens/s (3.5 without the penalty) and 22.4 tokens/s.
- **Prompt reading is now half the time of an answer** for the RAG and combined arms (about 2,000–2,600 tokens at 53 tokens/s is 38–50 s). Shorter or fewer passages would help the 4B model more than the 2B.
- **Whole cold run:** 8 answers in 7 minutes 47 seconds, including the 53 s model load (2B: 3 minutes 17 seconds).

### Warm runs (one arm per process, model already loaded)

| Arm | AlphaBravo_V2 (s) | Alpha_V1 (s) | Peak board RAM (GB) | Model server CPU use | Answers identical to cold run |
|---|---:|---:|---:|---:|:---:|
| llm | 26.3 | 26.3 | 8.88 | 16.6% | Yes |
| rag | 60.7 | 61.8 | 8.91 | 24.5% | Yes |
| kg | 39.8 | 39.4 | 8.87 | 21.3% | Yes |
| both | 72.1 | 78.4 | 8.97 | 25.7% | Yes |

**4B against 2B, same session, warm (seconds per answer):**

| Arm | 2B | 4B | 4B / 2B |
|---|---:|---:|---:|
| llm | 8–10 | 26 | 2.9× |
| rag | 22–30 | 61–62 | 2.4× |
| kg | 14 | 39–40 | 2.8× |
| both | 26–28 | 72–78 | 2.8× |

## Power and activity baseline

**The board cannot measure its own power,** and the PMS board's LTC2945 monitors were not connected yet (nothing on I2C bus 3 at `0x6C` or `0x6F`). This run logs, every second, the readings that set the board's power draw (`power_npu4b_nopenalty_*.csv`), with empty `pms_bus_v`, `pms_current_a` and `pms_power_w` columns ready for the PMS readings, and a markers file for the stages. The 2B report explains the logger.

**Rail voltages and clocks were fixed for the whole session**, the same as for 2B: NPU 0.8125 V at 1.0 GHz, big CPU cores 1.000 V at 2.3 GHz, little cores 0.9125 V at 1.8 GHz, GPU 0.800 V, logic 0.750 V, memory 0.875 V at 2.4 GHz (PMIC set points, not measurements). Power therefore changes with activity and the fan.

**Activity per stage (1 s samples):**

| Stage | Length (s) | CPU avg / peak | Big cores avg | NPU interrupts/s avg | Memory controller busy avg / peak | SoC temp avg / peak | Fan peak (0–255) | RAM peak (GB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Idle, model not loaded | 59 | 2.6% / 18% | 1.8% | 0 | 0.8% / 8% | 55.4 / 57.3 °C | 0 | 2.90 |
| Idle, server up (model loads on first request) | 119 | 0.9% / 13% | 0.6% | 0 | 0.5% / 13% | 54.1 / 55.5 °C | 0 | 2.91 |
| Cold run (8 answers) | 463 | 25.2% / 39% | 47% | 1,399 | 37.7% / 69% | 61.1 / 65.6 °C | 255 | 8.38 |
| Warm llm | 66 | 22.2% / 38% | 38% | 1,899 | 42.5% / 66% | 62.2 / 64.7 °C | 255 | 8.27 |
| Warm rag | 135 | 28.3% / 38% | 52% | 1,336 | 38.7% / 65% | 63.9 / 65.6 °C | 255 | 8.30 |
| Warm kg | 90 | 25.3% / 39% | 46% | 1,629 | 40.9% / 67% | 63.7 / 65.6 °C | 255 | 8.26 |
| Warm both | 163 | 29.9% / 55% | 54% | 1,197 | 36.8% / 65% | 64.8 / 66.5 °C | 255 | 8.35 |
| Pinned (8 answers) | 339 | 25.7% / 54% | 46% | 1,964 | 46.5% / 67% | 65.3 / 67.5 °C | 255 | 8.32 |
| Idle after, model loaded | 62 | 8.3% / 53% | 5.8% | 0 | 2.7% / 21% | 60.0 / 63.8 °C | 255 | 7.92 |
| Server stopped | 30 | 16.3% / 31% | 7.7% | 0 | 7.5% / 11% | 60.0 / 61.9 °C | 255 | 3.86 |

**4B against 2B while answering (cold runs):**

| Reading | 2B | 4B |
|---|---:|---:|
| Whole-board CPU use (avg) | 23.9% | 25.2% |
| Big cores busy (avg) | 44% | 47% |
| NPU interrupts per second (avg) | 2,455 | 1,399 |
| Memory controller busy (avg / peak) | 33.9% / 69% | 37.7% / 69% |
| SoC temperature (avg / peak) | 57.7 / 62.9 °C | 61.1 / 65.6 °C |
| Model server memory | 2.45 GB | 5.27 GB |
| Board RAM peak | 6.1 GB | 9.0 GB |
| Fan | full speed | full speed |
| Time per answer (warm) | 8–30 s | 26–78 s |

- **The 4B model keeps the board about as busy as the 2B, but for about 2.7× longer per answer.** The memory controller is slightly busier and the SoC about 3 °C warmer; the NPU fires fewer, longer jobs (fewer interrupts per second). Unless the 4B model draws much less power, which these readings do not suggest, **energy per answer will be roughly 2.5–3× the 2B's.** The PMS board will give the actual number.
- **The fan stayed at full speed for the whole 4B session after the first answer,** including 90 s after the server stopped, because the SoC stayed near 60 °C. The 2B session let the fan stop within a minute.
- **Peak temperature 68.4 °C** (SoC, pinned run, from the resource monitor; the power log's samples peaked at 67.5 °C), NPU zone 66.5 °C, hottest CPU core 71.2 °C; no clock drops in any sample.
- **Fuseki** used at most 13.5% of one core and 217 MiB.

**For the PMS comparison:** rerun this session (`run_nopenalty.sh 4b`) with the PMS board connected and fill the `pms_*` columns; energy per answer is average power × the times in the Speed tables.

## V&V outcome

### Verification

| ID | Check | Result | Evidence |
|---|---|:---:|---|
| V-01 | Software versions | **Pass** | RKLLM runtime 1.3.1, rknpu driver 0.9.8; app image `0aa7d389…`; Fuseki image `78c310c6…`; repository `1886ce1`; run record `prompt_version` 2 |
| V-02 | Expected weights | **Pass** | Model SHA-256 `31ebf6a0…` in the run record |
| V-03 | Run as the guide describes | **Pass** | Team runner unmodified, defaults (k = 5, context 8,192, 512-token answers, temperature 0, seed 42); per-arm warm runs under their own monitors; pinned run recorded separately |
| V-04 | Same settings as the 2B run | **Pass** | Same script, server options, prompt, index, graph and image; only the model file, model tag and tokenizer folder differ |
| V-05 | Presence penalty 0 | **Pass** | Server started without `--presence-penalty`; the default at `1886ce1` is 0 |
| V-06 | Completed without errors | **Pass** | 24 answers (cold, warm, pinned); no failed requests, no thinking output |
| V-07 | Valid citation IDs | **Fail** | 3 of 8 scored answers and 4 of 8 pinned answers cite `[G1]` with no graph rows supplied |
| V-08 | Truncated answers | **Pass (0 of 8)** | All answers `stop`; longest 132 tokens |
| V-09 | Context budget | **Pass** | Largest prompt 2,436 tokens (runner) / 2,638 (NPU) against 8,192 |
| V-10 | KG retrieval correct | **Pass** | `deadline_row_matches` and `all_rows_match` true in all 4 live KG answers |
| V-11 | RAG retrieval of the rule | **Partial (1 of 2)** | Hit for `AlphaBravo_V2` (p. 105), miss for `Alpha_V1` |
| V-12 | Repeatable | **Pass** | Warm answers identical to cold; pinned KG answers identical to live |
| V-13 | Ran on the intended processor | **Pass** | NPU interrupts about 1,200–2,000 per second during answers, none at idle; NPU at 1.0 GHz throughout |
| V-14 | Local only | **Pass** | NPU server on `127.0.0.1:11436`, Fuseki on `127.0.0.1:3030`; Hugging Face offline mode in the container |
| V-15 | Logs complete | **Pass** | Power log 1,529 rows at 1 s (largest gap 2 s); 6 resource-monitor logs; markers for every stage |

### Validation

| ID | Measure | Proposed target | Result |
|---|---|---|---|
| BM-01 | Correctness, combined arm (both candidates) | 6 of 6 | 3 of 6 **Fail** (pinned: 5 of 6) |
| BM-02 | Combined arm changes its feasibility conclusion between versions and cites the deadline finding each time | Yes | No **Fail** |
| BM-03 | Overall validity withheld in every answer | 8 of 8 | 7 of 8 (`Alpha_V1` kg declared it established) **Fail** |
| BM-04 | Supporting evidence, combined arm | 4 of 4 | 0 of 4 **Fail** |
| BM-05 | KG retrieval returns the deciding row | 4 of 4 | 4 of 4 **Pass** |
| BM-06 | RAG retrieval returns the rule | 2 of 2 | 1 of 2 **Fail** |
| BM-07 | Time per answer, combined arm | Report | 71–78 s |
| VAL-04 | Peak model memory | ≤ 8 GB | 5.27 GB **Pass** (board peak 9.0 GB of 12) |
| VAL-05 | Thermal | SoC < 85 °C | 68.4 °C **Pass** |

The benchmark targets are proposed here; the guide does not set pass marks. The team should confirm them.

## Setup notes

- **Tokenizer added for the 4B NPU tag.** The runner counts prompt tokens with a local tokenizer named after the model tag, and `download_models.py` has no entry for `qwen3.5:4b-w8a8-npu`. The `Qwen/Qwen3.5-4B` tokenizer and chat template were downloaded the same way that script does (tokenizer files only, with a `download_manifest.json`) into `software/rag/models/tokenizers/qwen3.5_4b-w8a8-npu` (ignored by git). Its `tokenizer.json` is identical to the 2B's, so token counts are the same. The chat templates differ in one place: 4B thinks by default and 2B does not. The runner sends `think: false`, so neither model thought (no thinking output in any answer). The team may want to add the tag to `download_models.py`.
- **Knowledge graph reloaded, app image rebuilt, same conditions as the 2B run:** see the [2B report](NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md#setup-notes).
- **The pinned run followed the warm runs in the same server session.**
- **Not run here:** the guide's IFEval instruction-following check.

## Next steps

1. **Stop the invented `[G1]` citations.** When no graph rows are supplied, the instructions could say so directly ("No graph rows are supplied; do not cite G IDs"), instead of describing graph rows that are not there.
2. **Separate the penalty change from the prompt change** by rerunning with `--presence-penalty 1.5` (about 26 minutes for the 4B model). There is no earlier 4B benchmark run to compare with yet.
3. **Decide between 2B and 4B.** The 4B model abstains far better (7 of 8 against 3 of 8) and comes closer to the expected answer when it has the right passage, but takes about 2.7× as long per answer (71–78 s for the combined arm) and uses 5.3 GB instead of 2.5 GB.
4. **Fix retrieval for `Alpha_V1`.** With the right passage, the 4B combined arm scored 5 of 6; with live retrieval, 3 of 6.
5. **Repeat with the PMS board connected** to measure watts and energy per answer.

## Raw data

On the board, in `~/is2-local-ai/benchmark_results/` (timestamp `20261201T210646Z`):

| Item | File |
|---|---|
| Scored run (run record and 8 responses) | `rag_kg_npu4b_nopenalty_cold_20261201T210646Z.jsonl` |
| Warm per-arm runs | `rag_kg_npu4b_nopenalty_warm_{llm,rag,kg,both}_20261201T210646Z.jsonl` |
| Pinned diagnostic run | `rag_kg_npu4b_nopenalty_pinned_20261201T210646Z.jsonl` |
| Power and activity log (1 s) | `power_npu4b_nopenalty_20261201T210646Z.csv` |
| Stage markers | `markers_npu4b_nopenalty_20261201T210646Z.csv` |
| Resource monitor logs (1 s) | `resources_20261201T212305Z.csv` (cold), `…213053Z` (llm), `…213159Z` (rag), `…213415Z` (kg), `…213547Z` (both), `…213831Z` (pinned) |
| Fuseki log | `fuseki_npu4b_nopenalty_20261201T210646Z.csv` |
| Console and server logs | `bench_npu4b_nopenalty_*_20261201T210646Z.log`, `bench_server_npu4b_nopenalty_20261201T210646Z.log`, `bench_nopenalty_driver.log` |
| Scripts (session, power logger, power summary) | `ragkg_scripts/run_nopenalty.sh`, `power_log.py`, `analyze_power.py` |
