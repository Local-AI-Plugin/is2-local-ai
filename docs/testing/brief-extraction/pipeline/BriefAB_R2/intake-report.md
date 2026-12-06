# Intake report: BriefAB_R2

| Record | Value |
|---|---|
| Brief revision | `urn:is2:brief:demo3:BRIEF-AlphaBravo:r2` |
| Brief ID / revision | BRIEF-AlphaBravo / 2 |
| Source document | BriefAB_R2.txt (text/plain) |
| Document SHA-256 | `16d6892d32927449cbc8ce93307d97624361402f53ff09b6b24b5dd7ef10aa3f` |
| Supersedes | `urn:is2:brief:demo3:BRIEF-AlphaBravo:r1` |
| Extraction | qwen3.5:2b-q4_K_M, prompt v4 (`24788e24ff20`) |
| Intake report | `urn:uuid:b422db98-14c0-45d8-8997-c61f19d37a4a` |
| Checked at | 2026-12-06T18:18:08.027907+00:00 |

**Intake blocked.** Coverage: intake input structure.

## Results

| Check | Outcome | Explanation | Detail |
|---|---|---|---|
| Intake structure | violation | Conflicting active values for missionCompletionDeadline | 2026-11-26T12:00:00+00:00 (BriefAB_R2, paragraph 5: "The mission must be complete by 2026-11-26T12:00:00Z."); 2026-11-26T12:30:00+00:00 (BriefAB_R2, paragraph 7: "The mission must be complete by 2026-11-26T12:30:00Z.") |

## Brief assertions

| Field | Typed value | Status | Source | Evidence |
|---|---|---|---|---|
| civilInfrastructure | The controlled site is closed to public traffic. | active | BriefAB_R2, paragraph 6 | The controlled site is closed to public traffic. |
| enemyActivity | No enemy activity is modeled. | active | BriefAB_R2, paragraph 2 | No enemy activity is modeled. |
| missionCompletionDeadline | 2026-11-26T12:00:00+00:00 | active | BriefAB_R2, paragraph 5 | The mission must be complete by 2026-11-26T12:00:00Z. |
| missionCompletionDeadline | 2026-11-26T12:30:00+00:00 | active | BriefAB_R2, paragraph 7 | The mission must be complete by 2026-11-26T12:30:00Z. |
| objectives | Observe Alpha and Bravo and return to staging. | active | BriefAB_R2, paragraph 1 | Observe Alpha and Bravo and return to staging. |
| support | Rover01 and its inspection camera are available. | active | BriefAB_R2, paragraph 4 | Rover01 and its inspection camera are available. |
| terrain | Marked inspection surfaces are level. | active | BriefAB_R2, paragraph 3 | Marked inspection surfaces are level. |

## Extraction checks

No extracted record was rejected.

Brief sentences not used by any assertion: none

## Mission builder findings

| Kind | Blocking | Message |
|---|---|---|
| deadline_conflict | false | Active deadline assertions disagree; no planning constraint was derived. Intake reports the conflict. |
