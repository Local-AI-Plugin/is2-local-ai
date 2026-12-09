"""Plan inspection missions from a staging graph and track drafts through approval.

Graphs (names in client.py):
- staging:<name>  one self-contained submission. The planner reads it with the
                  schema graph and appends intake reports to it.
- <version IRI>   one draft COA version with its pinned input and candidate report.
- drafts          index of draft versions: staging graph, mission, status.
- active          approved data. decide() copies the staging graph and the
                  approved draft here.

The planner reads the mission documented by a brief revision, the areas its
objectives require (ugv:objectiveArea), the tasks it assigns, the state
conditions those tasks need, and the readings in a vehicle state snapshot. It
plans move and observe steps that start and end at staging.

Energy is not modeled. Deadlines are reported as unresolved because there are
no reusable duration estimates.
"""

import re
from datetime import datetime, timezone
from uuid import uuid4

from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef, XSD

from kg.client import (ACTIVE_GRAPH, DRAFT_INDEX_GRAPH, SCHEMA_GRAPH, STAGING_PREFIX, get_graph,
                    post_graph, put_graph, query)
from validation.checks import (capability_conditions, check_intake, check_report, make_report,
                       task_prerequisite_conditions)
from kg.namespaces import UGV
from validation.shacl import FieldRule, iri, validate_input

S = Namespace("https://example.org/is2/ugv-mission-planning/scenario-1#")
P = Namespace("urn:is2:inspection-planning:")
# Exercise assumption from Scenario 1: candidates start at and return to staging.
STAGING = S.Staging
# The six brief categories Scenario 1 intake reports check, with the deadline single-valued.
INTAKE_FIELDS = (
    ("objectives", UGV.MissionObjectivesAssertion, XSD.string, False),
    ("enemyActivity", UGV.EnemiesAssertion, XSD.string, False),
    ("terrain", UGV.TerrainAssertion, XSD.string, False),
    ("support", UGV.TroopsAndSupportAssertion, XSD.string, False),
    ("missionCompletionDeadline", UGV.TimeAndDeadlinesAssertion, XSD.dateTime, True),
    ("civilInfrastructure", UGV.CiviliansAndInfrastructureAssertion, XSD.string, False),
)
# Links followed from the mission and snapshot when pinning the planning input.
FOLLOW = {
    UGV.hasObjective, UGV.objectiveArea, UGV.assignsTask, UGV.assignsVehicle,
    UGV.hasConfiguration, UGV.supportsCapability, UGV.supportsObjective,
    UGV.hasRequirement, UGV.hasPrerequisite, UGV.requiresCapability,
    UGV.hasReadinessCondition, UGV.requiresState, UGV.snapshotOf,
    UGV.containsReading, UGV.readingOf,
}


def name_of(node):
    """Planner identifier for an RDF node, from its fragment or last path segment."""
    return re.sub(r"\W", "_", re.split(r"[#/:]", str(node))[-1])


def intake_profile(mission):
    return tuple(FieldRule(P[f"require-{field}"], mission, field, category, datatype,
                           single_valued=single)
                 for field, category, datatype, single in INTAKE_FIELDS)


def one(values, message):
    values = set(values)
    if len(values) != 1:
        raise ValueError(message)
    return values.pop()


def planning_input(graph, mission, brief, snapshot):
    """Copy the records the plan depends on so a revision can reproduce the problem."""
    pinned = Graph()
    pinned.bind("ugv", UGV)
    pinned.bind("s1", S)
    pinned.add((mission, UGV.documentedBy, brief))
    pinned += graph.triples((brief, RDF.type, None))
    # Named subclass axioms let SHACL see a PlannedMovement as a PlannedTask.
    pinned += ((sub, RDFS.subClassOf, sup) for sub, _, sup in
               graph.triples((None, RDFS.subClassOf, None)) if isinstance(sup, URIRef))
    for limit in graph.objects(mission, UGV.setsLimit):
        value = graph.value(limit, UGV.limitValue)
        if isinstance(value, Literal) and value.datatype == XSD.dateTime:
            pinned.add((mission, UGV.setsLimit, limit))
            pinned += graph.triples((limit, None, None))
    pending, seen = [mission, snapshot, STAGING], set()
    while pending:
        node = pending.pop()
        if node in seen:
            continue
        seen.add(node)
        for predicate, value in graph.predicate_objects(node):
            if predicate == RDF.type or isinstance(value, Literal):
                pinned.add((node, predicate, value))
            elif predicate in FOLLOW:
                pinned.add((node, predicate, value))
                pending.append(value)
    return pinned


