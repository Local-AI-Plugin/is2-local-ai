"""Operator review of extracted brief values, between verify and stage.

The pipeline pauses after verify when a run asks for review. Nothing is written to
the knowledge graph while it is paused: the operator's edits and confirmations live
in a review record (review.json beside the extraction record), and every change
re-runs the intake check on an in-memory copy of what stage would commit.

Review rules:
- Each verified record becomes an entry the operator can edit, revert or remove.
  The operator can also add a value to a field, for a field the model missed.
- Every field must be confirmed, edited or not. Any change to a field's entries
  clears that field's confirmation.
- Commit is locked until every field is confirmed and the preview has no blocking
  result: an intake violation or error, or a blocking mission builder finding.
  Unresolved checks and values that need clarification do not block.

At commit, stage writes the extracted records as before, except that an edited one
is kept with status "superseded" and a removed one with status "withdrawn", and
each operator value becomes its own assertion marked as entered by the operator.
Intake and the mission builder count only "active" assertions.
"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path

from briefs.fields import EXTRACTED_FIELDS, FIELD_BY_NAME

OPERATOR = "operator"


class ReviewError(ValueError):
    """The requested review change is not allowed."""


@dataclass
class Entry:
    id: str
    field: str
    value: str
    origin: str                   # "extracted" or "operator"
    paragraph: int | None = None  # source paragraph (context for an operator value)
    evidence: str | None = None   # source sentence(s)
    extracted: str | None = None  # the verified value, for an extracted entry
    removed: bool = False

    @property
    def edited(self):
        return self.origin == "extracted" and not self.removed and self.value != self.extracted


@dataclass
class Review:
    revision: str
    entries: list[Entry] = field(default_factory=list)
    confirmed: list[str] = field(default_factory=list)
    committed: bool = False
    updated_at: str = ""

    # Persistence ---------------------------------------------------------------------

    @classmethod
    def from_extraction(cls, record):
        """Start a review from a verified extraction record (extraction.json)."""
        entries = [Entry(id=f"e{index}", field=item["field"], value=item["value"],
                         origin="extracted", paragraph=item["paragraph"],
                         evidence=item["evidence"], extracted=item["value"])
                   for index, item in enumerate(record["verification"]["accepted"])]
        return cls(revision=record["revision"], entries=entries, updated_at=stamp())

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        data["entries"] = [Entry(**e) for e in data["entries"]]
        return cls(**data)

    def save(self, path):
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    # Changes -------------------------------------------------------------------------

    def entry(self, entry_id):
        for entry in self.entries:
            if entry.id == entry_id:
                return entry
        raise ReviewError(f"Unknown entry {entry_id!r}")

    def _changed(self, field_name):
        if self.committed:
            raise ReviewError("This review was already committed")
        if field_name in self.confirmed:
            self.confirmed.remove(field_name)
        self.updated_at = stamp()

    def edit(self, entry_id, value):
        entry = self.entry(entry_id)
        value = clean(value)
        if entry.removed:
            raise ReviewError("Restore the entry before editing it")
        self._changed(entry.field)
        entry.value = value

    def revert(self, entry_id):
        entry = self.entry(entry_id)
        if entry.origin != "extracted":
            raise ReviewError("Only an extracted entry can be reverted")
        self._changed(entry.field)
        entry.value, entry.removed = entry.extracted, False

    def add(self, field_name, value):
        if field_name not in FIELD_BY_NAME:
            raise ReviewError(f"Unknown field {field_name!r}")
        value = clean(value)
        self._changed(field_name)
        number = 1 + max((int(e.id[1:]) for e in self.entries if e.origin == OPERATOR),
                         default=0)
        entry = Entry(id=f"o{number}", field=field_name, value=value, origin=OPERATOR)
        self.entries.append(entry)
        return entry

    def remove(self, entry_id):
        entry = self.entry(entry_id)
        self._changed(entry.field)
        if entry.origin == OPERATOR:
            self.entries.remove(entry)
        else:
            entry.removed = True

    def confirm(self, field_name, confirmed=True):
        if field_name not in FIELD_BY_NAME:
            raise ReviewError(f"Unknown field {field_name!r}")
        if self.committed:
            raise ReviewError("This review was already committed")
        if confirmed and field_name not in self.confirmed:
            self.confirmed.append(field_name)
        elif not confirmed and field_name in self.confirmed:
            self.confirmed.remove(field_name)
        self.updated_at = stamp()

    # What stage commits --------------------------------------------------------------

    def unconfirmed(self):
        return [f.name for f in EXTRACTED_FIELDS if f.name not in self.confirmed]

    def outcome(self, extracted_index):
        """What happens to the verified record at this index: (status, replacement)."""
        entry = self.entry(f"e{extracted_index}")
        if entry.removed:
            return "withdrawn", None
        if entry.edited:
            return "superseded", entry
        return "active", None

    def operator_entries(self):
        return [e for e in self.entries if e.origin == OPERATOR]


def clean(value):
    if not isinstance(value, str) or not value.strip():
        raise ReviewError("A value cannot be empty; remove the entry instead")
    return value.strip()


def stamp():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# Preview -------------------------------------------------------------------------------

BLOCKING_OUTCOMES = {"violation", "error"}


def preview(store, registration, extraction, review, snapshot, inputs):
    """Run commit, mission derivation and the intake check on an in-memory copy.

    Returns the same results the generate step would persist, without writing to
    `store`. `extraction` is the record stage commits (with StoredVerification).
    """
    from rdflib import URIRef

    from briefs.mission import stage_mission
    from briefs.rdf import MemoryBriefStore, commit, intake
    from briefs.reports import results
    from kg.client import SCHEMA_GRAPH

    copy = MemoryBriefStore({registration.graph: store.load(registration.graph),
                             SCHEMA_GRAPH: store.load(SCHEMA_GRAPH)})
    committed = commit(copy, registration, extraction, review=review)
    findings, _ = stage_mission(copy, registration, URIRef(snapshot), inputs)
    outcome, report = intake(copy, registration)
    node = outcome["report_integrity"].get("record")
    rows = [{"check": check, "outcome": result, "explanation": explanation, "detail": detail}
            for check, result, explanation, detail in results(report, URIRef(node))] if node else []
    if not node:  # the report itself failed its integrity check
        rows.append({"check": "Intake structure", "outcome": "error",
                     "explanation": outcome.get("error", "Intake check failed"), "detail": ""})
    blocking = [r for r in rows if r["outcome"] in BLOCKING_OUTCOMES]
    blocking += [{"check": "Mission builder", "outcome": "violation",
                  "explanation": f["message"], "detail": f["kind"]}
                 for f in findings if f["blocking"]]
    return {"intake_status": outcome["status"], "results": rows,
            "builder_findings": findings, "clarifications": committed["clarifications"],
            "blocking": blocking}


def gate(review, checked):
    """Whether commit is allowed, and why not."""
    reasons = []
    if checked["blocking"]:
        n = len(checked["blocking"])
        reasons.append(f"Fix {n} blocking result{'s' if n != 1 else ''}")
    unconfirmed = review.unconfirmed()
    if unconfirmed:
        n = len(unconfirmed)
        reasons.append(f"Confirm {n} more field{'s' if n != 1 else ''}")
    if review.committed:
        reasons.append("Already committed")
    return {"locked": bool(reasons), "reasons": reasons}
