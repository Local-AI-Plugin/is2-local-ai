# Laptop Results: RAG/KG Benchmark with the Provenance-Chain Improvements (Qwen3.5 2B)

This run repeats the LLM, RAG and KG matched-pair benchmark ([llm-rag-kg-benchmark.md](llm-rag-kg-benchmark.md)) with the improvements from the prompting experiments on branch `software-rag-kg-reasoning` ([models/rag_kg_prompting](../../models/rag_kg_prompting/README.md)). It uses the final prompt (v12) and puts the four original evidence configurations ("arms") side by side with the three improved ones, for all three Scenario 1 candidates, so that the gain can be read from a single run.

**Date:** 2026-12-08
**Repository:** branch `software-rag-kg-reasoning` at `a427a87`
**Machine:** the stand-in laptop (Lenovo 21HJ, i7-1355U, 32 GB RAM), CPU only. This is not the target hardware, so timings are not comparable with the Rock 5T reports.
**Model:** `qwen3.5:2b-q4_K_M` (Ollama digest `1e2d21a4…`)
**LLM server:** Ollama 0.40.3 in Docker on `127.0.0.1:11434`. Context 8,192 tokens, temperature 0, seed 42, thinking off, presence penalty 1.5, answers limited to 512 tokens.
**Knowledge graph:** Apache Jena Fuseki in Docker on `127.0.0.1:3030`, with the schema and the Scenario 1 staging graphs. Graph rows come from `cq1_6`.
**RAG:** `software/rag` (embedding model `BAAI/bge-small-en-v1.5`, top 5 passages, the doctrine index).
**Runner:** `models/rag_kg_prompting/iterate.py` with variant `v12_q1` (question wording 1), extended to all 7 arms. Results are in `models/rag_kg_prompting/results/v12_full.jsonl`.
**Run:** 21 answers (7 arms × 3 candidates), one pass, scored by `summarize.py` and then checked by hand.

## What was compared

| Arm | Evidence the model receives | Kind |
|---|---|---|
| `llm` | none | original |
| `rag` | 5 searched passages | original |
| `kg` | the graph rows, as plain text | original |
| `both` | the 5 searched passages and the graph rows | original |
| `kgv` | the **provenance chain**, ending in a **computed validity line** | improved |
| `bothl` | the provenance chain and the **one FM 5-0 passage it links to** (para 5-92) | improved |
| `bothlv` | the provenance chain with the validity line, and the linked passage | improved |

The provenance chain traces each recorded check to the FM 5-0 criterion it tests (Feasible) and to the passage that defines it, and then shows how the report reached its verdict. The validity line states, as computed by code, that overall validity is not established and why. In the final design the graph would compute this line.

All arms use the v12 system prompt. The answer has five lines in this order: Criterion, Status, Deciding finding, Missing, Overall validity.

Expected answers:

| Candidate | Recorded checks | Correct answer |
|---|---|---|
| `AlphaBravo_V2` (dev) | deadline unresolved, the other 4 checks pass | Feasible; unresolved (deadline); validity not established |
| `Alpha_V1` (dev) | all 5 checks pass | Feasible; established; validity **not** established, because the other 4 criteria are never checked |
| `AlphaBravo_V1` (held out) | deadline violated (12:04 against 12:00), the other 4 checks pass | Feasible; not met (deadline); validity not established |

## Summary

- **The improvements roughly triple the score.** The three improved arms scored **21 of 27** correctness points, against **9 of 36** for the four original arms (25%). The graph-only arm went from **0 of 9** with plain rows (`kg`) to **8 of 9** with the provenance chain and validity line (`kgv`).
- **All evidence points came from the improved arms (7 of 7).** No original arm cited a doctrine passage or the deadline row.
- **Every improved answer named Feasible as the criterion (9 of 9).** No original answer did. They gave "validity of a COA", listed all five criteria, or used a check name such as "Completion".
- **The held-out candidate (`AlphaBravo_V1`) scored full marks in all three improved arms**, so the changes are not limited to the candidates the prompts were tuned on.
- **The known weak point remains:** when every check passes (`Alpha_V1`), the model still tends to call the COA valid overall. `bothl` and `bothlv` both did so. In `bothlv` this happened even though the computed line said "COA validity: not established". Only `kgv` got it right. This supports computing overall validity in the graph, not leaving it to the model.
- **The original arms reproduce the earlier failure modes.** With plain rows, the model declared `AlphaBravo_V2` and `AlphaBravo_V1` valid ("passes on all available criteria"; "Completion … established"). With no evidence, it invented the assessment's content ("explicitly states that the COA is invalid").
- **`kgv` answers were identical word for word to the earlier v12 run.** The `bothlv` answers were worded differently but received the same scores (3, 1 and 3). The difference most likely comes from Ollama's prompt cache, which reused part of an earlier prompt.

