"""Register brief revisions and commit verified extraction records as RDF.

Every uploaded revision gets its own self-contained staging graph,
urn:is2:graph:staging:<namespace>:<briefId>:r<revision>, holding:

- the MissionBrief record (briefId, revision) and the mission it documents,
  both from upload metadata;
- the source document (SHA-256, file name, media type) and its passages with
  paragraph IDs, headings, text and original locators, so evidence stays
  inspectable after later revisions;
- the METT-TC factor records the assertions point to;
- one extraction run record (model, prompt, decoding, raw output, rejections);
- the verified assertions, linked by ugv:supplies.

Revision rules:
- The same brief revision uploaded again with the same bytes is a retry: nothing
  is written twice. Assertion IRIs are also content-derived, so a repeated commit
  adds no triples.
- The same brief revision with different bytes raises RevisionConflict. A changed
  document needs a new revision number.
- A revision label (such as BriefA_R1) stated in the document must match the
  upload metadata, and may not be reused by another revision of the same brief.

Revision policy for assertion status:
- A verified string value is "active".
- A verified deadline is "active" when it parses to an explicit UTC date and time.
  Otherwise it is stored as an xsd:string with status "needsClarification" and the
  reason; intake counts only active assertions, so the deadline reads as missing.
- Earlier revisions are left as they are, in their own graphs. A new revision links
  to them with p:supersedes.

Operator review (briefs/review.py): an edited record stays with status "superseded",
a removed one with "withdrawn", and each operator value is its own assertion with
b:enteredBy "operator" and a sourceLocation that says so.

Extraction records (the run and its p: provenance) are kept apart from the ugv:
assertions, from records the mission builder derives, and from intake findings.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import re

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD

from briefs.extraction import parse_deadline
from briefs.fields import FIELD_BY_NAME, FIELDS
from briefs.review import OPERATOR
from kg.client import SCHEMA_GRAPH, STAGING_PREFIX, query, update
from planner.inspection import FusekiPlanningStore, intake_profile, subclass_axioms
from validation.checks import check_intake
from kg.namespaces import UGV

B = Namespace("urn:is2:brief-intake:")  # provenance terms, not ontology terms
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
ACTIVE, NEEDS_CLARIFICATION = "active", "needsClarification"
ASSERTION_CLASSES = {f.assertion_class for f in FIELDS} | {UGV.MissionAssertion}


class RevisionConflict(ValueError):
    """The upload contradicts a registered revision; a new revision number is needed."""


# Anchored at both ends: Pydantic matches `pattern` anywhere in the string.
SafeId = Annotated[str, StringConstraints(pattern="^" + SAFE_ID.pattern + "$")]


class Upload(BaseModel):
    """Metadata a person supplies with an uploaded brief (not read from the document).

    Validated on construction: every ID is 1-64 letters, digits, '.', '_' or '-',
    starting with a letter or digit, because IDs become part of IRIs and graph names.
    """
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)
    brief_id: SafeId
    revision: SafeId
    mission_id: SafeId
    revision_label: SafeId | None = None

    @model_validator(mode="after")
    def _label_is_safe(self):
        if not SAFE_ID.fullmatch(self.label):
            raise ValueError(f"Revision label {self.label!r} must be 1-64 letters, digits, . _ -")
        return self

    @property
    def label(self):
        return self.revision_label or f"{self.brief_id}_R{self.revision}"


@dataclass
class Registration:
    graph: str
    brief: URIRef
    mission: URIRef
    upload: Upload
    sha256: str
    existing: bool  # this exact revision and document were already registered
    assertions_before: int  # brief assertions in the graph before registration
    supersedes: list = field(default_factory=list)


def brief_iri(brief_id, revision, namespace="brief"):
    """One IRI per submitted revision. The namespace is part of it, so an evaluation
    run and a pipeline run of the same revision never share a brief record (the
    planner requires each brief revision in exactly one staging graph)."""
    return URIRef(f"urn:is2:brief:{namespace}:{brief_id}:r{revision}")


def mission_iri(mission_id):
    return URIRef(f"urn:is2:mission:{mission_id}")


def factor_iri(factor_name):
    return URIRef(f"urn:is2:mettc:{factor_name}")


def passage_iri(brief, paragraph):
    return URIRef(f"{brief}:p{paragraph}")


def staging_graph(upload, namespace="brief"):
    return f"{STAGING_PREFIX}{namespace}:{upload.brief_id}:r{upload.revision}"


def source_location(upload, paragraph):
    """Same form as the Scenario 1 individuals: 'BriefA_R1, paragraph 5'."""
    return f"{upload.label}, paragraph {paragraph}"


def now():
    return Literal(datetime.now(timezone.utc).replace(microsecond=0))


def assertion_count(graph, brief=None):
    """Brief assertions in a graph, optionally only those a brief revision supplies."""
    nodes = {s for cls in ASSERTION_CLASSES for s in graph.subjects(RDF.type, cls)}
    if brief is not None:
        nodes &= set(graph.objects(brief, UGV.supplies))
    return len(nodes)


class FusekiBriefStore(FusekiPlanningStore):
    def graphs(self, prefix):
        rows = query(f"""SELECT DISTINCT ?g WHERE {{
  GRAPH ?g {{ ?s ?p ?o }} FILTER(STRSTARTS(STR(?g), {json.dumps(prefix)}))
}}""")["results"]["bindings"]
        return sorted(row["g"]["value"] for row in rows)

    def drop(self, graph):
        """Delete a named graph (briefs/clear.py)."""
        update(f"DROP SILENT GRAPH <{URIRef(graph)}>")


class MemoryBriefStore:
    """Named graphs in memory with the FusekiBriefStore methods (tests, dry runs)."""

    def __init__(self, records=None):
        self.records = {str(k): v for k, v in (records or {}).items()}

    def graphs(self, prefix):
        return sorted(name for name in self.records if name.startswith(prefix))

    def staging_graphs_with(self, brief):
        return [URIRef(name) for name in self.graphs(STAGING_PREFIX)
                if (brief, RDF.type, UGV.MissionBrief) in self.records[name]]

    def load(self, graph):
        return Graph() + self.records.get(str(graph), Graph())

    def save(self, graph, data):
        self.records[str(graph)] = Graph() + data

    def drop(self, graph):
        self.records.pop(str(graph), None)

    def append(self, graph, data):
        self.records.setdefault(str(graph), Graph())
        self.records[str(graph)] += data


def register(store, parsed, upload, namespace="brief"):
    """Register one uploaded revision and its passages. Idempotent for a retry."""
    # The Upload model validated its own IDs; the namespace comes from the caller.
    if not isinstance(namespace, str) or not SAFE_ID.fullmatch(namespace):
        raise ValueError(f"Namespace {namespace!r} must be 1-64 letters, digits, . _ -")
    if parsed.stated_revision and parsed.stated_revision != upload.label:
        raise RevisionConflict(f"The document states revision {parsed.stated_revision!r} "
                               f"but was uploaded as {upload.label!r} (Brief ID + '_R' + "
                               "Revision, unless a revision label is given). Enter "
                               f"{parsed.stated_revision!r} as the revision label, or fix "
                               "the Brief ID and Revision.")

    graph_name = staging_graph(upload, namespace)
    brief = brief_iri(upload.brief_id, upload.revision, namespace)
    mission = mission_iri(upload.mission_id)
    current = store.load(graph_name)
    registered = current.value(brief, B.documentHash)
    if registered is not None:
        if str(registered) != parsed.sha256:
            raise RevisionConflict(
                f"{upload.label} is already registered with document {str(registered)[:12]}; "
                f"this upload is {parsed.sha256[:12]}. Upload a changed document as a new "
                "revision.")
        return Registration(graph_name, brief, mission, upload, parsed.sha256, True,
                            assertion_count(current, brief))

    supersedes = []
    for other_name in store.graphs(f"{STAGING_PREFIX}{namespace}:{upload.brief_id}:r"):
        if other_name == graph_name:
            continue
        other = store.load(other_name)
        for other_brief in other.subjects(RDF.type, UGV.MissionBrief):
            if str(other.value(other_brief, UGV.briefId)) != upload.brief_id:
                continue
            if str(other.value(other_brief, B.revisionLabel)) == upload.label:
                raise RevisionConflict(f"Revision label {upload.label!r} is already used by "
                                       f"{other_brief}")
            supersedes.append(other_brief)

    data = Graph()
    data.bind("ugv", UGV)
    data.bind("b", B)
    document = URIRef(f"urn:sha256:{parsed.sha256}")
    data.add((brief, RDF.type, UGV.MissionBrief))
    data.add((brief, UGV.briefId, Literal(upload.brief_id, datatype=XSD.string)))
    data.add((brief, UGV.revision, Literal(upload.revision, datatype=XSD.string)))
    data.add((brief, B.revisionLabel, Literal(upload.label)))
    data.add((brief, B.documentHash, Literal(parsed.sha256)))
    data.add((brief, B.sourceDocument, document))
    data.add((brief, B.registeredAt, now()))
    for earlier in supersedes:
        data.add((brief, B.supersedes, earlier))
    data.add((document, RDF.type, B.SourceDocument))
    data.add((document, B.fileName, Literal(parsed.file_name)))
    data.add((document, B.mediaType, Literal(parsed.media_type)))
    data.add((document, B.labeledParagraphs, Literal(parsed.labeled)))
    for passage in parsed.passages:
        node = passage_iri(brief, passage.paragraph)
        data.add((node, RDF.type, B.Passage))
        data.add((node, B.passageOf, brief))
        data.add((node, B.paragraphId, Literal(passage.paragraph)))
        data.add((node, B.text, Literal(passage.body)))
        data.add((node, B.locator, Literal(passage.locator)))
        if passage.heading:
            data.add((node, B.heading, Literal(passage.heading)))
    data.add((mission, RDF.type, UGV.Mission))
    data.add((mission, UGV.missionId, Literal(upload.mission_id, datatype=XSD.string)))
    data.add((mission, UGV.documentedBy, brief))
    for spec in FIELDS:
        factor = factor_iri(spec.factor_name)
        data.add((factor, RDF.type, UGV.METTCFactor))
        data.add((factor, UGV.factorName, Literal(spec.factor_name, datatype=XSD.string)))
    before = assertion_count(current)
    store.append(graph_name, data)
    return Registration(graph_name, brief, mission, upload, parsed.sha256, False, before,
                        supersedes)


def typed_value(spec, value):
    """Apply the declared datatype and the revision policy -> (literal, status, note)."""
    if spec.datatype == XSD.dateTime:  # deadline and start time
        parsed, reason = parse_deadline(value)
        if parsed is None:
            return Literal(value, datatype=XSD.string), NEEDS_CLARIFICATION, reason
        return Literal(parsed), ACTIVE, None
    if spec.datatype != XSD.string:
        raise ValueError(f"No typing rule for {spec.name} ({spec.datatype})")
    return Literal(value, datatype=XSD.string), ACTIVE, None


def assertion_iri(brief, record):
    key = json.dumps([str(brief), record.field, record.paragraph, record.evidence, record.value])
    return URIRef(f"urn:is2:assertion:{hashlib.sha256(key.encode()).hexdigest()[:32]}")


def operator_iri(brief, entry):
    key = json.dumps([str(brief), "operator", entry.field, entry.id, entry.value])
    return URIRef(f"urn:is2:assertion:{hashlib.sha256(key.encode()).hexdigest()[:32]}")


def commit(store, registration, extraction, server=None, review=None):
    """Write the run record and verified assertions once per revision.

    Returns {"committed": bool, "assertions": [...], "clarifications": [...]}. A
    revision that already supplies assertions is left untouched (retry or resume).

    With a `review` (briefs.review.Review), an extracted record the operator edited
    is kept with status "superseded", one they removed with status "withdrawn", and
    each operator value is written as its own assertion (b:enteredBy "operator",
    b:replaces the record it edits). Every field the operator confirmed is recorded.
    """
    current = store.load(registration.graph)
    existing = sorted(map(str, current.objects(registration.brief, UGV.supplies)))
    if existing:
        return {"committed": False, "assertions": existing, "clarifications": [],
                "run": str(current.value(None, B.extractionOf, registration.brief))}

    data = Graph()
    run = URIRef(f"{registration.brief}:extraction:{extraction['prompt_sha256'][:12]}")
    response = extraction["response"]
    verification = extraction["verification"]
    data.add((run, RDF.type, B.ExtractionRun))
    data.add((run, B.extractionOf, registration.brief))
    data.add((run, B.model, Literal(extraction["model"])))
    data.add((run, B.promptVersion, Literal(extraction["prompt_version"])))
    data.add((run, B.promptSha256, Literal(extraction["prompt_sha256"])))
    data.add((run, B.request, Literal(json.dumps(response.get("request", {}), sort_keys=True))))
    data.add((run, B.rawOutput, Literal(response["content"])))
    data.add((run, B.verification, Literal(json.dumps(verification.as_dict(), sort_keys=True))))
    data.add((run, B.coverage, Literal(json.dumps(extraction.get("coverage", {}), sort_keys=True))))
    data.add((run, B.committedAt, now()))
    for key, value in (server or {}).items():
        data.add((run, B[key], Literal(value)))

    assertions, clarifications = [], []
    upload = registration.upload

    def add_assertion(node, spec, value, location, paragraph, evidence, status=None):
        literal, typed_status, note = typed_value(spec, value)
        status = status or typed_status
        data.add((registration.brief, UGV.supplies, node))
        data.add((node, RDF.type, spec.assertion_class))
        data.add((node, UGV.isAbout, registration.mission))
        data.add((node, UGV.concernsFactor, factor_iri(spec.factor_name)))
        data.add((node, UGV.field, Literal(spec.name, datatype=XSD.string)))
        data.add((node, UGV.typedValue, literal))
        data.add((node, UGV.sourceLocation, Literal(location, datatype=XSD.string)))
        data.add((node, UGV.assertionStatus, Literal(status, datatype=XSD.string)))
        if evidence:
            data.add((node, B.evidence, Literal(evidence)))
        if paragraph is not None:
            data.add((node, B.fromPassage, passage_iri(registration.brief, paragraph)))
        if note and status == NEEDS_CLARIFICATION:
            data.add((node, B.clarificationNeeded, Literal(note)))
            clarifications.append({"assertion": str(node), "field": spec.name,
                                   "value": value, "reason": note, "source": location})
        assertions.append(str(node))

    replacements = {}
    for index, record in enumerate(verification.accepted):
        spec = FIELD_BY_NAME[record.field]
        node = assertion_iri(registration.brief, record)
        status, replacement = review.outcome(index) if review else ("active", None)
        add_assertion(node, spec, record.value, source_location(upload, record.paragraph),
                      record.paragraph, record.evidence,
                      status=None if status == "active" else status)
        data.add((node, B.extractedBy, run))
        if replacement is not None:
            replacements[replacement.id] = node

    if review is not None:
        reviewed = URIRef(f"{registration.brief}:review")
        data.add((reviewed, RDF.type, B.OperatorReview))
        data.add((reviewed, B.reviewOf, registration.brief))
        data.add((reviewed, B.reviewedBy, Literal(OPERATOR)))
        data.add((reviewed, B.committedAt, now()))
        for name in review.confirmed:
            data.add((reviewed, B.confirmedField, Literal(name)))
        edited = [e for e in review.entries if e.edited] + review.operator_entries()
        for entry in edited:
            spec = FIELD_BY_NAME[entry.field]
            node = operator_iri(registration.brief, entry)
            location = ("Operator entry" if entry.paragraph is None else
                        f"Operator entry; see {source_location(upload, entry.paragraph)}")
            add_assertion(node, spec, entry.value, location, entry.paragraph, entry.evidence)
            data.add((node, B.enteredBy, Literal(OPERATOR)))
            data.add((node, B.enteredIn, reviewed))
            if entry.id in replacements:
                data.add((node, B.replaces, replacements[entry.id]))
                data.add((replacements[entry.id], B.supersededBy, node))
    store.append(registration.graph, data)
    return {"committed": True, "assertions": sorted(assertions),
            "clarifications": clarifications, "run": str(run)}


def schema_axioms(store):
    return subclass_axioms(store.load(SCHEMA_GRAPH))


def intake(store, registration):
    """Run the planner's intake check on the revision (not persisted here)."""
    graph = store.load(registration.graph) + schema_axioms(store)
    return check_intake(graph, registration.brief, profile=intake_profile(registration.mission))
