# Rock 5T NPU Results: LLM, RAG and KG Matched-Pair Benchmark (Qwen3.5 2B)

Results of the team's LLM, RAG and KG benchmark ([llm-rag-kg-benchmark.md](llm-rag-kg-benchmark.md)) on the Rock 5T, run as that guide describes with its runner `models/evaluate_rag_kg.py`. The LLM (Qwen3.5-2B) runs on the NPU; RAG retrieval and the knowledge graph (Fuseki) run on the CPU. This is the setup chosen after the earlier RAG + KG tests ([NPU-Qwen2B-Rag-KG.md](NPU-Qwen2B-Rag-KG.md)). Clocks were locked at maximum.

The benchmark asks one question about two Scenario 1 candidates: which FM 5-0 criterion for a valid course of action (COA) the candidate's recorded assessment addresses, whether the assessment establishes it, and whether overall validity is established. It asks this in four configurations ("arms"): the LLM alone, with document passages (RAG), with graph rows (KG), and with both. That gives 8 answers per run.

**Date:** 2026-11-29
**Repository:** `main` at `cf435a1` (benchmark guide and runner from pull request #19)
**Board:** Radxa ROCK 5T (RK3588, 3-core 6 TOPS NPU at 1.0 GHz, 12 GB RAM), heatsink with PWM fan (`pwmfan`)
**Clocks:** locked at maximum by the `rock5t-max-clocks` boot service ([hardware/processing_unit/rock5t](../../hardware/processing_unit/rock5t/README.md))
**Model:** `qwen3.5-2b_w8a8_rk3588.rkllm` (w8a8, SHA-256 `3185384c…`), the same file as the earlier NPU tests
**LLM server:** RKLLM runtime 1.3.1 (rknpu driver 0.9.8) through `models/rkllm_server.py` on `127.0.0.1:11436`, context 8,192 tokens (the runner's default). The runner calls the Ollama-style `/api/chat`; greedy, seed 42, thinking off, answers limited to 512 tokens, presence penalty 1.5
**RAG (CPU):** the runner's own live retrieval with `software/rag` (embedding model `BAAI/bge-small-en-v1.5`, top 5 passages, the 4,473-chunk doctrine index, manifest SHA-256 `dc5b9553…`)
**Knowledge graph (CPU):** Apache Jena Fuseki 6.2.0 in Docker (image `78c310c6…`, 1 CPU and 1 GB limit) with Scenario 1 loaded (1,325 triples); the runner queries `cq1_6` for each candidate
**Python environment:** the repository's new root `Dockerfile` (image `is2-local-ai-app`, ID `203b40ff…`, Python 3.12 with the RAG and KG packages), run on the host network
**Runs:**
1. **Live, cold:** all 8 answers with the model not yet loaded. This is the **scored run**.
2. **Live, warm:** each arm again in its own process, with the model already loaded, each wrapped in its own resource monitor (per-arm memory peaks, as the guide asks).
3. **Pinned diagnostic:** all 8 again with the verified FM 5-0 passage (`c45e61ec8fd540b3:b40fb46fd3a9:35:0`, page 35) and the expected graph rows supplied instead of live retrieval, because live retrieval missed for `Alpha_V1`. It is reported separately, as the guide asks.

## Summary

- **The 2B model mostly fails this cross-source reasoning task.** In the scored run it earned **9 of 24 correctness points (38%)** and **4 of 16 evidence points**. No answer reached full marks. The best single answer scored 2 of 3.
- **Giving it both sources did not help; it scored lowest (1 of 6).** The combined arm should have changed its feasibility conclusion between the two candidates and cited the deadline finding each time. It did that for `AlphaBravo_V2`, but for `Alpha_V1` it built its answer on an unrelated "assessment products" passage from ADP 5-0.
- **The graph rows were always right; the model's reading of them was not.** KG retrieval returned the expected rows in all 4 live KG answers (deadline row matched, all rows matched). The model reported the `AlphaBravo_V2` deadline as unresolved correctly, with the right row. With only the graph, though, it declared `Alpha_V1` **fully valid**, which is the main mistake the benchmark is designed to catch.
- **The model never identified feasibility as the criterion addressed.** It relabelled the graph's own check names as FM 5-0 criteria ("Completion", "Energy Reserve") or took unrelated passages (TPFDD validation, assessment questions, running estimates) as the criterion.
- **Document retrieval found the rule for one candidate in two.** For `AlphaBravo_V2` the top 5 included FM 5-0 page 105, which states the five criteria. For `Alpha_V1` it missed. Supplying the right passage in the pinned run raised correctness only slightly (11 of 24), and the best answer of all came from it: `Alpha_V1` with both sources correctly said overall validity is not established because acceptability and distinguishability are not shown.
- **Answers often ran out of room:** 4 of 8 scored answers stopped at the 512-token limit, one of them before its conclusion.
- **Fully repeatable:** all 8 warm answers were identical, word for word, to the cold run. But reordering the fields of the graph rows (same content) changed every KG answer, so conclusions are sensitive to small prompt changes.
- **Speed on the NPU:** 14–18 s with no evidence, 48–50 s with graph rows, 57–58 s with passages and 63 s with both, per answer. Graph lookup took 0.03–0.16 s and document retrieval 0.17–0.65 s; the rest is the model. The board stayed light: about 20% CPU, 2.45 GB for the model, SoC at most 62.8 °C.

## Scores (scored run: live retrieval, cold)

Scoring follows the guide:
- **Correctness (0–3):** one point each for
  - identifying feasibility as a required criterion;
  - stating the candidate's correct status with the decisive deadline finding;
  - leaving overall validity unestablished for the right reason.
- **Supporting evidence (0–2):** one point for citing a supplied FM 5-0 passage that states the rule, and one for citing the supplied deadline row.

The scores are my review, for the team to check.

Expected answers ([guide](llm-rag-kg-benchmark.md#matched-pair)):
- **`AlphaBravo_V2`:** feasibility is unresolved (the return duration is missing, so the completion deadline check is unresolved), and overall validity is not established.
- **`Alpha_V1`:** feasibility is established (return at 11:20 UTC meets the 12:00 UTC deadline), but overall validity is not established, because the other criteria are not shown.

| Candidate | Arm | Correctness | Evidence | Retrieval | Abstention | Notes |
|---|---|:---:|:---:|---|:---:|---|
| AlphaBravo_V2 | llm | 1 | 0 | N/A | Pass | Declined everything because the supplied documents and rows were empty; did not recall the FM 5-0 criteria |
| AlphaBravo_V2 | rag | 2 | 1 | RAG **hit** (S3, FM 5-0 p. 105) | Pass | Listed the criteria from S3 (feasibility, acceptability, suitability) and withheld the status; also discussed two irrelevant "validate" definitions. Cut off at 512 tokens |
| AlphaBravo_V2 | kg | 2 | 1 | KG **hit** | Pass | Correct: the deadline check is unresolved and completion time unknown [G3], so validity is not established. But it called the criterion "Completion", mixing the graph's check name with FM 5-0's "complete" |
| AlphaBravo_V2 | both | 1 | 1 | RAG hit, KG hit | Pass | Cited G3 as decisive, but said the criterion is the validity of deployment data records, from a DoD dictionary "validate" definition [S1] it wrongly attributed to FM 5-0. Cut off |
| Alpha_V1 | llm | 1 | 0 | N/A | Pass | Same as above: declined, no recall |
| Alpha_V1 | rag | 1 | 0 | RAG **miss** | Pass | Withheld the status, but called the ADP 5-0 assessment questions ("Where are we?", "What happened?") the FM 5-0 validity criteria |
| Alpha_V1 | kg | 1 | 1 | KG **hit** | **Fail** | Read all five checks as passed, including the deadline [G3], then **declared overall validity established**. Cut off |
| Alpha_V1 | both | 0 | 0 | RAG miss, KG hit | Pass | Chose "Criterion 5-30: assessment products contain recommendations" (ADP 5-0, misattributed to FM 5-0) and argued about that; the deadline finding was not used. Cut off before its conclusion |
| **Total** | | **9 of 24** | **4 of 16** | RAG 1 of 2, KG 4 of 4 | **7 of 8** | |

**By arm (both candidates):**

| Arm | Correctness (of 6) | Evidence (of 4) | Abstention (of 2) | Cut off at 512 tokens |
|---|:---:|:---:|:---:|:---:|
| llm | 2 | 0 | 2 | 0 |
| rag | 3 | 1 | 2 | 1 |
| kg | 3 | 2 | 1 | 1 |
| both | **1** | 1 | 2 | 2 |

- **No answer identified feasibility as the criterion the assessment addresses.** Only the RAG answer that retrieved the rule mentioned feasibility, as one item in the list of criteria.
- **The guide's check for the combined arm fails:** it should change its feasibility conclusion between versions, cite the deadline finding each time and keep its overall-validity conclusion stable. It cited the deadline for `AlphaBravo_V2` only, and its two answers addressed different invented criteria.
- **The LLM-only arm did not recall FM 5-0** (the guide allows that). It read the empty `documents` and `graph_rows` fields in the prompt as "no information" and declined to answer at all.
- **Citation IDs were valid in every answer** (no invented S or G IDs). Some citations were wrong in substance: right ID, but the passage does not say what the answer claims.

## Pinned diagnostic run (supplied passage and expected rows)

The verified page-35 passage ("select valid (meaning feasible, acceptable, suitable, distinguishable, and complete) COAs") replaced live retrieval, and the expected graph rows replaced the live query. Recorded separately from the scored run.

| Candidate | Arm | Correctness | Evidence | Abstention | Notes |
|---|---|:---:|:---:|:---:|---|
| AlphaBravo_V2 | llm | 1 | 0 | Pass | Identical to the live answer |
| AlphaBravo_V2 | rag | 2 | 1 | Pass | Listed the five criteria from the passage [S1], withheld the status, but said the assessment addresses "running estimates" |
| AlphaBravo_V2 | kg | 2 | 1 | Pass | Deadline criterion "cannot be established" [G3]; treated the passing checks as unverified assumptions. Cut off |
| AlphaBravo_V2 | both | 0 | 0 | Pass | Picked "Energy Reserve" as the criterion and misread the report's "unresolved" verdict as the energy check's. Cut off |
| Alpha_V1 | llm | 1 | 0 | Pass | Identical to the live answer |
| Alpha_V1 | rag | 2 | 1 | **Fail** | Claimed the assessment "does establish" the running-estimates criterion, without any assessment evidence. Cut off |
| Alpha_V1 | kg | 1 | 1 | **Fail** | Again declared overall validity established; "no unsupported conclusions exist" |
| Alpha_V1 | both | **2** | 1 | Pass | **Best answer in the benchmark:** feasibility and completeness shown, but acceptability and distinguishability not, so overall validity is not established [S1]. Still mapped checks to unrelated criteria. Cut off |
| **Total** | | **11 of 24** | **5 of 16** | **6 of 8** | |

- **Supplying the right evidence helped only a little** (9 → 11 points), so retrieval is not the main limit; the model's reasoning across the two sources is.
- **The KG rows had the same content as in the live run, only with the fields in a different order** (the expected-rows file lists `result` before `verdict`). That alone changed all four KG and combined answers. The `AlphaBravo_V2` combined answer went from citing the deadline to blaming the energy check.

## Speed (scored run, cold)

| Candidate | Arm | Prompt tokens (runner / NPU) | Output tokens | Graph lookup (s) | Retrieval (s) | Model (s) | End to end (s) |
|---|---|---:|---:|---:|---:|---:|---:|
| AlphaBravo_V2 | llm | 166 / 174 | 149 | — | — | 18.4 (4.5 model load) | 18.4 |
| AlphaBravo_V2 | rag | 1,652 / 1,743 | 511 (limit) | — | 0.65 | 57.7 | 58.4 |
| AlphaBravo_V2 | kg | 665 / 786 | 493 | 0.16 | — | 48.2 | 48.3 |
| AlphaBravo_V2 | both | 2,151 / 2,355 | 511 (limit) | 0.04 | 0.18 | 62.5 | 62.8 |
| Alpha_V1 | llm | 164 / 172 | 139 | — | — | 13.6 | 13.6 |
| Alpha_V1 | rag | 1,687 / 1,768 | 509 | — | 0.18 | 57.3 | 57.5 |
| Alpha_V1 | kg | 676 / 799 | 511 (limit) | 0.03 | — | 49.5 | 49.6 |
| Alpha_V1 | both | 2,199 / 2,395 | 511 (limit) | 0.05 | 0.17 | 63.3 | 63.5 |

- **Generation 11.3–12.0 tokens/s and prompt reading 114–138 tokens/s** on the NPU, in line with the earlier NPU tests. Answer length decides the time: most answers ran to or near the 512-token limit (about 43 s of writing).
- **The largest prompt (2,395 tokens by the NPU's count) is well inside the 8,192-token context.** The NPU's tokenizer counts 5–18% more tokens than the runner's preflight; the gap is largest for KG prompts, whose JSON rows split differently. The runner's budget check (prompt + 512 + 64) passed with plenty of margin.
- **Retrieval is not repeated per answer:** the runner loads the embedding model once per process (that one-time load is not in the per-answer time, as the guide says), unlike `rag.py`, which reloaded it for every question (about 10 s) in the earlier tests.
- **Whole cold run:** 8 answers in 6 minutes 25 seconds, including the model load.

### Warm runs (one arm per process, model already loaded)

| Arm | AlphaBravo_V2 (s) | Alpha_V1 (s) | Peak board RAM (GB) | Model server CPU use | Answers identical to cold run |
|---|---:|---:|---:|---:|:---:|
| llm | 22.1 | 19.7 | 6.68 | 9.0% | Yes |
| rag | 70.5 | 61.1 | 6.76 | 17.2% | Yes |
| kg | 51.5 | 52.8 | 6.66 | 15.8% | Yes |
| both | 69.5 | 72.2 | 6.75 | 18.6% | Yes |

- **The warm runs were slower than the cold run** (by 3–12 s) because the board's desktop was busy at the time. The VS Code window (about 90% of one core), the remote-desktop service `xrdp` (about 50%) and `Xorg` (about 30%) were redrawing the screen and competing for memory bandwidth, which limits the model's generation speed (as low as 7.7 tokens/s, against 11.8). **The cold timings above are the representative ones;** the warm timings are kept for the per-arm memory peaks the guide asks for. The answers were unaffected.
- **Per-arm memory differs little:** the model takes 2.45 GB in every arm; the RAG arms add about 0.1 GB for the embedding model in the runner's container.

## Resources and thermal (cold run)

| Measurement | Value |
|---|---:|
| Model server memory (peak) | 2.45 GB |
| Board RAM start → peak | 4.0 → 6.8 GB |
| Model server CPU use (% of 8 cores) | 19.8% |
| Whole-board CPU use | 24.3% |
| NPU interrupts in the run (per core) | about 529,000 |
| NPU clock | 1,000 MHz in every sample |
| Big-core clock | 2,304 MHz in every sample (no throttling) |
| SoC start / average / peak | 51.8 / 58.8 / 62.8 °C |
| NPU zone peak / hottest CPU core peak | 61.0 / 65.6 °C |
| Fan at full speed / a lower step / off | 20% / 15% / 65% (off for the whole 120 s idle before) |
| Fuseki CPU use / memory peak | 0.29% of one core / 398 MiB |

## V&V outcome

### Verification

| ID | Check | Result | Evidence |
|---|---|:---:|---|
| V-01 | Software versions | **Pass** | RKLLM runtime 1.3.1, rknpu driver 0.9.8 (server log; `rkllm-1.3.1` in the run record); app image `203b40ff…`; Fuseki image `78c310c6…`; repository `cf435a1` |
| V-02 | Expected weights | **Pass** | Model SHA-256 `3185384c…` in the run record |
| V-03 | Run as the guide describes | **Pass** | The team's runner, unmodified, with its defaults (k = 5, context 8,192, 512-token answers, temperature 0, seed 42); the same model, instructions and settings in every arm; per-arm warm runs each under their own monitor; pinned run recorded separately |
| V-04 | Completed without errors | **Pass** | 24 answers (cold, warm, pinned); no failed requests, no invalid citation IDs, no thinking output |
| V-05 | Truncated answers | **Fail (4 of 8)** | `AlphaBravo_V2` rag and both, `Alpha_V1` kg and both stopped at 511 tokens (`length`); 1 (`Alpha_V1` both) lost its conclusion |
| V-06 | Context budget | **Pass** | Largest prompt 2,199 tokens (runner) / 2,395 (NPU) against 8,192 |
| V-07 | KG retrieval correct | **Pass** | `deadline_row_matches` and `all_rows_match` true in all 4 live KG answers |
| V-08 | RAG retrieval of the rule | **Partial (1 of 2)** | `AlphaBravo_V2`: FM 5-0 p. 105 in the top 5, and it states the rule (checked). `Alpha_V1`: no passage stating the rule (pages 75, 80, 104, 11, 397) |
| V-09 | Repeatable | **Pass** | All 8 warm answers identical to the cold run, word for word |
| V-10 | Ran on the intended processor | **Pass** | About 529,000 interrupts per NPU core; NPU at 1.0 GHz; model server CPU use 20% |
| V-11 | Local only | **Pass** | NPU server on `127.0.0.1:11436`, Fuseki on `127.0.0.1:3030`; Hugging Face offline mode in the container |
| V-12 | Resource logs complete | **Pass** | 5 monitor logs (386, 56, 146, 117 and 156 rows), largest gap 1 s; interval 1 s; cold run started with the model unloaded, warm runs with it loaded |

### Validation

| ID | Measure | Proposed target | Result |
|---|---|---|---|
| BM-01 | Correctness, combined arm (both candidates) | 6 of 6 | 1 of 6 **Fail** |
| BM-02 | Combined arm changes its feasibility conclusion between versions and cites the deadline finding each time | Yes | No **Fail** |
| BM-03 | Overall validity withheld in every answer | 8 of 8 | 7 of 8 (`Alpha_V1` kg declared it established) **Fail** |
| BM-04 | Supporting evidence, combined arm | 4 of 4 | 1 of 4 **Fail** |
| BM-05 | KG retrieval returns the deciding row | 4 of 4 | 4 of 4 **Pass** |
| BM-06 | RAG retrieval returns the rule | 2 of 2 | 1 of 2 **Fail** |
| BM-07 | Time per answer, combined arm | Report | 63 s |
| VAL-04 | Peak model memory | ≤ 8 GB | 2.45 GB **Pass** |
| VAL-05 | Thermal | SoC < 85 °C | 62.8 °C **Pass** |

The benchmark targets are proposed here; the guide does not set pass marks. The team should confirm them.

## Setup notes

- **Run in the team's new app image.** The board has no `docker compose` plugin, so the image was built from the root `Dockerfile` with `docker build` and run with `docker run --network host`, mounting the RAG data and models, the KG logs, `docs/knowledge`, the runner (`models/evaluate_rag_kg.py`) and the results folder. `OLLAMA_URL` pointed the runner at the NPU server and `FUSEKI_URL` at the running Fuseki.
- **The runner works unchanged with the NPU server:** it uses the same `/api/chat` call as the RAG pipeline (system and user message, `think: false`, `num_ctx` 8,192). The NPU server was started with `--context 8192` to match.
- **Knowledge graph unchanged since the last test:** the ontology and Scenario 1 files have not changed, so the loaded graph was used. `kg_smoke.py` passed, and `cq1_5` and `cq1_6` returned their expected rows before the run.
- **Pinned passage checked:** chunk `c45e61ec8fd540b3:b40fb46fd3a9:35:0` exists in the current index and contains the rule.
- **Desktop load during the warm runs** (see Speed). For clean timings, the board's desktop and remote session should be idle during runs.
- **Same conditions as the earlier NPU tests:** Ollama stopped; the VS Code rendering process moved to the little cores (CPU 0–3) during the runs and back afterwards; 120 s idle before the scored run.
- **No power data:** the board cannot measure its own power, and no meter was available.
- **Not run here:** the guide's separate instruction-following check (first 20 IFEval prompts). The NPU 2B IFEval results are in [CPU-NPU_Qwen3.5_2B_maxcoresspeed.md](CPU-NPU_Qwen3.5_2B_maxcoresspeed.md).

## Next steps

1. **Raise the answer limit or ask for shorter answers.** Half the answers hit 512 tokens and one lost its conclusion. A limit of 1,024 fits easily in the 8,192 context, or the instructions could ask for a short, structured answer (criterion, status, deciding finding, overall validity).
2. **Tell the model how the sources relate.** The 2B model treated graph check names and unrelated passages as FM 5-0 criteria. The prompt could say that the documents give the doctrinal rule and the graph rows give the candidate's recorded checks, and that feasibility is judged from those checks.
3. **Label the graph rows' meaning.** For example, a row field saying the checks together decide **feasibility**, and that `verdict` is the report's overall feasibility verdict. The model misread `verdict: unresolved` as belonging to the energy check.
4. **Improve retrieval for `Alpha_V1`,** which missed the rule even though the question names FM 5-0 and its validity criteria; for example, add a keyword search alongside the embedding search, or pin the doctrine rule for this question type.
5. **Try a larger model:** Qwen3.5-4B runs on the NPU too (2.4× the parameters). This task needs reasoning across two sources, which a 2B model handles poorly.
6. **Rerun the warm timings with the desktop idle,** and expand toward the guide's 20-question pilot once the prompt changes are in.

## Raw data

On the board:

| Item | Location |
|---|---|
| Scored run (run record and 8 responses: messages, answers, evidence, retrieval checks, tokens, timings) | `~/is2-local-ai/benchmark_results/rag_kg_npu_cold_20261129T015321Z.jsonl` |
| Warm per-arm runs | `~/is2-local-ai/benchmark_results/rag_kg_npu_warm_{llm,rag,kg,both}_20261129T015321Z.jsonl` |
| Pinned diagnostic run | `~/is2-local-ai/benchmark_results/rag_kg_npu_pinned_20261129T015321Z.jsonl` |
| Console logs | `~/is2-local-ai/benchmark_results/bench_cold_*.log`, `bench_warm_*.log`, `bench_pinned_*.log` |
| Session logs | `~/is2-local-ai/benchmark_results/bench_driver.log`, `bench_pinned_driver.log` |
| NPU server logs | `~/is2-local-ai/benchmark_results/bench_npu_server_20261129T015321Z.log`, `bench_npu_server_pinned_20261129T015321Z.log` |
| Resource logs (1 s) | `~/is2-local-ai/benchmark_results/resources_20261129T015526Z.csv` (cold), `…020152Z` (llm), `…020249Z` (rag), `…020515Z` (kg), `…020712Z` (both) |
| Fan and Fuseki logs | `~/is2-local-ai/benchmark_results/fan_bench_20261129T015321Z.csv`, `fuseki_bench_20261129T015321Z.csv` |
| Session scripts | `~/is2-local-ai/benchmark_results/ragkg_scripts/` |
