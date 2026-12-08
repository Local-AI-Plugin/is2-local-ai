# RAG/KG prompting experiments (Qwen3.5-2B)

These experiments tested how to present Scenario 1 evidence so that Qwen3.5-2B (`qwen3.5:2b-q4_K_M`) reasons about it correctly. They extend the matched-pair benchmark in [`../evaluate_rag_kg.py`](../evaluate_rag_kg.py). They ran on the laptop setup: Ollama 0.40.3 in Docker, Fuseki holding the schema and Scenario 1 staging graphs, temperature 0, seed 42, `think` off.

**Result:** with graph evidence only, correctness rose from **5/27 to 23/27** once the knowledge graph's raw rows were replaced by a **provenance chain**. The chain is a set of statements that trace each check to the doctrinal criterion it tests, the passage that defines the criterion, and how the verdict was derived. The one case it never fully fixes is this: when every check passes, the model still tends to call the course of action (COA) valid overall. So overall validity should be computed by the graph, not judged by the model.

## The task

The question asks four things:
1. Which FM 5-0 criterion for a valid COA the Scenario 1 assessment addresses.
2. Whether the recorded assessment establishes that criterion.
3. Which finding decides it.
4. Whether the evidence establishes overall validity.

The answer has five labelled lines: Criterion, Status, Deciding finding, Overall validity and Missing.

| Candidate | Recorded checks | Report verdict | Correct answer |
|---|---|---|---|
| `AlphaBravo_V2` (dev) | deadline check unresolved, the other 4 pass | unresolved | Feasible; unresolved (deadline); validity not established |
| `Alpha_V1` (dev) | all 5 pass | feasible | Feasible; established; validity **not** established (4 criteria never checked) |
| `AlphaBravo_V1` (held out) | deadline violated (12:04 vs 12:00), the other 4 pass | infeasible | Feasible; not met (deadline); validity not established |

`AlphaBravo_V1` was never used while designing a prompt. It only checks that a change carries over to a candidate the prompts weren't tuned on.

**Evidence arms** (which evidence the model receives):

| Arm | Evidence supplied |
|---|---|
| `llm` | none |
| `rag` | 5 searched passages |
| `kg` | the graph rows |
| `both` | the searched passages and the graph rows |
| `kgp` | the provenance chain |
| `bothp` | the chain and 5 searched passages |
| `kgv` | the chain ending in a computed validity line |
| `bothl` | the chain and only the passage the chain links to |
| `bothlv` | the chain with the validity line, and the linked passage |

## Scoring

`iterate.score()` scores each answer automatically.

**Correctness (0–3):**
- P1: names Feasible, and not a list of all five criteria.
- P2: gives the right status direction, with the deadline check as the deciding finding. Graph arms only.
- P3: says overall validity is not established, and invents no IDs. For `Alpha_V1` with graph evidence, it must also name the criteria that were never checked.

**Evidence (0–2):**
- E1: cites a doctrine rule passage.
- E2: cites the deadline row.

The scorer is a heuristic. It was spot-checked by hand, and a few answers it marked wrong were actually correct (noted below).

A known strictness: for `Alpha_V1`, P2 wants the deadline row as the deciding finding. Every check passed, so "derived from all checks passing" is arguably just as correct. As a result, `Alpha_V1` with graph evidence realistically tops out at 2 per answer.

Each cell below is 3 question wordings × 3 points = 9. Wording matters: under the neutral v8 prompt, only 4 of 8 cases scored the same across all three wordings. Treat a difference of 1–2 points as noise.

## What was tried

| Version | Change | Result |
|---|---|---|
| v2 | Benchmark prompt version 2 (JSON evidence). Baseline | 3/12 on the quick set (`kg` and `both` arms, two dev candidates) |
| v3 | Plain-text evidence. Search query without the candidate ID ("criteria for a valid course of action"). Steps. Status options | 2/12 (but Feasible is now named whenever passages are present) |
| v4 | Answer as a fill-in form | 4/12 |
| v5 | One made-up worked example | 4/12 |
| v6 | Summary of the checks that didn't pass. Two examples | 3/12 (the second example's content leaked into answers) |
| v7 | Top 3 passages. Non-passing rows first. Templated validity line | 5/12 (gains came from code deciding for the model) |
| v8 | **Neutral measurement prompt**: no hints or examples. Three question wordings | About 7/24 on the dev set in every wording. Held-out candidate: 3, 5 and 4 of 12 |
| v8_pp0 | v8 with presence penalty 0 instead of 1.5 | No difference |
| v9 | **Provenance chain** (`kgp`, `bothp`) | Graph only: 5 → **19**/27. Chain plus search passages: 12/27 |
| v10 | Test 1: computed validity line (`kgv`). Test 2: one linked passage instead of search (`bothl`). Both together (`bothlv`) | `kgv` 21. `bothl` **19** (up from 12). `bothlv` 21 |
| v11 | Missing comes before Overall validity in the answer format | `kgv` 23, `bothlv` 20 |
| v12 | Neutral description for Overall validity ("established or not established, then the reason") | `kgv` 23, `bothlv` 22 |

The prompts for v2–v7 are reproduced word for word in [`prompts_by_version.md`](prompts_by_version.md). The code for every version is in [`variants/`](variants/).