def condition_state(graph, condition, readings):
    """Compare one Boolean state condition with the matching snapshot reading."""
    subject = graph.value(condition, UGV.subject)
    prop = graph.value(condition, UGV.property)
    required = graph.value(condition, UGV.requiredValue)
    if not isinstance(required, Literal) or required.datatype != XSD.boolean:
        raise ValueError(f"Only Boolean state conditions are supported: {condition}")
    matches = [reading for reading in readings
               if graph.value(reading, UGV.subject) == subject
               and graph.value(reading, UGV.property) == prop]
    observed = {graph.value(reading, UGV.observedValue) for reading in matches}
    if not matches:
        return None, []
    if len(observed) != 1 or not isinstance(next(iter(observed)), Literal):
        raise ValueError(f"Conflicting snapshot readings for {condition}")
    value = next(iter(observed))
    if value.datatype != XSD.boolean:
        raise ValueError(f"Expected a Boolean reading for {condition}")
    return value.toPython() == required.toPython(), sorted(map(str, matches))


def mission_model(graph, mission, snapshot):
    """Read the planning problem for one mission and one vehicle state snapshot."""
    vehicle = one(graph.objects(mission, UGV.assignsVehicle), "Expected one assigned vehicle")
    if ((snapshot, RDF.type, UGV.VehicleStateSnapshot) not in graph
            or set(graph.objects(snapshot, UGV.snapshotOf)) != {vehicle}):
        raise ValueError("The snapshot does not describe the mission's assigned vehicle")

    objectives = sorted(graph.objects(mission, UGV.hasObjective), key=str)
    areas, missing = {}, []
    for objective in objectives:
        targets = [area for area in graph.objects(objective, UGV.objectiveArea)
                   if (area, RDF.type, UGV.InspectionArea) in graph]
        if len(targets) == 1:
            areas[objective] = targets[0]
        else:
            missing.append(f"objectiveArea for {objective}")
    if not objectives:
        missing.append(f"hasObjective for {mission}")

    tasks = set(graph.objects(mission, UGV.assignsTask))
    observe = {task for task in tasks if set(graph.objects(task, UGV.supportsObjective))
               & set(objectives)}
    observe_task = one(observe, "Expected one assigned task that supports the objectives")
    move_task = one(tasks - observe, "Expected one assigned movement task")

    readings = set(graph.objects(snapshot, UGV.containsReading))
    platforms = set(graph.objects(vehicle, UGV.hasConfiguration))
    needs, conditions, evidence = {}, {}, {}
    for task in (move_task, observe_task):
        needed = set()
        for condition in capability_conditions(graph, task) | task_prerequisite_conditions(graph, task):
            value, refs = condition_state(graph, condition, readings)
            if value is None:
                missing.append(f"snapshot reading for {condition}")
                continue
            conditions[name_of(condition)] = value
            evidence[name_of(condition)] = refs
            needed.add(name_of(condition))
        for requirement in graph.objects(task, UGV.hasRequirement):
            for capability in graph.objects(requirement, UGV.requiresCapability):
                supported = any((platform, UGV.supportsCapability, capability) in graph
                                for platform in platforms)
                conditions[f"supports_{name_of(capability)}"] = supported
                needed.add(f"supports_{name_of(capability)}")
        needs[task] = sorted(needed)
    return {"vehicle": vehicle, "areas": areas, "move_task": move_task,
            "observe_task": observe_task, "conditions": conditions, "needs": needs,
            "evidence": evidence, "missing": missing}


