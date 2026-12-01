"""Local SHACL validation of one submitted revision or one draft at a time."""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pyshacl import validate
from rdflib import BNode, Graph, Literal, Namespace, RDF, RDFS, SH, URIRef, XSD

UGV = Namespace("https://example.org/is2/ugv-mission-planning#")
V = Namespace("urn:is2:validation:")
SHAPE_DIR = Path(__file__).resolve().parent
STAGES = {"intake": V.Intake, "candidate": V.Candidate, "report": V.Report}

# Links followed from the submitted draft. Each link names the links followed from the
# record it reaches, so records are collected by position even when their type is wrong.
DRAFT_LINKS = (UGV.versionOf, UGV.specifiesPlan, UGV.planningBaseline)
CANDIDATE_LINKS = {
    UGV.specifiesPlan: (UGV.planOfVersion, UGV.containsStep),
    UGV.planningBaseline: (UGV.snapshotOf,),
    UGV.containsStep: (UGV.stepOfPlan, UGV.usesSpecification),
    UGV.usesSpecification: (UGV.hasRequirement, UGV.hasPrerequisite),
    UGV.hasRequirement: (UGV.requiresCapability, UGV.hasReadinessCondition),
    UGV.hasPrerequisite: (UGV.requiresState,),
}
# Inbound links that the candidate shapes compare through sh:inversePath.
CANDIDATE_BACKLINKS = {UGV.specifiesPlan: UGV.specifiesPlan, UGV.containsStep: UGV.containsStep}


def iri(value):
    if not isinstance(value, str) or not urlsplit(value).scheme:
        raise ValueError("An absolute RDF IRI is required")
    return URIRef(value)


@dataclass(frozen=True)
class FieldRule:
    requirement: str
    subject: str
    field: str
    category: str
    datatype: str
    source_required: bool = True
    single_valued: bool = False


def intake_graph(graph, revision):
    scoped = Graph()
    assertions = set(graph.objects(revision, UGV.supplies))
    scoped += graph.triples((revision, None, None))
    for assertion in assertions:
        for predicate in (RDF.type, UGV.isAbout, UGV.concernsFactor, UGV.field,
                          UGV.typedValue, UGV.sourceLocation, UGV.assertionStatus):
            for value in graph.objects(assertion, predicate):
                # RDF 1.1 treats plain strings and explicit xsd:string alike.
                if predicate in (UGV.field, UGV.assertionStatus) and (
                    isinstance(value, Literal) and value.datatype == XSD.string
                ):
                    value = Literal(str(value))
                scoped.add((assertion, predicate, value))
        for predicate in (UGV.isAbout, UGV.concernsFactor):
            for node in graph.objects(assertion, predicate):
                scoped += graph.triples((node, RDF.type, None))
    scoped += graph.triples((None, RDFS.subClassOf, None))
    return scoped


def candidate_graph(graph, version):
    """Copy only the submitted draft and the records it references.

    Other drafts, plans, and tasks in the same graph cannot add findings to this
    draft's report, and their links cannot satisfy this draft's requirements.
    """
    scoped = Graph()
    scoped += graph.triples((version, RDF.type, None))
    scoped += graph.triples((None, UGV.hasVersion, version))
    pending, seen = [(version, DRAFT_LINKS)], set()
    while pending:
        node, links = pending.pop()
        if (node, links) in seen:
            continue
        seen.add((node, links))
        for link in links:
            for value in graph.objects(node, link):
                scoped.add((node, link, value))
                scoped += graph.triples((value, RDF.type, None))
                if link in CANDIDATE_BACKLINKS:
                    scoped += graph.triples((None, CANDIDATE_BACKLINKS[link], value))
                pending.append((value, CANDIDATE_LINKS.get(link, ())))
    scoped += graph.triples((None, RDFS.subClassOf, None))
    return scoped


def property_shape(shapes, node, path, **constraints):
    prop = BNode()
    shapes.add((node, SH.property, prop))
    shapes.add((prop, SH.path, path))
    for name, value in constraints.items():
        shapes.add((prop, SH[name], value))
    return prop