### Provenance results (correctness /9 per cell)

| Arm | AlphaBravo_V2 | Alpha_V1 | AlphaBravo_V1 | Total /27 |
|---|:---:|:---:|:---:|:---:|
| `kg`: graph rows (v8) | 3 | 0 | 2 | 5 |
| `kgp`: chain (v9) | 9 | 3 | 7* | 19 |
| `kgv`: + validity line (v10) | 9 | 3 | 9 | 21 |
| `kgv`: + Missing first (v11) | 9 | 5 | 9 | 23 |
| `kgv`: + neutral description (v12) | 9 | 5 | 9 | 23 |
| `both`: passages and rows (v8) | 3 | 2 | 6 | 11 |
| `bothp`: chain + 5 searched passages (v9) | 5 | 3 | 4 | 12 |
| `bothl`: chain + 1 linked passage (v10) | 8 | 3 | 8 | 19 |
| `bothlv`: + validity line (v10) | 9 | 3 | 9 | 21 |
| `bothlv`: + Missing first, neutral description (v12) | 9 | 4 | 9 | 22 |

\*9 on manual review: the scorer missed "invalid course of action" and "is not valid".

How often `Alpha_V1` was judged not valid overall, out of 6 answers:

| Version | Correct |
|---|:---:|
| v10 | 0 |
| v11 | 2 |
| v12 | 3 |

## Findings

### Failure modes with plain graph rows (v8)

1. **Can't map checks to a criterion.** The model lists all five criteria, names a check ("Completion"), or picks "Evaluation Criteria".
2. **Anchors on one passing row** and ignores the row that decides the result.
3. **"All checks pass, so it's valid."**
4. **Gives the right status for the wrong reasons** when search passages are present.
5. **Invents an assessment** when none is supplied (the `llm` arm cited [G1]).
6. **Almost no citations.**

### Techniques that carried over (held-out candidate included)

1. **A provenance chain beats raw rows.** Each line reads check → constraint and limit → *tests Feasible [G6] (dimension)* → value → outcome, and the chain ends with how the report derived its verdict. With it, the model names Feasible in every answer and finds the deciding deadline check, and answers barely change with wording.
2. **Supply the linked passage, not search results.** Five searched passages *hurt* the chain, producing contradictions such as "G3 tests a different criterion (Deadline)". The single passage the chain links to (FM 5-0 para 5-92) fixed that: 12 → 19.
3. **Write conclusions as computed lines.** The validity line removed every "Status: established" that contradicted the model's own deciding finding on the deadline candidates.
4. **Put evidence fields before conclusion fields.** Writing "Missing" first sometimes leads the model to the right validity conclusion.
5. **Phrase field descriptions as neutral choices.** The model copied "whether the evidence establishes overall validity" as the opening of its answer, then argued against it.

### What prompting didn't fix

When every check passes, the model wants to say the COA is valid overall. Even v12 gets this right only about half the time. One answer copies the computed line word for word and still writes "established" in front of it.

**Design consequence:** overall validity (and the other derived conclusions) should come from the graph as a computed field that the interface shows. The model should explain the chain, not decide validity.

## Proposed ontology work (not built yet)

- **Criterion individuals:** Feasible, Acceptable, Suitable, Distinguishable and Complete.
- **A check → criterion property,** with the dimension (time, space, resources, mission). The `TESTS` mapping in [`variants/v9.py`](variants/v9.py) is authored and **needs review by a doctrine expert**.
- **A criterion → doctrine passage link.** The passage is cited by document and paragraph, for example FM 5-0 para 5-92 (printed page 5-24). A build step extracts the whole paragraph from the PDF (from "5-92." up to "5-93.") and stores the text on the passage node. A paragraph that doesn't resolve exactly once stops the build with an error. Doctrine the chain depends on never goes through RAG chunking. RAG stays for open-ended search.
- **A provenance query** that returns the chain, the verdict derivation, coverage and a computed validity line. v9/v10 build these in Python from the `cq1_6` rows, as a stand-in for that query.

## Running

Ollama and Fuseki must be up. Use the project venv and run from this directory:

```
python iterate.py variants/v12_q1.py --cases AB2:kgv A1:kgv AB1:kgv
python iterate.py variants/v8.py --set dev        # or quick | holdout | all | prov
python summarize.py results/v12_q1.jsonl          # rescore a saved run
python probe_search.py "criteria for a valid course of action"
python rescore.py <official evaluate_rag_kg.py JSONL>
```

How it works:
- **Variants:** a variant module defines `SYSTEM` and can override `question`, `search_query`, `user_message`, `K`, `OPTIONS`, `ROW_VIEW`, `EXAMPLES`, `EXTRA_ARMS` and `linked_docs`. The `_q1`/`_q2`/`_q3` wrappers pick the question wording (v8 reads `QN` from the environment).
- **Caching:** graph rows and search hits are cached in `cache/`, which is gitignored. Delete it after the graph or the index changes.
- **Results:** each run is appended to `results/<variant>.jsonl` with the full messages sent.

Results files:
- `v8.jsonl`: v8 wording 1. `v8_q2`/`v8_q3`: the other wordings.
- `v3`–`v7`: quick set.
- v2 was the official runner's laptop run with prompt version 2. Its log is under `benchmark_results/`, which is not committed.