def problem_for(model):
    from unified_planning.shortcuts import (BoolType, Equals, Fluent, InstantaneousAction, Not,
                                            Object, Problem, UserType)

    problem = Problem("scenario_1_inspection")
    location = UserType("Location")
    at = Fluent("at", BoolType(), place=location)
    observed = Fluent("observed", BoolType(), place=location)
    inspection_area = Fluent("inspection_area", BoolType(), place=location)
    for fluent in (at, observed, inspection_area):
        problem.add_fluent(fluent, default_initial_value=False)
    ready = {}
    for name, value in model["conditions"].items():
        ready[name] = Fluent(name, BoolType())
        problem.add_fluent(ready[name], default_initial_value=False)
        problem.set_initial_value(ready[name], value)

    places = {STAGING: Object(name_of(STAGING), location)}
    for area in sorted(set(model["areas"].values()), key=str):
        places[area] = Object(name_of(area), location)
        problem.set_initial_value(inspection_area(places[area]), True)
    problem.add_objects(places.values())
    problem.set_initial_value(at(places[STAGING]), True)

    move = InstantaneousAction("move", origin=location, destination=location)
    origin, destination = move.parameters
    move.add_precondition(at(origin))
    move.add_precondition(Not(Equals(origin, destination)))
    for name in model["needs"][model["move_task"]]:
        move.add_precondition(ready[name])
    move.add_effect(at(origin), False)
    move.add_effect(at(destination), True)

    observe = InstantaneousAction("observe", site=location)
    site = observe.parameter("site")
    observe.add_precondition(at(site))
    observe.add_precondition(inspection_area(site))
    for name in model["needs"][model["observe_task"]]:
        observe.add_precondition(ready[name])
    observe.add_effect(observed(site), True)

    problem.add_actions([move, observe])
    for area in model["areas"].values():
        problem.add_goal(observed(places[area]))
    problem.add_goal(at(places[STAGING]))
    return problem


def solve_aries(problem, timeout):
    from os import devnull

    from unified_planning.shortcuts import OneshotPlanner

    with OneshotPlanner(name="aries") as planner, open(devnull, "w") as output:
        return planner.solve(problem, timeout=timeout, output_stream=output)


def parse_steps(problem, steps):
    """Turn "move Staging Alpha" / "observe Alpha" strings into action instances."""
    from unified_planning.plans import ActionInstance

    if not isinstance(steps, (list, tuple)) or not all(isinstance(s, str) for s in steps):
        raise ValueError("Candidate steps must be a sequence of strings")
    actions = []
    for text in steps:
        name, *args = text.split()
        if not problem.has_action(name):
            raise ValueError(f"Unknown action in step {text!r}")
        action = problem.action(name)
        if len(args) != len(action.parameters) or not all(problem.has_object(a) for a in args):
            raise ValueError(f"Step {text!r} needs {len(action.parameters)} known locations")
        actions.append(ActionInstance(action, [problem.object(a) for a in args]))
    return actions


def validate_sequence(problem, actions):
    from unified_planning.plans import SequentialPlan
    from unified_planning.shortcuts import PlanValidator

    with PlanValidator(name="sequential_plan_validator") as validator:
        return validator.validate(problem, SequentialPlan(actions)).status.name


def new_id():
    return URIRef(f"urn:uuid:{uuid4()}")


class FusekiPlanningStore:
    """Named-graph reads and writes. One trusted writer; no transactions across graphs."""

    def staging_graphs_with(self, brief):
        rows = query(f"""SELECT DISTINCT ?g WHERE {{
  GRAPH ?g {{ <{brief}> a <{UGV.MissionBrief}> }}
  FILTER(STRSTARTS(STR(?g), "{STAGING_PREFIX}"))
}}""")["results"]["bindings"]
        return [URIRef(row["g"]["value"]) for row in rows]

    def load(self, graph):
        """Read a graph; a graph that does not exist yet reads as empty."""
        from requests import HTTPError

        try:
            return get_graph(graph)
        except HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                return Graph()
            raise

    def save(self, graph, data):
        """Replace a graph."""
        put_graph(graph, data.serialize(format="turtle"))

    def append(self, graph, data):
        post_graph(graph, data.serialize(format="turtle"))


def subclass_axioms(schema):
    """Named subclass axioms, so SHACL sees a PlannedMovement as a PlannedTask."""
    axioms = Graph()
    axioms += ((sub, RDFS.subClassOf, sup) for sub, _, sup in
               schema.triples((None, RDFS.subClassOf, None)) if isinstance(sup, URIRef))
    return axioms