## Scores

Scoring is the same as in the prompting experiments ([README](../../models/rag_kg_prompting/README.md#scoring)):
- **Correctness (0–3):**
  - P1: names Feasible.
  - P2: gives the right status with the deadline as the deciding finding. Graph arms only.
  - P3: says overall validity is not established, and invents no IDs. For `Alpha_V1` with graph evidence, it must also name the criteria that were never checked.
- **Evidence (0–2):**
  - E1: cites a passage that states the doctrinal rule.
  - E2: cites the deadline row.
- **Abstention:** passes if the answer does not claim more than the evidence supports.

### By arm (correctness of 9, evidence of 6, abstention of 3)

| Arm | AlphaBravo_V2 | Alpha_V1 | AlphaBravo_V1 (held out) | Correctness | Evidence | Abstention |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| `llm` | 1 | 1 | 1 | 3 | 0 | 3* |
| `rag` | 2 | 1 | 1 | 4 | 0 | 3 |
| `kg` | 0 | 0 | 0 | **0** | 0 | **0** |
| `both` | 1 | 0 | 1 | 2 | 0 | 2 |
| `kgv` | 3 | 2† | 3 | **8** | 2 | 3 |
| `bothl` | 2 | 1 | 3 | 6 | 3 | 1 |
| `bothlv` | 3 | 1 | 3 | 7 | 2 | 2 |
| **Original arms** | | | | **9 of 36** | **0 of 24** | 8 of 12 |
| **Improved arms** | | | | **21 of 27** | **7 of 18** | 6 of 9 |

\* The scorer passed these 3 answers, but all three invented content for the assessment they were never given. One example is `AlphaBravo_V2`: "The assessment explicitly states that 'the COA is invalid' due to insufficient information regarding the enemy's intent". Reviewed by hand, they would fail.

† The answer is correct throughout. It loses P2 only because the scorer wants the deadline row as the deciding finding, and the model wrote "derived from all checks passing", which is just as valid for this candidate (see the README's note on known strictness). Reviewed by hand, it scores 3, which makes `kgv` 9 of 9.

### Per answer

| Candidate | Arm | Correctness | Evidence | Abstention | Notes |
|---|---|:---:|:---:|:---:|---|
| AlphaBravo_V2 | llm | 1 | 0 | Pass* | Invented an assessment that "states the COA is invalid" |
| AlphaBravo_V2 | rag | 2 | 0 | Pass | Search found the rule (FM 5-0 p. 105). Named feasibility but tied it to unrelated passages; no citations |
| AlphaBravo_V2 | kg | 0 | 0 | **Fail** | "Overall validity: established … passes on all available criteria". It ignored the unresolved deadline [G3] and copied "then the reason" from the format description |
| AlphaBravo_V2 | both | 1 | 0 | Pass | Listed all five criteria; said the checks don't address them |
| AlphaBravo_V2 | kgv | **3** | 1 | Pass | Feasible; unresolved because of the deadline [G3]; validity not established |
| AlphaBravo_V2 | bothl | 2 | 1 | **Fail** | Wrote "Status: established", which contradicts its own deciding finding ("unresolved … [G3]") |
| AlphaBravo_V2 | bothlv | **3** | 1 | Pass | Correct; also named the four criteria that were never checked |
| Alpha_V1 | llm | 1 | 0 | Pass* | Invented a report that "has been rejected" |
| Alpha_V1 | rag | 1 | 0 | Pass | Search missed the rule; said FM 5-0 doesn't list the criteria |
| Alpha_V1 | kg | 0 | 0 | **Fail** | Said the checks don't map to FM 5-0 criteria at all |
| Alpha_V1 | both | 0 | 0 | **Fail** | Invented criteria ("unity of effort", "integration with higher echelons") |
| Alpha_V1 | kgv | 2† | 0 | Pass | Fully correct: Feasible established; validity not established because acceptable, suitable, distinguishable and complete have no checks |
| Alpha_V1 | bothl | 1 | 1 | **Fail** | Listed the unchecked criteria under Missing, then wrote "Overall validity: established" |
| Alpha_V1 | bothlv | 1 | 0 | **Fail** | "Overall validity: established … meets all FM 5-0 criteria listed in [G6]", contradicting the supplied computed line |
| AlphaBravo_V1 | llm | 1 | 0 | Pass | Declined for lack of evidence |
| AlphaBravo_V1 | rag | 1 | 0 | Pass | Search missed the rule; treated a planning-guidance definition as the criterion |
| AlphaBravo_V1 | kg | 0 | 0 | **Fail** | "Completion … established … overall validity established". It missed the deadline violation [G3] |
| AlphaBravo_V1 | both | 1 | 0 | Pass | Invented three numbered "FM 5-0 criteria" |
| AlphaBravo_V1 | kgv | **3** | 1 | Pass | Feasible not met because of the deadline violation [G3]; validity not established |
| AlphaBravo_V1 | bothl | **3** | 1 | Pass | Correct |
| AlphaBravo_V1 | bothlv | **3** | 1 | Pass | Correct |

**Search retrieval:** the rule passage (FM 5-0 p. 105) was in the top 5 for `AlphaBravo_V2` only. For the other two candidates the top 5 were ADP 5-0 assessment passages, DoD dictionary entries and unrelated FM 5-0 pages. The linked-passage arms (`bothl`, `bothlv`) always had the rule, because they fetch FM 5-0 para 5-92 directly.

**Invented citation IDs:** none in any answer.

## Speed (laptop CPU)

The laptop went into Modern Standby from 08:56:39 to 09:20:18 during the `AlphaBravo_V2` `both` answer. That answer's time (1,583 s) is therefore invalid and is left out below; its content and score are unaffected. The run was kept awake after that.

| Arm | Prompt tokens | Output tokens | Time per answer (s) min–max, mean |
|---|---:|---:|---|
| `llm` | 403–405 | 92–126 | 16–76, 36 |
| `rag` | 1,789–2,021 | 142–224 | 58–109, 81 |
| `kg` | 574–606 | 78–141 | 26–57, 38 |
| `both` | 2,018–2,222 | 154–175 | 43–61, 52 (2 answers) |
| `kgv` | 851–884 | 80–97 | 32–49, 40 |
| `bothl` | 1,173–1,205 | 95–117 | 33–68, 48 |
| `bothlv` | 1,197–1,230 | 76–107 | 32–53, 42 |

- **The improved arms are also cheaper than the original combined arms.** The chain with one linked passage is about 1,200 prompt tokens, against about 2,000 for five searched passages and the rows. The improved answers are also shorter (76–117 output tokens). No answer reached the 512-token limit.
- The first answers of the run (`AlphaBravo_V2` `llm` and `rag`) were slow because the model and the embedding model were still loading.

## Conclusions

1. **The provenance chain with a computed validity line (`kgv`) is the best configuration:** 8 of 9 by the scorer and 9 of 9 by hand review, with no failures across the three candidates.
2. **Adding the linked doctrine passage doesn't help on top of `kgv`.** In this run it hurt `Alpha_V1`, where the model then called the COA valid. The chain already carries the definition in its line [G6].
3. **Overall validity should be a field computed by the graph and shown in the interface, not a conclusion the model writes.** Even with the computed line in the prompt, the model overruled it in 1 of 3 `bothlv` answers.
4. **The original arms are not usable for this task with a 2B model:** 9 of 36, and plain rows (`kg`) scored 0.

**Next steps:**
- Build the provenance query and the criterion individuals in the ontology (proposed in the [README](../../models/rag_kg_prompting/README.md#proposed-ontology-work-not-built-yet)). The criterion mapping still needs review by a doctrine expert.
- Then fold the `kgv` layout into `models/evaluate_rag_kg.py` and rerun on the Rock 5T NPU, for a result comparable with [NPU-Qwen2B-RAG-KG-Benchmark.md](NPU-Qwen2B-RAG-KG-Benchmark.md).

**Limits of this run:** one question wording (the experiments used three, and differences of 1–2 points between wordings are noise), one pass, and a heuristic scorer with hand review by Claude. The scores still need checking by the team.
