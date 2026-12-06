"""Derive the planner's mission records from verified brief assertions and local inputs.

Non-brief records the inspection planner needs, and where they come from:

| Planner input | Source |
|---|---|
| Brief revision, mission, documentedBy | Upload registration (brief_rdf.register) |
| Six brief assertions | Qwen extraction, verified and committed (brief_rdf.commit) |
| Objectives and their objectiveArea | This builder: inspection areas named in active objectives assertions, linked by areaId to the site vocabulary |
| Inspection areas, Staging | Site vocabulary (scenario1_inputs/site.ttl) |
| assignsTask, supportsObjective | This builder: the task catalog's movement and observation tasks |
| Tasks, requirements, prerequisites, conditions, capability | Task catalog (scenario1_inputs/task_catalog.ttl) |
| assignsVehicle | This builder: the one profile vehicleId named in active support assertions |
| Vehicle and platform capabilities | Vehicle profile (scenario1_inputs/vehicle_profile_rover01.ttl) |
| Snapshot and readings | State snapshot (scenario1_inputs/snapshot_1030.ttl) |
| setsLimit deadline constraint | This builder: the single active deadline assertion |

The Scenario 1 individuals file is never read. Every input file is recorded with its
SHA-256 so the staging graph names exactly what it was built from.

Findings: an objective with no known area, a support statement naming no profile
vehicle or several, or a snapshot of another vehicle blocks generation. Conflicting or
unclear deadlines are reported but left to intake, which owns that gate.
"""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

from rdflib import Graph, Literal, RDF, URIRef, XSD

from briefs.documents import normalize
from briefs.rdf import ACTIVE, B, now
from kg.client import ROOT
from kg.namespaces import UGV

INPUTS = ROOT / "data" / "scenario1_inputs"


@dataclass(frozen=True)
class LocalInput:
    role: str  # site vocabulary, task catalog, vehicle profile, state snapshot
    path: Path

    @property
    def sha256(self):
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def graph(self):
        return Graph().parse(self.path, format="turtle")


SCENARIO_1_INPUTS = (
    LocalInput("site vocabulary", INPUTS / "site.ttl"),
    LocalInput("task catalog", INPUTS / "task_catalog.ttl"),
    LocalInput("vehicle profile", INPUTS / "vehicle_profile_rover01.ttl"),
    LocalInput("state snapshot", INPUTS / "snapshot_1030.ttl"),
)


def words(text):
    return set(re.findall(r"[A-Za-z0-9_]+", normalize(text)))


def active(graph, brief, field):
    return sorted((a for a in graph.objects(brief, UGV.supplies)
                   if str(graph.value(a, UGV.field)) == field
                   and str(graph.value(a, UGV.assertionStatus)) == ACTIVE), key=str)