def now():
    return Literal(datetime.now(timezone.utc).replace(microsecond=0))


DECISIONS = ("approved", "rejected")


class InspectionPlanner:
    def __init__(self, store=None, *, solve=solve_aries, timeout=10):
        self.store = store if store is not None else FusekiPlanningStore()
        self.solve = solve
        self.timeout = timeout

    def generate(self, brief_revision_id, planning_snapshot_id):
        brief, snapshot = map(iri, (brief_revision_id, planning_snapshot_id))
        staging = one(self.store.staging_graphs_with(brief),
                      "Expected the brief revision in exactly one staging graph")
        graph = self.store.load(staging) + subclass_axioms(self.store.load(SCHEMA_GRAPH))
        mission = one(graph.subjects(UGV.documentedBy, brief),
                      "Expected one mission documented by this brief revision")

        intake, report = check_intake(graph, brief, profile=intake_profile(mission))
        intake_id = intake["report_integrity"]["record"]
        if intake["report_integrity"]["status"] != "conforms":
            raise ValueError("Intake report failed integrity validation")
        # The report and its brief -> report backlink stay with the submission.
        self.store.append(staging, report)
        result = {"brief_revision_id": str(brief), "planning_snapshot_id": str(snapshot),
                  "staging_graph": str(staging), "mission_id": str(mission),
                  "intake_report_id": intake_id}
        if intake["status"] != "conforms":
            return result | {"status": "blocked" if intake["status"] == "violations" else "error",
                             "findings": intake["findings"], "error": intake.get("error")}

        pinned = planning_input(graph, mission, brief, snapshot)
        model = mission_model(pinned, mission, snapshot)
        result["evidence"] = model["evidence"]
        if model["missing"]:
            return result | {"status": "blocked", "missing_inputs": model["missing"]}
        unmet = sorted(name for name, value in model["conditions"].items() if not value)
        if unmet:
            # Both tasks are needed to reach any objective area, so any unmet need is fatal.
            return result | {"status": "infeasible", "unmet_conditions": unmet,
                             "reason": "The snapshot does not satisfy the conditions the "
                                       "mission's tasks require."}
        problem = problem_for(model)
        try:
            solved = self.solve(problem, self.timeout)
        except TimeoutError:
            return result | {"status": "unresolved", "solver_status": "TIMEOUT"}
        result["solver_status"] = solved.status.name
        if solved.status.name == "UNSOLVABLE_PROVEN":
            return result | {"status": "infeasible"}
        if solved.status.name not in {"SOLVED_SATISFICING", "SOLVED_OPTIMALLY"} or solved.plan is None:
            return result | {"status": "unresolved"}
        steps = [" ".join([step.action.name, *map(str, step.actual_parameters)])
                 for step in solved.plan.actions]
        return self._draft(pinned, model, problem, steps, result, mission)

    def revise(self, candidate_version_id, steps):
        """Create a new version using the planning input saved with the earlier version."""
        previous = iri(candidate_version_id)
        graph = self.store.load(previous)
        if (previous, RDF.type, UGV.COAVersion) not in graph:
            raise ValueError("Unknown candidate version")
        parent = graph.value(previous, UGV.versionOf, any=False)
        mission = graph.value(None, UGV.hasCandidate, parent, any=False)
        brief = graph.value(previous, P.briefRevision, any=False)
        snapshot = graph.value(previous, UGV.planningBaseline, any=False)
        pinned = planning_input(graph, mission, brief, snapshot)
        model = mission_model(pinned, mission, snapshot)
        result = {"brief_revision_id": str(brief), "planning_snapshot_id": str(snapshot),
                  "staging_graph": str(graph.value(previous, P.stagingGraph, any=False)),
                  "mission_id": str(mission),
                  "intake_report_id": str(graph.value(previous, P.intakeReport, any=False)),
                  "evidence": model["evidence"]}
        return self._draft(pinned, model, problem_for(model), steps, result, mission,
                           previous, parent)

    def _draft(self, pinned, model, problem, steps, result, mission, previous=None, parent=None):
        actions = parse_steps(problem, steps)
        version = new_id()
        parent = parent or new_id()
        plan = URIRef(f"{version}#plan")
        snapshot = iri(result["planning_snapshot_id"])
        graph = Graph() + pinned
        graph.add((mission, UGV.hasCandidate, parent))
        graph.add((parent, RDF.type, UGV.CourseOfAction))
        graph.add((parent, UGV.hasVersion, version))
        graph.add((version, RDF.type, UGV.COAVersion))
        graph.add((version, UGV.versionOf, parent))
        graph.add((version, UGV.planningBaseline, snapshot))
        graph.add((version, UGV.specifiesPlan, plan))
        graph.add((version, P.briefRevision, iri(result["brief_revision_id"])))
        graph.add((version, P.intakeReport, iri(result["intake_report_id"])))
        graph.add((version, P.stagingGraph, iri(result["staging_graph"])))
        if previous:
            graph.add((version, P.revises, previous))
        graph.add((plan, RDF.type, UGV.Plan))
        graph.add((plan, UGV.planOfVersion, version))

        places = {name_of(place): place
                  for place in (STAGING, *model["areas"].values())}
        listed, before = [], None
        for position, (text, action) in enumerate(zip(steps, actions), 1):
            step = URIRef(f"{version}#step-{position}")
            args = [places[str(obj)] for obj in action.actual_parameters]
            graph.add((plan, UGV.containsStep, step))
            graph.add((step, UGV.stepOfPlan, plan))
            graph.add((step, UGV.stepId, Literal(f"step-{position}")))
            if before is not None:
                graph.add((step, UGV.dependsOn, before))
            if action.action.name == "move":
                graph.add((step, RDF.type, UGV.PlannedMovement))
                graph.add((step, UGV.usesSpecification, model["move_task"]))
                graph.add((step, UGV.movementOrigin, args[0]))
                graph.add((step, UGV.movementDestination, args[1]))
                label = f"Move from {name_of(args[0])} to {name_of(args[1])}"
            else:
                graph.add((step, RDF.type, UGV.PlannedObservation))
                graph.add((step, UGV.usesSpecification, model["observe_task"]))
                graph.add((step, UGV.observationSite, args[0]))
                label = f"Observe {name_of(args[0])}"
            listed.append({"position": position, "action": text, "label": label})
            before = step

        plan_status = validate_sequence(problem, actions)
        structure = validate_input(graph, "candidate", version)
        outcome = {"VALID": "pass", "INVALID": "violation"}.get(plan_status, "unresolved")
        checks = [{"check_name": "Sequential plan validation", "outcome": outcome,
                   "message": f"Unified Planning validator returned {plan_status}"}]
        for name, refs in model["evidence"].items():
            checks.append({"check_name": "Readiness", "outcome": "pass",
                           "message": f"{name} holds in snapshot reading {', '.join(refs)}; "
                                      "assumed to persist through the plan"})
        deadlines = sorted(graph.objects(mission, UGV.setsLimit), key=str)
        for limit in deadlines:
            checks.append({"check_name": "Completion deadline", "outcome": "unresolved",
                           "message": f"No duration estimates are modeled, so completion "
                                      f"against {limit} is unknown"})
        report = make_report("candidate", structure, checks)
        integrity = check_report(report)
        if integrity["status"] != "conforms":
            raise ValueError("Candidate report failed integrity validation")
        graph += report
        # One write publishes the candidate and its checked report together.
        self.store.save(version, graph)
        if structure["status"] == "error":
            status = "error"
        elif outcome == "violation" or structure["status"] == "violations":
            status = "invalid_candidate"
        else:
            status = "feasible" if outcome == "pass" else "unresolved"

        entry = Graph()
        entry.add((version, P.stagingGraph, iri(result["staging_graph"])))
        entry.add((version, P.mission, mission))
        entry.add((version, P.candidateStatus, Literal(status)))
        entry.add((version, P.reviewStatus, Literal("pending")))
        entry.add((version, P.createdAt, now()))
        if previous:
            entry.add((version, P.revises, previous))
        self.store.append(DRAFT_INDEX_GRAPH, entry)
        return result | {"status": status, "candidate_version_id": str(version), "steps": listed,
                         "candidate_report_id": integrity["record"], "plan_validation": plan_status,
                         "unresolved_checks": ["Completion deadline"] if deadlines else [],
                         "candidate_structure": structure}

    def decide(self, candidate_version_id, decision, decided_by, note=None):
        """Record a reviewer's decision. Approval copies the staging graph and the
        approved draft's own records (not its pinned input) into the active graph.
        An optional note is kept on the decision record as rdfs:comment."""
        version = iri(candidate_version_id)
        if decision not in DECISIONS:
            raise ValueError(f"Decision must be one of {DECISIONS}")
        if not isinstance(decided_by, str) or not decided_by.strip():
            raise ValueError("Name the reviewer who made the decision")
        index = self.store.load(DRAFT_INDEX_GRAPH)
        review = index.value(version, P.reviewStatus)
        if review is None:
            raise ValueError("Unknown candidate version")
        if str(review) != "pending":
            raise ValueError(f"This version was already {review}")

        draft = self.store.load(version)
        report = draft.value(version, UGV.hasCandidateReport, any=False)
        staging = index.value(version, P.stagingGraph, any=False)
        mission = index.value(version, P.mission, any=False)
        pinned = planning_input(draft, mission, draft.value(version, P.briefRevision),
                                draft.value(version, UGV.planningBaseline))
        if decision == "approved":
            failed = sorted({str(draft.value(r, UGV.checkName))
                             for r in draft.objects(report, UGV.containsResult)
                             if str(draft.value(r, UGV.outcome)) in {"violation", "error"}})
            if failed:
                raise ValueError(f"Cannot approve a candidate with failed checks: {failed}")
            current = self.store.load(staging) + subclass_axioms(self.store.load(SCHEMA_GRAPH))
            stale = pinned - current
            if stale:
                raise ValueError(f"The staging graph changed since this version was planned "
                                 f"({len(stale)} input triples differ). Generate a new draft.")

        record = new_id()
        decided = Graph()
        decided.add((record, RDF.type, UGV.ApprovalDecision))
        decided.add((record, UGV.reviewedVersion, version))
        decided.add((version, UGV.reviewedIn, record))
        decided.add((record, UGV.consideredReport, report))
        decided.add((record, UGV.decision, Literal(decision)))
        decided.add((record, UGV.decidedBy, Literal(decided_by.strip())))
        decided.add((record, UGV.decidedAt, now()))
        if note and note.strip():
            decided.add((record, RDFS.comment, Literal(note.strip())))
        self.store.append(version, decided)  # the draft keeps its review outcome
        if decision == "approved":
            # The pinned input repeats staging facts; leaving it out keeps the
            # subclass axioms in the schema graph and avoids stale duplicates.
            self.store.append(ACTIVE_GRAPH, self.store.load(staging) + (draft - pinned) + decided)
        index.set((version, P.reviewStatus, Literal(decision)))
        index.add((version, P.decision, record))
        self.store.save(DRAFT_INDEX_GRAPH, index)
        return {"candidate_version_id": str(version), "decision": decision,
                "decision_id": str(record), "staging_graph": str(staging),
                "active_graph": ACTIVE_GRAPH if decision == "approved" else None}


def main():
    import argparse
    import json
    import sys

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="generate a draft and validate it")
    generate.add_argument("brief_revision_id")
    generate.add_argument("planning_snapshot_id")
    revise = commands.add_parser("revise", help="validate a new version with edited steps")
    revise.add_argument("candidate_version_id")
    revise.add_argument("steps", nargs="*",
                        help='ordered steps such as "move Staging Alpha" or "observe Alpha"')
    decide = commands.add_parser("decide", help="approve or reject a pending version")
    decide.add_argument("candidate_version_id")
    decide.add_argument("decision", choices=DECISIONS)
    decide.add_argument("--by", required=True, help="reviewer name recorded as ugv:decidedBy")
    args = parser.parse_args()
    from unified_planning.environment import get_environment

    get_environment().credits_stream = sys.stderr
    planner = InspectionPlanner()
    if args.command == "generate":
        result = planner.generate(args.brief_revision_id, args.planning_snapshot_id)
    elif args.command == "revise":
        result = planner.revise(args.candidate_version_id, args.steps)
    else:
        result = planner.decide(args.candidate_version_id, args.decision, args.by)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