def add_profile_shapes(shapes, graph, revision, profile):
    missing = {}
    conflicts = []
    for rule in profile:
        if not isinstance(rule.field, str) or not rule.field.strip():
            raise ValueError("An intake rule requires a nonempty field name")
        if not isinstance(rule.source_required, bool) or not isinstance(rule.single_valued, bool):
            raise ValueError("Intake rule flags must be booleans")
        requirement, subject, category, datatype = map(
            iri, (rule.requirement, rule.subject, rule.category, rule.datatype)
        )
        field = Literal(rule.field)
        active = [
            assertion for assertion in graph.objects(revision, UGV.supplies)
            if (assertion, UGV.field, field) in graph
            and (assertion, UGV.isAbout, subject) in graph
            and (assertion, UGV.assertionStatus, Literal("active")) in graph
        ]

        # Count active assertions by field and subject. Validate their content
        # independently so malformed values produce specific property findings.
        match = BNode()
        property_shape(shapes, match, UGV.field, hasValue=field)
        property_shape(shapes, match, UGV.isAbout, hasValue=subject)
        property_shape(shapes, match, UGV.assertionStatus, hasValue=Literal("active"))
        prop = property_shape(shapes, V.Intake, UGV.supplies,
                              qualifiedValueShape=match, qualifiedMinCount=Literal(1),
                              message=Literal(f"Missing required field {rule.field}"))
        missing[prop] = {"kind": "missing_field", "requirement": str(requirement),
                         "subject": str(subject), "field": rule.field}

        if active:
            shape = BNode()
            shapes.add((shape, RDF.type, SH.NodeShape))
            shapes.add((shape, SH["class"], category))
            for assertion in active:
                shapes.add((shape, SH.targetNode, assertion))
            property_shape(shapes, shape, UGV.typedValue, datatype=datatype)
            if rule.source_required:
                property_shape(shapes, shape, UGV.sourceLocation, minCount=Literal(1))

        if rule.single_valued:
            values = {assertion: set(graph.objects(assertion, UGV.typedValue))
                      for assertion in active}
            distinct = set().union(*values.values())
            if len(values) > 1 and len(distinct) > 1:
                conflicts.append({
                    "kind": "assertion_conflict", "focus_node": str(revision),
                    "path": str(UGV.typedValue), "severity": str(SH.Violation),
                    "message": f"Conflicting active values for {rule.field}",
                    "assertions": sorted(a.n3() for a, terms in values.items() if terms),
                })
    return missing, conflicts


def validate_input(data, stage, record, *, profile=None, shape_dir=SHAPE_DIR):
    """Validate one record from an RDFLib graph or inline Turtle.

    `stage` is "intake" (a brief revision), "candidate" (a draft COA version), or
    "report" (a generated validation report, before it is persisted). Intake and
    candidate input are scoped to the submitted record before validation.
    """
    try:
        root = STAGES[stage]
        record = iri(record)
        if not isinstance(data, (Graph, str)):
            raise TypeError("Input must be an RDFLib graph or inline Turtle")
        graph = data if isinstance(data, Graph) else Graph().parse(data=data, format="turtle")
        shapes = Graph().parse(Path(shape_dir) / f"{stage}_shapes.ttl", format="turtle")
        if (root, RDF.type, SH.NodeShape) not in shapes:
            raise ValueError(f"Missing {stage} root shape")
        shapes.add((root, SH.targetNode, record))
        missing, findings = {}, []
        if stage == "intake":
            if profile is None:
                raise ValueError("An intake profile is required")
            graph = intake_graph(graph, record)
            missing, findings = add_profile_shapes(shapes, graph, record, profile)
        elif stage == "candidate":
            graph = candidate_graph(graph, record)
        conforms, report, _ = validate(graph, shacl_graph=shapes, inference="none",
                                        meta_shacl=True, do_owl_imports=False)
        if not isinstance(report, Graph):
            raise ValueError(str(report))
        for result in report.subjects(RDF.type, SH.ValidationResult):
            finding = {}
            for key, predicate in (("focus_node", SH.focusNode), ("path", SH.resultPath),
                                   ("severity", SH.resultSeverity)):
                value = report.value(result, predicate)
                if value is not None:
                    finding[key] = str(value) if isinstance(value, URIRef) else value.n3()
            finding["message"] = " ".join(sorted(map(str, report.objects(result, SH.resultMessage))))
            finding.update(missing.get(report.value(result, SH.sourceShape), {}))
            findings.append(finding)
        return {"status": "conforms" if conforms and not findings else "violations",
                "record": str(record), "findings": findings}
    except Exception as exc:
        return {"status": "error", "record": str(record), "findings": [],
                "error": f"{type(exc).__name__}: {exc}"[:1000]}