def build_mission(staging, brief, mission, snapshot, inputs=SCENARIO_1_INPUTS):
    """Return (records to add to the staging graph, findings)."""
    reference = Graph()
    for item in inputs:
        reference += item.graph()
    derived, findings = Graph(), []
    derivation = URIRef(f"{brief}:derivation")
    derived.add((derivation, RDF.type, B.MissionDerivation))
    derived.add((derivation, B.derivationOf, brief))
    derived.add((derivation, B.derivedAt, now()))
    for item in inputs:
        node = URIRef(f"urn:sha256:{item.sha256}")
        derived.add((derivation, B.usedInput, node))
        derived.add((node, B.inputRole, Literal(item.role)))
        derived.add((node, B.fileName, Literal(item.path.name)))

    def finding(kind, message, blocking, sources=()):
        findings.append({"kind": kind, "message": message, "blocking": blocking,
                         "sources": [str(graph_source(s)) for s in sources]})

    def graph_source(assertion):
        return staging.value(assertion, UGV.sourceLocation) or assertion

    # Objectives: one per inspection area named in the active objectives assertions.
    areas = {str(reference.value(a, UGV.areaId)): a
             for a in reference.subjects(RDF.type, UGV.InspectionArea)}
    objectives = active(staging, brief, "objectives")
    named = {}
    for assertion in objectives:
        for area_id in sorted(words(staging.value(assertion, UGV.typedValue)) & set(areas)):
            named.setdefault(area_id, []).append(assertion)
    if objectives and not named:
        finding("unlinked_objective", "No objectives statement names a known inspection area "
                f"({', '.join(sorted(areas))}).", True, objectives)
    mission_id = str(staging.value(mission, UGV.missionId))
    objective_nodes = []
    for area_id, sources in sorted(named.items()):
        objective = URIRef(f"urn:is2:objective:{mission_id}:{area_id}")
        objective_nodes.append(objective)
        derived.add((mission, UGV.hasObjective, objective))
        derived.add((objective, RDF.type, UGV.AssessmentObjective))
        derived.add((objective, UGV.objectiveArea, areas[area_id]))
        derived.add((objective, UGV.desiredCondition, Literal(
            f"Environmental observation recorded for {area_id}.", datatype=XSD.string)))
        for source in sources:
            derived.add((objective, B.derivedFrom, source))
        derived.add((objective, B.derivedBy, derivation))

    # Tasks: the catalog's movement and observation tasks.
    roles = {str(reference.value(t, B.taskRole)): t for t in reference.subjects(B.taskRole, None)}
    for role in ("movement", "observation"):
        if role not in roles:
            finding("missing_task", f"The task catalog has no {role} task.", True)
        else:
            derived.add((mission, UGV.assignsTask, roles[role]))
    if "observation" in roles:
        for objective in objective_nodes:
            derived.add((roles["observation"], UGV.supportsObjective, objective))

    # Vehicle: exactly one profile vehicleId named in the active support assertions.
    vehicles = {str(reference.value(v, UGV.vehicleId)): v
                for v in reference.subjects(RDF.type, UGV.UGV)}
    support = active(staging, brief, "support")
    named_vehicles = sorted({vid for a in support
                             for vid in words(staging.value(a, UGV.typedValue)) & set(vehicles)})
    if len(named_vehicles) == 1:
        vehicle = vehicles[named_vehicles[0]]
        derived.add((mission, UGV.assignsVehicle, vehicle))
        if (snapshot, UGV.snapshotOf, vehicle) not in reference:
            finding("snapshot_vehicle", f"The snapshot {snapshot} does not describe "
                    f"{named_vehicles[0]}.", True)
    elif not named_vehicles:
        finding("unlinked_vehicle", "No support statement names a vehicle in the local profile "
                f"({', '.join(sorted(vehicles))}).", True, support)
    else:
        finding("ambiguous_vehicle", f"Support statements name several vehicles: "
                f"{', '.join(named_vehicles)}.", True, support)

    # Deadline: one planning constraint from a single active deadline value.
    deadlines = active(staging, brief, "missionCompletionDeadline")
    values = {staging.value(a, UGV.typedValue) for a in deadlines}
    if len(values) == 1:
        constraint = URIRef(f"urn:is2:constraint:{mission_id}:completion-deadline")
        assertion = deadlines[0]
        derived.add((mission, UGV.setsLimit, constraint))
        derived.add((constraint, RDF.type, UGV.PlanningConstraint))
        derived.add((constraint, UGV.comparison, Literal("<=", datatype=XSD.string)))
        derived.add((constraint, UGV.limitValue, values.pop()))
        derived.add((constraint, UGV.unitOrTimeBasis, Literal("UTC", datatype=XSD.string)))
        derived.add((constraint, UGV.scope, Literal(mission_id, datatype=XSD.string)))
        derived.add((constraint, UGV.description, Literal(
            f"Mission completion deadline from {graph_source(assertion)}", datatype=XSD.string)))
        derived.add((constraint, B.derivedFrom, assertion))
        derived.add((constraint, B.derivedBy, derivation))
    elif len(values) > 1:
        finding("deadline_conflict", "Active deadline assertions disagree; no planning "
                "constraint was derived. Intake reports the conflict.", False, deadlines)

    for item in findings:
        node = URIRef(f"{derivation}:finding:{len(list(derived.subjects(RDF.type, B.BuilderFinding)))}")
        derived.add((node, RDF.type, B.BuilderFinding))
        derived.add((node, B.findingOf, derivation))
        derived.add((node, B.kind, Literal(item["kind"])))
        derived.add((node, B.message, Literal(item["message"])))
        derived.add((node, B.blocking, Literal(item["blocking"])))
    # The submission is self-contained: local inputs are copied into its staging graph.
    return reference + derived, findings


def stage_mission(store, registration, snapshot, inputs=SCENARIO_1_INPUTS):
    """Add derived mission records once per revision. Returns the findings."""
    graph = store.load(registration.graph)
    derivation = URIRef(f"{registration.brief}:derivation")
    if (derivation, RDF.type, B.MissionDerivation) in graph:
        return [{"kind": str(graph.value(f, B.kind)), "message": str(graph.value(f, B.message)),
                 "blocking": graph.value(f, B.blocking).toPython()}
                for f in graph.subjects(B.findingOf, derivation)], False
    records, findings = build_mission(graph, registration.brief, registration.mission,
                                      URIRef(snapshot), inputs)
    store.append(registration.graph, records)
    return findings, True


def inventory_markdown(inputs=SCENARIO_1_INPUTS):
    lines = ["| Input | File | SHA-256 |", "|---|---|---|"]
    lines += [f"| {i.role} | `{i.path.relative_to(ROOT)}` | `{i.sha256[:16]}…` |" for i in inputs]
    return "\n".join(lines)


if __name__ == "__main__":
    print(json.dumps([{"role": i.role, "file": str(i.path), "sha256": i.sha256}
                      for i in SCENARIO_1_INPUTS], indent=2))
