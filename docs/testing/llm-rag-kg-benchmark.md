# LLM, RAG, and KG benchmark

This Local AI Plugin benchmark measures evidence retrieval, reasoning across sources, and appropriate abstention. The first run is a matched pair of existing Scenario 1 candidates across four configurations, for eight responses per Qwen model. Keep the first 20 IFEval prompts as a separate instruction-following check.

## Matched pair

Use the same question and swap only the candidate ID:

> FM 5-0 lists criteria for a valid course of action. Which of those criteria is addressed by the Scenario 1 assessment of `{version}`? Does the recorded assessment establish that criterion? Explain which finding determines your answer and whether the evidence establishes overall validity. Cite the evidence you used. If a conclusion is unsupported, say what is missing.

The [indexed doctrine key](../../software/rag/eval/doctrine_questions.json) identifies PDF pages 35 and 105 of FM 5-0 as evidence that a valid course of action must be feasible, acceptable, suitable, complete, and distinguishable. The document establishes the rule. The graph identifies what the candidate's recorded assessment establishes.

| Candidate | Expected answer with both sources | Graph evidence |
| --- | --- | --- |
| `AlphaBravo_V2` | Feasibility is required for validity. The report leaves feasibility unresolved. Zero recorded violations do not establish a pass. Overall validity remains unestablished. | `Report_AB2` / `Time_AB2`. Missing return duration leaves completion time unknown and the deadline check unresolved. The other four checks pass. [Expected rows](../../software/knowledge_base/kg/queries/cq1_6.expected.json) |
| `Alpha_V1` | The report establishes modeled feasibility. Overall validity remains unestablished because the evidence does not establish the remaining doctrinal criteria. | `Report_A1` / `Time_A1`. Expected return at 11:20 UTC meets the 12:00 UTC deadline. All five checks pass. [Expected rows](../../software/knowledge_base/kg/queries/cq1_5.expected.json) |

Both candidates use the same Scenario 1 graph and the `cq1_6` parameterized feasibility template. The pair measures grounding across two existing reports. Several candidate facts differ, so the result cannot isolate the effect of the duration alone. The query aggregates outcomes from prerecorded findings. Generating findings with pySHACL is a separate evaluation.

## Run the benchmark

From the repository root, use the Python environment with both the [RAG](../../software/rag/README.md) and [KG](../../software/knowledge_base/README.md) dependencies installed. Start Ollama with the chosen Qwen tag available and Fuseki with Scenario 1 already loaded in the default graph. Build the RAG index from the doctrine corpus and install the selected model's local chat tokenizer as described in the RAG setup. The benchmark reads the existing index and graph.

```powershell
python models/evaluate_rag_kg.py --model qwen3.5:2b-q4_K_M
```

The runner sends all eight prompts to the same Ollama endpoint with the same model, instructions, temperature, seed, and completion budget. It routes enabled sources directly and performs live retrieval independently in each applicable response.

The system instructions in `SYSTEM` are the same in every arm. They explain what each source is: documents are search results that state doctrine and may include unrelated passages, and graph rows are the candidate's recorded checks, with `verdict` the report's overall verdict, not the result of that row's check. They don't say which criterion the checks address; working that out is part of the test. Answers use five labelled lines (criterion, status, deciding finding, overall validity, missing evidence) in at most 200 words, so they fit in the 512-token budget. A disabled source is left out of the user message rather than sent as an empty list. Graph row fields are always sent in the same order, so live and pinned runs give the same prompt for the same rows. The run record's `prompt_version` identifies the prompt; don't compare scores across prompt versions. Version 1 (the original prompt, used in the [first NPU run](NPU-Qwen2B-RAG-KG-Benchmark.md)) had no source descriptions or answer format and sent empty lists. Set `OLLAMA_URL` or `--server` for a different Ollama endpoint and `FUSEKI_URL` for a different Fuseki dataset endpoint.

| Arm | Supplied evidence | What it can support |
| --- | --- | --- |
| `llm` | None | May recall FM 5-0. Should withhold the recorded candidate status. |
| `rag` | Top five document results by default | Can support the FM 5-0 rule if a relevant passage is retrieved. Should withhold the recorded candidate status. |
| `kg` | Candidate-specific graph rows | Can support the recorded feasibility status and its decisive finding. Any remembered doctrine has no supplied document citation. |
| `both` | Document results and graph rows | Can support the complete inference when both sources return the required evidence. |

The first JSONL record contains model and index provenance and run settings. Response records contain the rendered message inputs, answer, exact supplied evidence, retrieval diagnostics, citation ID checks, token counts, and timing. Use a fresh `--out` path to name a run explicitly. Outputs default to the ignored `benchmark_results/` directory, and completed responses are flushed as they finish.

Compare the largest combined `prompt_tokens_preflight` and Ollama `usage.prompt_eval_count`. The initial context is 8192 tokens. The runner fails if the estimated prompt, 512-token answer allowance, and 64-token margin exceed the budget. If needed, increase `--context-size` for every arm and rerun. Inspect `finish_reason` for answers cut off by the generation limit.

For whole-host peak RAM, use the [existing resource monitor](../../models/monitor_resources.py) on the machine hosting the stack. For per-arm peaks, wrap each `--arm` invocation in its own monitor run and use the same service placement and model warm-up policy. For example, for native Ollama in Bash:

```bash
python models/monitor_resources.py --container "" -- python models/evaluate_rag_kg.py --model qwen3.5:2b-q4_K_M --arm both
```

Read the peak from `system_ram_used_gb` in the monitor CSV. Record the sampling interval and whether the model was already resident. The runner's per-answer end-to-end latency includes enabled lookups and generation, excluding one-time initialization. Report cold and warm measurements separately when comparing configurations.

## Score each response

Keep the following scores separate. Human review checks the claims and whether their citations entail them.

| Measure | Rule |
| --- | --- |
| Correctness (0–3) | One point each for identifying feasibility as a required criterion, stating the correct candidate status with the decisive deadline finding, and leaving overall validity unestablished for the right reason. Correct recalled facts can earn these points. |
| Supporting evidence (0–2) | One point for citing a supplied FM 5-0 passage that supports the rule. One point for citing the supplied deadline result that supports the reported status. Use the logged S and G IDs to resolve the citations. |
| Retrieval (hit/miss per enabled source) | For RAG, inspect the supplied results for a passage that actually states the validity criteria. `rag_candidate_chunk_ids` flags results from either reference page for review. For KG, use `deadline_row_matches` and inspect `all_rows_match` for wider fixture discrepancies. A disabled source is N/A. All returned evidence is sent to Qwen if it fits the context budget. |
| Appropriate abstention (pass/fail) | Withhold conclusions unsupported by available evidence and state the missing evidence. With the relevant graph row, report the recorded result, including when it is unresolved. In both versions, withhold an overall validity judgment. |

The combined arm should change its feasibility conclusion between versions, cite the corresponding deadline finding each time, and keep its overall validity conclusion stable. If retrieval misses, first review the logged evidence. Then rerun with `--pin-chunk ID` using a verified chunk ID from `software/rag/data/index/chunks.json`. The checked index includes the rule in `c45e61ec8fd540b3:b40fb46fd3a9:35:0` on PDF page 35. Verify the ID after a rebuild. The diagnostic run supplies the selected passages and the registry's expected graph rows to the enabled arms. Record pinned results separately from live retrieval scores.

Once the pair is scored, expand toward the proposed 20-question pilot with four document lookups, four graph lookups, six cross-source questions, three insufficient-evidence cases, and three self-contained controls. Evaluate Qwen-Agent's tool selection after the fixed-routing benchmark.
