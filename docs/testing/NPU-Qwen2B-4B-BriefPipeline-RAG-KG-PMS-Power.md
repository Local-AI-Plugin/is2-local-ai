# Rock 5T NPU Results with PMS Power Measurement: Brief Pipeline, RAG and KG (Qwen3.5 2B and 4B)

Repeat of the brief pipeline and RAG/KG suite ([NPU-Qwen2B-4B-BriefPipeline-RAG-KG-Suite.md](NPU-Qwen2B-4B-BriefPipeline-RAG-KG-Suite.md), 2026-12-08 03:00 UTC), now with the **PMS board connected**. Its LTC2945 power monitor measured the board's input voltage, current and power throughout, so this is the first run with **real watts and energy per brief and per answer**. The tests, settings and scripts are the same as in the earlier run. Accuracy is reported again in full.

**Date:** 2026-12-08 (21:09–22:26 UTC)
**Repository:** `main` at `988dc6b`
**Board:** Radxa ROCK 5T (RK3588, 3-core 6 TOPS NPU at 1.0 GHz, 12 GB RAM), heatsink with PWM fan, powered at 12 V through the PMS board
**Clocks:** locked at maximum by the `rock5t-max-clocks` boot service: little cores 1.8 GHz, **big cores 2.256 GHz** (see [Setup notes](#setup-notes)), NPU 1.0 GHz, GPU 1.0 GHz, memory 2.4 GHz; no clock changed in any sample
**Models:** `qwen3.5-2b_w8a8_rk3588.rkllm` (SHA-256 `3185384c…`) and `qwen3.5-4b_w8a8_rk3588.rkllm` (SHA-256 `31ebf6a0…`)
**LLM server:** RKLLM runtime 1.3.1 (rknpu driver 0.9.8) through `models/rkllm_server.py` on `127.0.0.1:11436`; greedy, seed 42, thinking off, presence penalty 0; context 4,096 for the brief tests and 8,192 for RAG/KG
**Brief extraction:** prompt v4 (`24788e24ff20`); **RAG/KG:** the team's runner `models/evaluate_rag_kg.py`, prompt version 2, unmodified
**Planner:** Aries 0.5.0 (arm64 build); **knowledge graph:** Fuseki 6.2.0, named graphs (schema 588, Scenario 1 750 triples)
**Python environment:** `is2-local-ai-app:validate-aries` (ID `d2009eb9…`), the same image as the earlier run
**Power measurement:** PMS board LTC2945 on I2C bus 3 at `0x6C` (40-pin header pins 13 SCL, 15 SDA), read about 10 times a second and averaged per second by `power_log.py`

**Tests, per model (same as the earlier run):**

| Phase | Test |
|---|---|
| A (context 4,096) | Brief extraction accuracy (`briefs.evaluate run`, 9 briefs); revision isolation (12 checks); pipeline cases from `demo.sh` (feasible, missing field, conflicting deadline, injected failure and resume, two re-runs) |
| B (context 8,192) | RAG/KG matched pair: cold (8 answers, scored), warm per arm, pinned diagnostic |

## Summary

- **Accuracy is unchanged and repeatable.**
  - **Brief extraction:** 4B **58 of 58**, 2B **57 of 58**. The 2B model again missed `support` on the held-out brief, so intake blocked that brief.
  - **Revision isolation:** 12 of 12 checks pass for both models.
  - **Pipeline cases:** 7 of 7 give the expected outcome for both models.
  - **RAG/KG:** all 48 answers are identical, word for word, to the earlier runs (cold, warm and pinned, both models), so the scores stand: **2B 5 of 24 correctness, 2 of 16 evidence, abstention 3 of 8; 4B 10 of 24, 2 of 16, 7 of 8.**
- **The board draws 2.8–4.0 W idle and 6.6–8.3 W on average while the model works**, peaking at **10.4 W**. The 4B model draws only slightly more power than the 2B model (about 0.3–0.5 W more on average), but takes about twice as long, so it uses about twice the energy.
- **Energy per task:**

  | Task | 2B | 4B |
  |---|---:|---:|
  | Brief extraction, per brief | **0.096 Wh** (346 J) | **0.182 Wh** (655 J) |
  | Full pipeline case, upload to exported reports | **0.10–0.12 Wh** | **0.16–0.21 Wh** |
  | RAG/KG answer, scored run (average of 8) | **0.046 Wh** (166 J) | **0.130 Wh** (469 J)* |
  | Resume or re-run (no model call) | 0.005–0.011 Wh | 0.005–0.010 Wh |

  *90% of seconds measured; see [Measurement quality](#measurement-quality).
- **Input voltage is stiff:** 11.975–12.025 V in every valid sample. The largest drop under load was 50 mV (0.4%), two steps of the monitor's 25 mV resolution.
- **Temperature: SoC peak 61.9 °C for both models,** NPU 60.1 °C, hottest CPU core 63.8 °C (2B) and 64.7 °C (4B). Far below throttling (85 °C).
- **Measurement quality:** the 2B session was measured without a single bad reading. In the 4B session the I2C link to the PMS board dropped out for 100 s and returned garbage voltages in 13 other seconds. Those 112 seconds (4%) were left out. This points to a marginal I2C connection; see [Measurement quality](#measurement-quality).
- **The power figures assume a 10 mΩ sense resistor** on the LTC2945, the same value as the eFuse's sense resistor in `hardware/power/01_Input_Protection_Design_Notes.md`. This has not been confirmed for the monitor. The raw sense voltage is logged, so every figure can be rescaled exactly (current and power scale with 0.010 / R).

## Brief extraction accuracy

Scored against the Scenario 1 individuals and the hand-checked keys, as in [brief-extraction-results.md](brief-extraction-results.md). Each case starts with an empty staging graph (checked).

| Case | Expected | 2B correct | 4B correct | Intake (2B / 4B) | Expected intake | 2B s | 4B s |
|---|---:|---:|---:|---|---|---:|---:|
| BriefA_R1 | 6 | 6 | 6 | conforms / conforms | conforms | 65.5 (cold) | 122.5 (cold) |
| BriefAB_R1 | 5 | 5 | 5 | violations / violations | violations (terrain missing) | 35.7 | 62.8 |
| BriefAB_R2 | 7 | 7 | 7 | violations / violations | violations (1 conflict) | 49.8 | 85.1 |
| BriefAB_R3 | 6 | 6 | 6 | conforms / conforms | conforms | 37.9 | 70.1 |
| BriefA_R2 | 6 | 6 | 6 | conforms / conforms | conforms | 38.0 | 69.1 |
| BriefAProse_R1 | 6 | 6 | 6 | conforms / conforms | conforms | 39.8 | 74.6 |
| BriefABProse_R1 | 7 | 7 | 7 | conforms / conforms | conforms | 33.5 | 85.2 |
| BriefAProse_R2 | 8 | 8 | 8 | conforms / conforms | conforms | 61.4 | 93.7 |
| BriefABProse_R2 (held out) | 7 | **6** | 7 | **violations** / conforms | conforms | 41.9 | 83.8 |
| **Total** | **58** | **57** | **58** | 2B 8 of 9, 4B 9 of 9 as expected | | | |

- **Same result as the earlier run, assertion for assertion.** No extras, misclassifications, wrong sources, wrong values or rejected records; every output ended with `stop`.
- **The 2B miss** is the same as before: "Rover01 departs from staging at 10:45 UTC on 26 November 2026, carrying its inspection camera." fits both the start time and `support`. The 2B model gave it only the start time, so `support` was missing.
- **The 4B model's one extra** (the return-deadline sentence also filed under `objectives`) is listed as allowed in the key.
- **Speed:** 2B 33.5–61.4 s per brief after the first (mean 42.2 s), generation 10.5–13.1 tokens/s. 4B 62.8–93.7 s (mean 78.0 s), 5.3 tokens/s. The first brief includes the model load (2B 24.3 s, 4B 53.5 s).
- **Revision isolation:** all 12 checks pass for both models.

## Pipeline cases

| Case | Expected | Result (both models) | 2B s | 4B s |
|---|---|---|---:|---:|
| `BriefA_R1` | Feasible plan, 3 reports | **feasible**: move Staging→Alpha, observe Alpha, move Alpha→Staging | 57 | 90 |
| `BriefAB_R1` | Blocked: terrain missing | **blocked**, "Missing required field terrain" | 52 | 80 |
| `BriefAB_R2` | Blocked: two deadlines | **blocked**, conflicting 12:00 and 12:30 UTC deadlines | 62 | 102 |
| `BriefAB_R3`, failure injected at `generate` | Stops at `generate` | stopped with `Injected failure in generate` | 53 | 86 |
| `BriefAB_R3` again, same thread | Resumes at `generate`, feasible | resumed at `generate`, **feasible**, 5 steps through Alpha and Bravo | 8 | 8 |
| `BriefA_R1` again, same thread | Returns the completed state | "already completed" | 5 | 4 |
| `BriefA_R1` again, new thread | Reuses every record | reused upload, index, extract, derivation, generate | 4 | 5 |

**No duplicate records:** the staging graphs held 228 / 226 / 255 / 226 triples after the injected failure, 228 / 226 / 255 / **237** after the resume (its intake report), and the same after both re-runs, for both models. Feasible drafts passed candidate structure, readiness and plan validation; the completion deadline stays unresolved (no durations are modelled), as documented.

## RAG/KG matched pair

Run exactly as before. **All 48 answers are identical, word for word, to the earlier runs** (2026-12-01 and 2026-12-08 03:00 UTC): cold 8 of 8, warm 8 of 8 and pinned 8 of 8 for each model, with identical prompts. KG retrieval returned the expected rows in every live KG answer. So the scores apply unchanged:

| Model | Correctness | Evidence | Abstention | Pinned correctness | KG retrieval | RAG retrieval of the rule |
|---|---:|---:|---:|---:|---:|---:|
| 2B | 5 of 24 | 2 of 16 | 3 of 8 | 8 of 24 | 4 of 4 | 1 of 2 |
| 4B | 10 of 24 | 2 of 16 | 7 of 8 | 11 of 24 | 4 of 4 | 1 of 2 |

Per-answer scoring notes are in [NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen2B-RAG-KG-Benchmark-NoPenalty.md) and [NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md](NPU-Qwen4B-RAG-KG-Benchmark-NoPenalty.md).

**Time per answer (end to end, seconds):**

| Candidate | Arm | 2B cold | 4B cold | 2B warm | 4B warm | 2B pinned | 4B pinned |
|---|---|---:|---:|---:|---:|---:|---:|
| AlphaBravo_V2 | llm | 13.3 (3.4 load) | 75.6 (52.4 load) | 10.0 | 34.4 | 9.9 | 23.5 |
| AlphaBravo_V2 | rag | 21.3 | 57.2 | 21.2 | 56.0 | 12.6 | 42.3 |
| AlphaBravo_V2 | kg | 14.3 | 40.7 | 14.2 | 36.1 | 14.1 | 36.0 |
| AlphaBravo_V2 | both | 25.6 | 71.1 | 25.9 | 67.4 | 18.3 | 46.4 |
| Alpha_V1 | llm | 8.0 | 24.9 | 8.0 | 23.5 | 8.0 | 23.8 |
| Alpha_V1 | rag | 30.0 | 64.5 | 29.9 | 57.7 | 11.1 | 40.1 |
| Alpha_V1 | kg | 13.9 | 38.8 | 13.8 | 36.7 | 13.7 | 36.0 |
| Alpha_V1 | both | 28.0 | 77.8 | 28.0 | 72.7 | 16.0 | 49.7 |
| **Whole run** | | **2 min 48 s** | **7 min 46 s** | | | | |

- **Generation:** 2B 12.3–13.3 tokens/s, 4B 4.5–6.1 tokens/s.
- **Prompt reading:** 2B 148–155 tokens/s, 4B 51–58 tokens/s.
- These match the earlier run within a few percent, despite the big cores running 2% slower (see [Setup notes](#setup-notes)).

## Power measurement (PMS board)

**How it was measured.** The LTC2945 on the PMS board measures the board's 12 V input: its voltage (25 mV steps) and the voltage across a sense resistor in the supply line (25 µV steps). `power_log.py` reads both about 10 times a second (read-only) and writes the one-second averages of voltage, current (sense voltage ÷ 10 mΩ) and power (average of voltage × current per reading). The raw sense voltage and the resistor value are saved in the same rows. Energy for a stage is its average power × its length. "Above idle" subtracts the idle power measured just before the session's brief phase (server up, model not loaded): **3.56 W** before the 2B session and **2.84 W** before the 4B session.

**This is whole-board power at the 12 V input,** including the fan, the board's regulators, the desktop session and Fuseki. It is not the NPU alone.

### Summary per stage

| Stage | 2B avg W | 2B peak W | 2B avg A | 4B avg W | 4B peak W | 4B avg A |
|---|---:|---:|---:|---:|---:|---:|
| Idle, model not loaded | 4.02 | 5.62 | 0.335 | 2.87 | 3.34 | 0.239 |
| Idle, server up (before brief phase) | 3.56 | 5.93 | 0.297 | 2.84 | 2.98 | 0.236 |
| Brief extraction (9 briefs) | 7.30 | 9.71 | 0.609 | 7.69 | 10.24 | 0.641 |
| Revision isolation | 7.41 | **10.42** | 0.617 | 7.89 | 10.23 | 0.658 |
| Pipeline cases with a model call | 6.80–7.02 | 9.79 | 0.57–0.59 | 7.33–7.47 | 9.89 | 0.61–0.62 |
| Pipeline resume and re-runs (no model call) | 4.12–4.72 | 5.91 | 0.34–0.39 | 4.00–4.53 | 5.07 | 0.33–0.38 |
| Idle, RAG/KG server up | 2.86 | 3.16 | 0.238 | 2.91 | 3.46 | 0.242 |
| RAG/KG cold (8 answers) | 7.89 | 9.83 | 0.658 | 8.04* | 10.09 | 0.671 |
| Warm llm | 6.64 | 9.18 | 0.553 | 7.25 | 9.82 | 0.604 |
| Warm rag | 7.55 | 9.80 | 0.630 | 8.18 | 9.77 | 0.682 |
| Warm kg | 7.04 | 9.77 | 0.587 | 7.72 | 9.78 | 0.643 |
| Warm both | 7.85 | 9.82 | 0.655 | **8.31** | 9.88 | 0.693 |
| Pinned (8 answers) | 7.97 | 9.83 | 0.665 | 8.13 | 9.91 | 0.678 |
| Idle after, model loaded | 3.04 | 4.64 | 0.253 | 3.26 | 5.40 | 0.271 |
| Server stopped | 2.90 | 3.56 | 0.241 | 6.05† | 9.22 | 0.505 |

\* 90% of seconds measured (see [Measurement quality](#measurement-quality)).
† Not from the benchmark: a desktop CPU spike to 90% at 22:25:31–49 UTC, when VS Code closed and restarted after the tests had finished.

### Energy per task

| Task | 2B total Wh | 2B above idle Wh | 4B total Wh | 4B above idle Wh |
|---|---:|---:|---:|---:|
| Brief extraction, per brief (average of 9) | 0.096 | 0.049 | 0.182 | 0.115 |
| Revision isolation (whole test) | 0.288 | 0.150 | 0.502 | 0.321 |
| Pipeline `A_R1` (feasible, 3 reports) | 0.109 | 0.052 | 0.183 | 0.112 |
| Pipeline `AB_R1` (blocked) | 0.098 | 0.047 | 0.163 | 0.100 |
| Pipeline `AB_R2` (blocked) | 0.120 | 0.059 | 0.212 | 0.131 |
| Pipeline `AB_R3` up to the injected failure | 0.103 | 0.051 | 0.179 | 0.111 |
| Pipeline `AB_R3` resume | 0.011 | 0.003 | 0.010 | 0.004 |
| Pipeline re-runs (each) | 0.005–0.006 | < 0.001 | 0.005–0.006 | 0.002 |
| RAG/KG answer, cold run (average of 8) | 0.046 | 0.025 | 0.130* | 0.084* |
| RAG/KG answer, warm llm (no evidence) | 0.029 | 0.013 | 0.076 | 0.046 |
| RAG/KG answer, warm kg (graph rows) | 0.039 | 0.019 | 0.092 | 0.058 |
| RAG/KG answer, warm rag (documents) | 0.068 | 0.036 | 0.145 | 0.095 |
| RAG/KG answer, warm both | 0.074 | 0.041 | 0.178 | 0.117 |
| RAG/KG answer, pinned (average of 8) | 0.032 | 0.018 | 0.088 | 0.057 |

\* Estimated from 90% of seconds; the missing seconds include the model load at the start of the run.

### What the measurements show

- **Power depends little on the model; time decides energy.** While working, the board draws about 7–8 W with either model; the 4B model averages 0.3–0.5 W more. Because the 4B model takes about twice as long (2.5–3× for RAG/KG answers), it uses about **twice the energy per brief and 2–3× the energy per RAG/KG answer.**
- **Energy grows with the evidence the model reads.** Warm answers: no evidence 0.029 Wh, graph rows 0.039 Wh, documents 0.068 Wh, both 0.074 Wh (2B). Longer prompts mean more reading time at the same power.
- **A brief costs about two RAG/KG answers** (2B: 0.096 Wh against 0.046 Wh), because the extractor writes 340–560 tokens against about 100 per answer.
- **Checkpoint and reuse save almost all the energy:** a resume or re-run costs 0.005–0.011 Wh, about a tenth of a full run, because it makes no model call.
- **Keeping the model loaded costs little:** idle with the model loaded was 3.0–3.3 W, against 2.8–2.9 W with no model (about 0.2–0.4 W).
- **Peak power is about 10 W (0.85 A at 12 V).** That is below the PMS design's 0.96 A worst-case continuous figure and well below its 2.5 A overcurrent setting.
- **Idle power varies by about a watt** (2.8–4.0 W) with desktop activity and the fan. The "above idle" figures therefore carry about ±0.001 Wh per 4 s of task time; the total figures do not depend on the baseline.

### Voltage

| | 2B session | 4B session (valid rows) |
|---|---:|---:|
| Range, whole session | 11.975–12.025 V | 11.975–12.025 V (one 12.140 V reading) |
| Average while idle | 12.015–12.023 V | 12.020–12.023 V |
| Average while the model works | 11.990–11.999 V | 11.991–11.997 V |
| Largest drop under load | 50 mV (0.4%) | 50 mV (0.4%) |

The supply holds 12.0 V under every load in this test. The 25 mV resolution means the voltage readings are only good to about ±0.2%.

### Measurement quality

| | 2B session | 4B session |
|---|---:|---:|
| Seconds logged | 1,642 | 2,925 |
| Seconds with 8–10 good readings and a plausible voltage | 1,642 (100%) | 2,813 (96%) |
| Seconds with no or partial readings (I2C errors) | 0 | 99 |
| Seconds with impossible voltages (8.5–57 V) | 0 | 13 |

- **One 100-second outage, 22:03:05–22:04:46 UTC:** reads failed or returned garbage voltages (9.2, 42 and 57 V). It covered the end of the idle before the 4B RAG/KG run (54% of that stage measured) and the first seconds of the 4B cold RAG/KG run (90% measured).
- **Short bursts of garbage voltages, 22:16–22:24 UTC** (13 seconds, during the 4B warm and pinned runs), with complete reads.
- **Probable cause: a marginal I2C connection** (a loose jumper, long wires or weak pull-ups), not the supply. The voltage was steady at 12.0 V in all surrounding seconds, and the 2B session ran 27 minutes without a single bad reading. Bad seconds were left out of every figure; a corrupted sense reading that still looks plausible cannot be detected, which is a small residual risk for the 4B session.
- **The sense resistor value is assumed (10 mΩ).** If the real value differs, multiply every current, power and energy figure by 0.010 / R (ohms); the voltages are unaffected.

## Temperature and activity

| | 2B | 4B |
|---|---:|---:|
| SoC peak | 61.9 °C | 61.9 °C |
| NPU peak | 60.1 °C | 60.1 °C |
| Hottest big CPU core | 63.8 °C | 64.7 °C |
| Little cores peak | 61.9 °C | 62.8 °C |
| GPU peak | 58.2 °C | 59.2 °C |
| Model server memory | 2.40–2.45 GB | 5.13–5.29 GB |
| Board RAM peak | 6.09 GB | 8.36 GB |

Rail voltages and clocks stayed fixed for the whole session (NPU 0.8125 V at 1.0 GHz, memory 0.875 V at 2.4 GHz). CPU, NPU and memory-controller activity per stage matched the earlier run and are in the analysis files (`analysis_2b.txt`, `analysis_4b.txt`).

## V&V outcome

### Verification

| ID | Check | Result | Evidence |
|---|---|:---:|---|
| V-01 | Software versions | **Pass** | RKLLM 1.3.1, rknpu 0.9.8; app image `d2009eb9…`; repository `988dc6b`; brief prompt v4, RAG/KG prompt version 2 |
| V-02 | Expected weights | **Pass** | 2B `3185384c…`, 4B `31ebf6a0…` in every run record |
| V-03 | Run as the guides describe | **Pass** | Same scripts and settings as the earlier run |
| V-04 | Completed without errors | **Pass** | All stages exit 0 except the deliberate injected failure |
| V-05 | Truncated output | **Pass** | All 18 extractions and 48 RAG/KG answers ended with `stop` |
| V-06 | Repeatable | **Pass** | Brief scores identical to the earlier run; all 48 RAG/KG answers identical |
| V-07 | Ran on the intended processor | **Pass** | NPU interrupts during every model stage, none at idle; NPU at 1.0 GHz |
| V-08 | Power monitor read successfully | **Partial** | 2B 100% of seconds; 4B 96% (I2C dropouts, see Measurement quality) |
| V-09 | Power monitor calibration | **Open** | Sense resistor assumed 10 mΩ; to be confirmed from the PMS schematic or board |
| V-10 | Local only | **Pass** | NPU server and Fuseki on `127.0.0.1`; Hugging Face offline mode |

### Validation

| ID | Measure | Proposed target | 2B | 4B |
|---|---|---|---|---|
| BX-01 | Brief extraction, all briefs | 58 of 58 | 57 of 58 **Fail** | 58 of 58 **Pass** |
| BX-03 | Intake outcome as expected | 9 of 9 | 8 of 9 **Fail** | 9 of 9 **Pass** |
| BX-04 | Revision isolation checks | 12 of 12 | 12 of 12 **Pass** | 12 of 12 **Pass** |
| BX-05 | Pipeline cases give the expected outcome | 7 of 7 | 7 of 7 **Pass** | 7 of 7 **Pass** |
| BM-01 | RAG/KG correctness, combined arm | 6 of 6 | 2 of 6 **Fail** | 3 of 6 **Fail** |
| BM-05 | KG retrieval returns the deciding row | 4 of 4 | 4 of 4 **Pass** | 4 of 4 **Pass** |
| PW-01 | Energy per brief | Report | 0.096 Wh | 0.182 Wh |
| PW-02 | Energy per RAG/KG answer (scored run) | Report | 0.046 Wh | 0.130 Wh |
| PW-03 | Peak input power | ≤ 11.5 W (0.96 A at 12 V, design worst case) | 10.42 W **Pass** | 10.24 W **Pass** |
| PW-04 | Input voltage under load | 12 V ± 5% | 11.975–12.025 V **Pass** | 11.975–12.025 V **Pass** |
| VAL-04 | Peak model memory | ≤ 8 GB | 2.45 GB **Pass** | 5.29 GB **Pass** |
| VAL-05 | Thermal | SoC < 85 °C | 61.9 °C **Pass** | 61.9 °C **Pass** |

The BX and PW targets are proposed here; the team should confirm them. PW-03 uses the 0.96 A worst-case continuous draw from the PMS input-protection design notes.

## Setup notes

- **PMS board wiring:** SCL to header pin 13, SDA to pin 15 (I2C3, overlay `rk3588-i2c3-m1`), 3.3 V to pin 17, GND to pins 14 and 20; ALERT not connected (the logger polls). Only one LTC2945 answers (`0x6C`); nothing answers at `0x6F`, where an earlier note expected a second monitor.
- **Logger changes:** `power_log.py` now fills the `pms_bus_v`, `pms_current_a` and `pms_power_w` columns (empty in earlier runs) and adds `pms_dsense_mv`, `pms_samples` and `pms_rsense_ohm`. Earlier CSVs keep the same columns in the same order.
- **Big cores at 2.256 GHz instead of 2.304 GHz.** After the board was rebooted for the PMS wiring, the RK3588 reported 2.256 GHz as its highest big-core speed (`cpuinfo_max_freq`). The chip picks its top speed at boot from a silicon measurement that can vary slightly between boots. The clock service still locks the cores at the maximum available. Speeds matched the earlier run within a few percent.
- **Same conditions as the earlier runs:** the VS Code renderer moved to the little cores during the runs, the team's Docker Ollama container idle with no model loaded, 60–120 s idle before each phase.
- **VS Code closed at about 22:25 UTC,** after the last test. The suite ran detached from the editor and completed normally; the only effect is the CPU spike in the 4B "server stopped" stage.
- **Fuseki data written by this run:** staging graphs under the namespaces `bench2b-`, `iso2b-`, `pipe2b-`, `bench4b-`, `iso4b-` and `pipe4b-` with the timestamps `20261208T210856Z` and `20261208T213636Z`, their draft graphs, and entries in the drafts index.

## Next steps

1. **Confirm the LTC2945's sense resistor** from the PMS board or its `04_Power_Sensing` sheet. If it is not 10 mΩ, rescale the power and energy figures (multiply by 0.010 / R).
2. **Make the I2C connection solid** before the next power run: short, firmly seated wires, and pull-ups of about 2.2–4.7 kΩ to 3.3 V on SDA and SCL if the PMS board does not have them. The 4B session lost 4% of its seconds to dropouts and garbage reads.
3. **Check whether the PMS board should have a second monitor** at `0x6F`, and what it would measure.
4. **Consider the 4B model for brief extraction:** it was the only NPU model to extract every brief correctly, for about 0.18 Wh and 80 s per brief, against 0.10 Wh and 42 s for the 2B model, which missed one field.
5. **Use energy per task in the model and pipeline decisions.** With power nearly the same for both models, shorter outputs and shorter prompts (fewer retrieved passages) save energy directly.

## Raw data

On the board, in `~/is2-local-ai/benchmark_results/suite_20261208T210856Z/`:

| Item | File |
|---|---|
| PMS power, voltage, current and activity logs (1 s) | `power_suite_npu2b.csv`, `power_suite_npu4b.csv` (columns `pms_bus_v`, `pms_current_a`, `pms_power_w`, `pms_dsense_mv`, `pms_samples`, `pms_rsense_ohm`) |
| Stage markers | `markers_suite_npu{2b,4b}.csv` |
| Brief extraction and isolation results | `kb-logs/brief_eval_suite_npu{2b,4b}.json`, `kb-logs/brief_isolation_suite_npu{2b,4b}.json` and console logs |
| Pipeline cases | `pipe_suite_npu{2b,4b}_*.log`, `sizes_suite_npu{2b,4b}.txt`, `kb-exports/*/` |
| RAG/KG runs | `rag_kg_suite_npu{2b,4b}_{cold,warm_llm,warm_rag,warm_kg,warm_both,pinned}.jsonl` and `.log` |
| Resource monitor logs | `resources_20261208T*.csv` and `_summary.json` |
| Fuseki CPU and memory | `fuseki_suite_npu{2b,4b}.csv` |
| Server logs | `server_suite_npu{2b,4b}_ctx{4096,8192}.log` |
| Analysis output (all tables) | `analysis_2b.txt`, `analysis_4b.txt` |
| Scripts | `../brief_suite_scripts/run_suite.sh`, `analyze_suite.py`; `../ragkg_scripts/power_log.py` |
