"""The six brief fields Qwen extracts, their response schema, and who produces every
ontology property.

Qwen owns only the selection of brief statements: which sentence belongs to which
field, the paragraph it came from, and, for the deadline and start time, the copied
time expression. Every other value has a separate producer listed in PROPERTY_COVERAGE.

From prompt v4 an optional seventh field, missionStartTime, records start and
departure times as TimeAndDeadlinesAssertion records. Intake does not require it.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from rdflib import URIRef, XSD

from planner.inspection import INTAKE_FIELDS
from kg.namespaces import UGV


@dataclass(frozen=True)
class BriefField:
    name: str                # JSON key and ugv:field value
    assertion_class: URIRef  # ugv:*Assertion subclass
    factor_name: str         # ugv:factorName of the METT-TC factor it concerns
    datatype: URIRef         # declared datatype of ugv:typedValue
    single_valued: bool      # intake reports conflicting active values


# Same fields, classes, datatypes and single-value flags as the planner's intake
# profile, so extraction and intake cannot drift apart.
FIELDS = tuple(
    BriefField(name, cls, str(cls).rsplit("#", 1)[1].removesuffix("Assertion"), datatype, single)
    for name, cls, datatype, single in INTAKE_FIELDS
)
# Optional field (prompt v4 onward). Not an intake requirement, and a different field
# from the deadline, so it never counts toward or conflicts with the deadline. It gives
# start and departure times their own place instead of being read as deadlines.
START_TIME = BriefField("missionStartTime", UGV.TimeAndDeadlinesAssertion, "TimeAndDeadlines",
                        XSD.dateTime, False)
EXTRACTED_FIELDS = FIELDS + (START_TIME,)
FIELD_BY_NAME = {f.name: f for f in EXTRACTED_FIELDS}
TIME_FIELDS = {f.name for f in EXTRACTED_FIELDS if f.datatype == XSD.dateTime}


class Entry(BaseModel):
    """One statement Qwen copied from the brief."""
    model_config = ConfigDict(extra="forbid")
    paragraph: int = Field(description="Paragraph ID shown in brackets before the passage")
    evidence: str = Field(description="One whole body sentence copied exactly")
    value: str = Field(description="Deadline expression copied from the evidence, "
                                   "or the evidence sentence for other fields")


class BriefExtraction(BaseModel):
    """Qwen's response: always all six keys, each a list of entries."""
    model_config = ConfigDict(extra="forbid")
    objectives: list[Entry]
    enemyActivity: list[Entry]
    terrain: list[Entry]
    support: list[Entry]
    missionCompletionDeadline: list[Entry]
    civilInfrastructure: list[Entry]


assert tuple(BriefExtraction.model_fields) == tuple(f.name for f in FIELDS)

FieldName = Literal["objectives", "enemyActivity", "terrain", "support",
                    "missionCompletionDeadline", "civilInfrastructure"]
assert FieldName.__args__ == tuple(f.name for f in FIELDS)


class LabeledSentence(BaseModel):
    """One brief sentence with the fields it belongs to (sentence-first prompt)."""
    model_config = ConfigDict(extra="forbid")
    paragraph: int
    evidence: str
    fields: list[FieldName]
    deadline: str


class SentenceLabels(BaseModel):
    """Sentence-first response. regroup() turns it into the six BriefExtraction fields."""
    # Used by v3. The docstrings of response models are part of the JSON schema sent to
    # the model, so changing them changes the recorded prompt fingerprint.
    model_config = ConfigDict(extra="forbid")
    sentences: list[LabeledSentence]


FieldNameV4 = Literal["objectives", "enemyActivity", "terrain", "support",
                      "missionCompletionDeadline", "missionStartTime", "civilInfrastructure"]
assert set(FieldNameV4.__args__) == set(FIELD_BY_NAME)


