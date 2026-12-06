# Claude Code handoff — Scenario 1 brief extraction and draft workflow

## Objective

Starting branch: `software-inspection-planner`. First demonstrate that local Qwen3.5-2B can recover the brief-supplied assertions in `docs/knowledge/UGV_Scenario_1_Individuals.rdf` from an uploaded document and populate an initially empty mission data graph. Use the Scenario 1 individuals as the evaluation reference. The first milestone is complete when the extracted RDF can be evaluated independently of the planner. The second milestone connects verified intake to the existing draft and reporting workflow.

## Existing components to inspect

Read `software/knowledge_base/README.md`, `load_kg.py`, `kg_checks.py`, `inspection_planner.py`, and `test_inspection_planner.py` in that directory before editing. Follow the existing RAG ingestion and local inference entry points. The branch already provides schema/staging named graphs, intake and candidate checks, a planner that uses Aries, sequential plan validation, pinned draft versions, review, and an active graph. Reuse these interfaces. Qwen-Agent remains a dependency of the parent application.

## Milestone 1 — Reconstruct assertions from a document

1. Accept TXT, text-bearing PDF, and DOCX locally. Register the brief revision and document hash. Parse once into ordered passages with stable paragraph IDs and original source locators. Surface unreadable input explicitly.
2. Index those passages in local RAG with revision and document identity. Give extraction the complete brief. The reference individuals, previous revision text, and expected answers must be inaccessible to the extractor, including through retrieval.
3. Start each evaluation with an empty mission data graph. The ontology schema may be loaded. Keep the local profile and state snapshot as separately identified inputs. The existing fixture loader seeds Scenario 1 data, so use an isolated graph for extraction and check that its brief assertions initially number zero.
4. Define explicit Pydantic fields. Maintain a property coverage table for the ontology recording the owning record, producing component, and whether the property is in scope. Qwen owns the six brief fields below. Document identity, datatype assignment, RDF identifiers, trusted state, derived findings, and reports have separate producers.
5. Verify the extracted evidence against the parsed passage and reject malformed or unsupported records before committing RDF. Keep an empty field empty and preserve each conflicting value with its own source. Retrying an identical revision must not duplicate assertions. A changed document must receive a distinct revision or trigger a revision conflict.

### Baseline brief for BriefA_R1

Use this text as the first labeled input. The numeric labels are stable paragraph IDs. Register the revision as upload metadata.

```text
Scenario 1 — Mission brief
Document revision: BriefA_R1

[1] Objective
Observe Alpha and return to staging.

[2] Enemy activity
No enemy activity is modeled.

[3] Terrain
Marked inspection surfaces are level.

[4] Available support
Rover01 and its inspection camera are available.

[5] Completion deadline
The mission must be complete by 2026-11-26T12:00:00Z.

[6] Civilians and infrastructure
The controlled site is closed to public traffic.
```

### Fixed extraction prompt for Qwen3.5-2B

Supply the brief in the user message and enforce the matching Pydantic response schema where the local runtime supports it. Use this same instruction for all revisions.

```text
Extract statements from the supplied brief. Return one JSON object.
Always include these six keys. Each value is a list.

objectives — stated objective, including any stated completion or return condition
enemyActivity — statements about enemy activity
terrain — statements about the physical terrain
support — statements about available equipment or support
missionCompletionDeadline — each stated mission completion deadline
civilInfrastructure — statements about civilians or infrastructure

For each entry return paragraph (integer), evidence (string), and value (string).
Use the paragraph ID supplied with the passage. Copy the body sentence exactly
into evidence. For a deadline, copy the deadline expression into value.
For the other fields, copy the evidence sentence into value.

Use [] for a field with no matching statement. Keep explicit statements of
absence. Preserve names, negation, and qualifiers. Keep conflicting statements
as separate entries in document order. Use only the supplied text. Return JSON only.
```

### RDF mapping and evaluation

Use a deterministic adapter. Resolve each field to its ontology factor, link each assertion to the correct subject and brief revision, and build its source location from the document and paragraph IDs. Use the declared datatype for each value. For the labeled baseline, the deadline is an explicit UTC timestamp and should become an `xsd:dateTime`. Surface ambiguous dates for clarification. Apply assertion status through the revision policy. Keep extraction records distinct from inferred statements and findings.

Compare normalized assertions by revision, subject, field, factor, typed value, status, and source. Fresh RDF identifiers are acceptable. Report missing, extra, misclassified, or incorrectly sourced assertions. For paraphrased text, score semantic fidelity against a manually checked answer key and verify the evidence quote against the actual input.

| Case | Acceptance criterion |
|---|---|
| BriefA_R1 labeled | Six correct assertions, six correct source paragraphs, zero extras. Preserve “is modeled” and the UTC timestamp. |
| BriefAB_R1 | Terrain list is empty. RDF has zero terrain assertions for this revision. Intake identifies the omission. |
| BriefAB_R2 | Both noon and 12:30 UTC deadlines survive with their own evidence from paragraphs 5 and 7. Intake identifies the conflict. |
| Unlabeled prose | Freeze the prompt, paraphrase and reorder the same facts, and supply paragraph IDs as parser metadata. Record actual field and evidence errors. |
| Revision isolation | Editing the deadline produces a distinct revision. Retrieval and extraction for the new revision use its passages. Earlier evidence remains inspectable. |

Run the actual local model in addition to deterministic adapter tests. Record model tag, backend, decoding settings, prompt version, input revision, and observed results. A mocked extraction tests the adapter only. If local inference is unavailable, identify the unverified cases.

## Milestone 2 — Connect extraction to draft reporting

Use LangGraph to orchestrate upload, extraction, evidence checks, staging, the existing generation service, and export. Keep state references to the revision, snapshot, candidate version, and report IDs. Scope every KG and RAG read to the intended inputs.

Before integration, inventory the non-brief records the existing service needs and document their source. Six correct assertions alone do not reconstruct the full individuals file. Where the brief supports an entity link, resolve it against an identified reference vocabulary. Missing requirements or ambiguous links should produce a finding. Loading the full answer fixture to fill gaps would invalidate the end-to-end test.

The existing generation service runs intake. Let it own that gate once per run. On blocked intake, export the intake findings and end the run. When it returns a draft, preserve the formal sequence-validation result, candidate SHACL result, and unresolved findings in one version-specific candidate report. Preserve the branch's coverage limits: deadline presence can be checked at intake, deadline feasibility remains unresolved without durations, and energy is outside the current model.

Render `intake-report.md`, `coa.md`, and `candidate-report.md` from their persisted records. The demo ends at draft export. Existing approval and active-graph promotion remain separate human review actions. A retrieval result that changes an accepted planning input requires a new revision and a fresh intake check.

## Completion evidence for the handoff

Provide the commands used, the per-case extraction comparison, and the exported reports for one successful run. Demonstrate one blocked run, one conflicting-value case, and retry or resume without duplicate records. Distinguish verified local-model results from fixture-only or mocked results.
