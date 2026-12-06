# Candidate report

| Record | Value |
|---|---|
| Candidate report | `urn:uuid:21902493-e74e-4e9c-8355-e1346263b284` |
| Checked version | `urn:uuid:2fb7ce34-c9c1-4940-bb59-0f79f25e13de` |
| Intake report | `urn:uuid:dc08e557-dc8f-4ce7-a73d-4ff837f48db2` |
| Checked at | 2026-12-06T18:20:30.108914+00:00 |
| Coverage | candidate input structure, Sequential plan validation, Readiness, Completion deadline |

## Results

| Check | Outcome | Explanation | Detail |
|---|---|---|---|
| Completion deadline | unresolved | No duration estimates are modeled, so completion against urn:is2:constraint:MissionAlphaBravo:completion-deadline is unknown |  |
| Candidate structure | pass | Input conforms |  |
| Readiness | pass | CameraAvailableAtObservation holds in snapshot reading https://example.org/is2/ugv-mission-planning/scenario-1#CameraReady1030; assumed to persist through the plan |  |
| Sequential plan validation | pass | Unified Planning validator returned VALID |  |

## Unresolved findings

- Completion deadline: No duration estimates are modeled, so completion against urn:is2:constraint:MissionAlphaBravo:completion-deadline is unknown

## Coverage limits

- Deadline presence and single value are checked at intake.
- Deadline feasibility is unresolved: no duration estimates are modeled.
- Energy is outside the current model; the snapshot's energy reading is not used.
- Readiness readings are assumed to persist through the plan.