class LabeledSentenceV4(BaseModel):
    """v4: as v3, plus missionStartTime and the start time words copied into `start`."""
    model_config = ConfigDict(extra="forbid")
    paragraph: int
    evidence: str
    fields: list[FieldNameV4]
    deadline: str
    start: str


class SentenceLabelsV4(BaseModel):
    """Sentence-first response (v4). regroup() turns it into the six fields plus
    missionStartTime."""
    model_config = ConfigDict(extra="forbid")
    sentences: list[LabeledSentenceV4]


def response_schema(model=BriefExtraction):
    """JSON schema for Ollama's `format`, with $refs inlined for the grammar converter."""
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def inline(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(definitions[node["$ref"].rsplit("/", 1)[1]])
            return {key: inline(value) for key, value in node.items()}
        if isinstance(node, list):
            return [inline(value) for value in node]
        return node

    return inline(schema)


# Producers. Each ontology property has exactly one row.
QWEN = "Qwen extraction"
REGISTRATION = "Upload registration (metadata and document hash)"
ADAPTER = "Deterministic RDF adapter"
VOCABULARY = "METT-TC reference vocabulary"
SITE = "Site vocabulary (preloaded)"
CATALOG = "Task catalog (preloaded)"
PROFILE = "Vehicle profile (local input)"
SNAPSHOT = "Vehicle state snapshot (local input)"
BUILDER = "Mission builder (derived from verified assertions and vocabularies)"
INTAKE = "Intake check (kg_checks.check_intake)"
PLANNER = "Inspection planner (generate/revise)"
CANDIDATE = "Candidate check (kg_checks.check_candidate)"
REVIEWER = "Human review decision (InspectionPlanner.decide)"
NONE = "No producer"

M1, M2, OUT = "Milestone 1", "Milestone 2", "Out of scope"

# property local name -> (owning record, producer, scope, note)
PROPERTY_COVERAGE = {
    # Brief assertions (Milestone 1)
    "typedValue": ("MissionAssertion", f"{QWEN} (value text); {ADAPTER} (datatype)", M1,
                   "Strings are the verified source sentence; the deadline and start time "
                   "are parsed to xsd:dateTime only when date, time and UTC offset are "
                   "explicit."),
    "sourceLocation": ("MissionAssertion", f"{ADAPTER} from the parser's paragraph ID", M1,
                       "Qwen names the paragraph; the adapter verifies the evidence is in it."),
    "field": ("MissionAssertion", ADAPTER, M1, "The JSON key the entry was returned under: "
              "the six intake fields, plus the optional missionStartTime (v4)."),
    "concernsFactor": ("MissionAssertion", ADAPTER, M1, "Fixed field-to-factor map."),
    "isAbout": ("MissionAssertion", ADAPTER, M1, "The mission named in the upload metadata."),
    "assertionStatus": ("MissionAssertion", f"{ADAPTER} (revision policy)", M1,
                        "active, or needsClarification for an unparseable deadline."),
    "supplies": ("MissionBrief", ADAPTER, M1, "Brief revision -> each committed assertion."),
    "briefId": ("MissionBrief", REGISTRATION, M1, ""),
    "revision": ("MissionBrief", REGISTRATION, M1, ""),
    "documentedBy": ("Mission", REGISTRATION, M1, ""),
    "missionId": ("Mission", REGISTRATION, M1, ""),
    "factorName": ("METTCFactor", VOCABULARY, M1, ""),
    "missionStatement": ("MissionBrief", NONE, OUT,
                         "MissionStatement has no properties; objectives carry the content."),
    # Intake report (Milestone 1 evaluation; persisted by the planner in Milestone 2)
    "hasIntakeReport": ("MissionBrief", INTAKE, M1, ""),
    "checkedBriefRevision": ("IntakeValidationReport", INTAKE, M1, ""),
    "checkedAt": ("ValidationReport", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "checkCoverage": ("ValidationReport", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "containsResult": ("ValidationReport", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "resultOf": ("ValidationResult", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "checkName": ("ValidationResult", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "outcome": ("ValidationResult", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "explanation": ("ValidationResult", f"{INTAKE}; {CANDIDATE}", M1, ""),
    "missingField": ("MissingFieldResult", INTAKE, M1, ""),
    "unmetRequirement": ("MissingFieldResult", INTAKE, M1, ""),
    "affectedSubject": ("MissingFieldResult", INTAKE, M1, ""),
    "conflictingAssertions": ("AssertionConflictResult", INTAKE, M1, ""),
    "affectedFactor": ("MissingFieldResult", NONE, OUT,
                       "kg_checks does not emit it; missingField names the field."),
    "requirementId": ("CompletenessRequirement", NONE, OUT,
                      "Requirements are code-side FieldRules; only their type is emitted."),
    "requiredField": ("CompletenessRequirement", NONE, OUT, "See requirementId."),
    "expectedAssertionClass": ("CompletenessRequirement", NONE, OUT, "See requirementId."),
    "applicabilityCondition": ("CompletenessRequirement", NONE, OUT, "See requirementId."),
    "scope": ("CompletenessRequirement | PlanningConstraint", BUILDER, M2,
              "Only the deadline PlanningConstraint's scope is produced."),
    # Mission records the planner needs (Milestone 2)
    "hasObjective": ("Mission", BUILDER, M2, "One objective per inspection area named in "
                                             "the objectives assertion."),
    "objectiveArea": ("AssessmentObjective", f"{BUILDER} linking to the {SITE}", M2, ""),
    "desiredCondition": ("AssessmentObjective", BUILDER, M2, ""),
    "areaId": ("InspectionArea", SITE, M2, ""),
    "assignsVehicle": ("Mission", f"{BUILDER} linking support text to the {PROFILE}", M2, ""),
    "assignsTask": ("Mission", f"{BUILDER} from the {CATALOG}", M2, ""),
    "supportsObjective": ("Task", BUILDER, M2, "The catalog's observation task supports "
                                               "every objective."),
    "setsLimit": ("Mission", BUILDER, M2, "From the single active deadline assertion."),
    "limitValue": ("PlanningConstraint", BUILDER, M2, ""),
    "comparison": ("PlanningConstraint", BUILDER, M2, ""),
    "description": ("PlanningConstraint", BUILDER, M2, ""),
    "unitOrTimeBasis": ("PlanningConstraint | ConstraintCheckResult", BUILDER, M2,
                        "ConstraintCheckResult is not produced (no durations)."),
    "taskName": ("Task", CATALOG, M2, ""),
    "hasRequirement": ("Task", CATALOG, M2, ""),
    "hasPrerequisite": ("Task", CATALOG, M2, ""),
    "hasSubTask": ("Task", NONE, OUT, "The catalog has no task decomposition."),
    "requiresCapability": ("CapabilityRequirement", CATALOG, M2, ""),
    "hasReadinessCondition": ("CapabilityRequirement", CATALOG, M2, ""),
    "requiresState": ("Prerequisite", CATALOG, M2, ""),
    "applicableTime": ("StateCondition", CATALOG, M2, ""),
    "requiredValue": ("StateCondition", CATALOG, M2, ""),
    "subject": ("StateCondition | ObservedStateValue", f"{CATALOG}; {SNAPSHOT}", M2, ""),
    "property": ("StateCondition | ObservedStateValue", f"{CATALOG}; {SNAPSHOT}", M2, ""),
    "capabilityName": ("Capability", CATALOG, M2, ""),
    "vehicleId": ("UGV", PROFILE, M2, ""),
    "hasConfiguration": ("UGV", PROFILE, M2, ""),
    "supportsCapability": ("Platform", PROFILE, M2, ""),
    "hasSnapshot": ("UGV", NONE, OUT, "The planner follows the inverse, snapshotOf."),
    "snapshotOf": ("VehicleStateSnapshot", SNAPSHOT, M2, ""),
    "recordedAt": ("VehicleStateSnapshot", SNAPSHOT, M2, ""),
    "containsReading": ("VehicleStateSnapshot", SNAPSHOT, M2, ""),
    "readingOf": ("ObservedStateValue", SNAPSHOT, M2, ""),
    "observedValue": ("ObservedStateValue", SNAPSHOT, M2, ""),
    # Draft COA (Milestone 2, existing planner)
    "hasCandidate": ("Mission", PLANNER, M2, ""),
    "hasVersion": ("CourseOfAction", PLANNER, M2, ""),
    "versionOf": ("COAVersion", PLANNER, M2, ""),
    "specifiesPlan": ("COAVersion", PLANNER, M2, ""),
    "planningBaseline": ("COAVersion", PLANNER, M2, ""),
    "versionId": ("COAVersion", NONE, OUT, "Versions are identified by IRI."),
    "planOfVersion": ("Plan", PLANNER, M2, ""),
    "containsStep": ("Plan", PLANNER, M2, ""),
    "stepOfPlan": ("PlannedTask", PLANNER, M2, ""),
    "stepId": ("PlannedTask", PLANNER, M2, ""),
    "dependsOn": ("PlannedTask", PLANNER, M2, ""),
    "usesSpecification": ("PlannedTask", PLANNER, M2, ""),
    "movementOrigin": ("PlannedMovement", PLANNER, M2, ""),
    "movementDestination": ("PlannedMovement", PLANNER, M2, ""),
    "observationSite": ("PlannedObservation", PLANNER, M2, ""),
    "estimatedDurationMinutes": ("PlannedTask", NONE, OUT, "No duration estimates."),
    "estimatedEnergyWh": ("PlannedTask", NONE, OUT, "Energy is outside the current model."),
    "hasCandidateReport": ("COAVersion", CANDIDATE, M2, ""),
    "checkedVersion": ("CandidateValidationReport", CANDIDATE, M2, ""),
    "evaluatedConstraint": ("ConstraintCheckResult", NONE, OUT,
                            "Deadline feasibility is reported as an unresolved result."),
    "applicableLimit": ("ConstraintCheckResult", NONE, OUT, "See evaluatedConstraint."),
    "evaluatedValue": ("ConstraintCheckResult", NONE, OUT, "See evaluatedConstraint."),
    "affectedSteps": ("ConstraintCheckResult", NONE, OUT, "See evaluatedConstraint."),
    # Human review (separate action, not part of the demo run)
    "reviewedVersion": ("ApprovalDecision", REVIEWER, OUT, "Separate human action."),
    "reviewedIn": ("COAVersion", REVIEWER, OUT, "Separate human action."),
    "consideredReport": ("ApprovalDecision", REVIEWER, OUT, "Separate human action."),
    "decision": ("ApprovalDecision", REVIEWER, OUT, "Separate human action."),
    "decidedBy": ("ApprovalDecision", REVIEWER, OUT, "Separate human action."),
    "decidedAt": ("ApprovalDecision", REVIEWER, OUT, "Separate human action."),
}


def coverage_markdown():
    rows = ["| Property | Owning record | Producer | Scope | Note |",
            "|---|---|---|---|---|"]
    for name, (owner, producer, scope, note) in sorted(PROPERTY_COVERAGE.items(),
                                                       key=lambda kv: (kv[1][2], kv[0])):
        rows.append(f"| `ugv:{name}` | {owner} | {producer} | {scope} | {note} |")
    return "\n".join(rows)


def ontology_properties(schema_graph):
    from rdflib import OWL, RDF

    return {str(p).rsplit("#", 1)[1]
            for kind in (OWL.ObjectProperty, OWL.DatatypeProperty)
            for p in schema_graph.subjects(RDF.type, kind) if str(p).startswith(str(UGV))}


DEADLINE = FIELD_BY_NAME["missionCompletionDeadline"]
assert DEADLINE.datatype == XSD.dateTime and DEADLINE.single_valued
