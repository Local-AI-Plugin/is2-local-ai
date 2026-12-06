# Candidate report

| Record | Value |
|---|---|
| Candidate report | `urn:uuid:f50f895b-9fa4-4f34-85d7-3bc2c1bd3b95` |
| Checked version | `urn:uuid:bd680e57-4f6e-4cec-92db-bbb9eefd3e4a` |
| Intake report | `urn:uuid:3cca5d6d-d2fb-42c8-a736-35bd92449ef4` |
| Checked at | 2026-12-06T18:15:00.953379+00:00 |
| Coverage | candidate input structure, Sequential plan validation, Readiness, Completion deadline |

## Results

| Check | Outcome | Explanation | Detail |
|---|---|---|---|
| Completion deadline | unresolved | No duration estimates are modeled, so completion against urn:is2:constraint:MissionAlpha:completion-deadline is unknown |  |
| Candidate structure | pass | Input conforms |  |
| Readiness | pass | CameraAvailableAtObservation holds in snapshot reading https://example.org/is2/ugv-mission-planning/scenario-1#CameraReady1030; assumed to persist through the plan |  |
| Sequential plan validation | pass | Unified Planning validator returned VALID |  |

## Unresolved findings

- Completion deadline: No duration estimates are modeled, so completion against urn:is2:constraint:MissionAlpha:completion-deadline is unknown

## Coverage limits

- Deadline presence and single value are checked at intake.
- Deadline feasibility is unresolved: no duration estimates are modeled.
- Energy is outside the current model; the snapshot's energy reading is not used.
- Readiness readings are assumed to persist through the plan.
