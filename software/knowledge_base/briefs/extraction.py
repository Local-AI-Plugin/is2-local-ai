"""Extract the six brief fields with a local model and verify every record against
the parsed passages before anything is committed.

The extractor sees only a fixed instruction and the passages of the one revision
being processed. It has no retrieval tool and no access to the Scenario 1
individuals, other revisions or answer keys.

Prompt versions (all return, after regrouping, the six BriefExtraction fields):
  v1  The handoff prompt, verbatim. Field-first JSON; the brief as "[n] Heading" + body.
  v2  Field-first JSON with field definitions taken from the ontology and use case,
      numbered rules and one worked example on an unrelated brief.
  v3  Sentence-first (default). The brief is shown as "## Paragraph n: Heading"
      headers with one sentence per line. The model returns every sentence in order
      with the fields it fits (a constrained enum) and, for a deadline, the copied
      date and time. regroup() turns that into the six fields deterministically.
      Frozen after tuning; see docs/testing/brief-extraction-results.md.
  v4  v3 plus the optional missionStartTime field (default). Start and departure
      times get their own label and copied `start` words instead of being read as
      deadlines. v1-v3 are kept unchanged so their recorded results reproduce.

Inference goes through Ollama /api/chat (the rag.py entry point) with the Pydantic
response schema as `format`, thinking off, temperature 0 and seed 42.

The same call runs on the RK3588 NPU through models/rkllm_server.py (set OLLAMA_URL to
it and pass its --name as the model; start it with --context 4096 to match num_ctx).
RKLLM cannot apply `format`, so the output is unconstrained: json_payload() takes the
JSON object out of any wrapping, and verify() checks everything as usual.
"""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

from pydantic import ValidationError

from briefs.documents import normalize
from briefs.fields import (DEADLINE, EXTRACTED_FIELDS, FIELD_BY_NAME, FIELDS, START_TIME,
                          TIME_FIELDS, BriefExtraction, Entry, SentenceLabels, SentenceLabelsV4,
                          response_schema)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rag"))
import rag  # noqa: E402  (shared Ollama helpers: post, server_info, can_think)

DEFAULT_MODEL = "qwen3.5:2b-q4_K_M"
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 1024}

FIELD_DEFINITIONS = """- objectives: what the mission must achieve. Areas to observe or inspect, work to do, and returning or coming back to a place.
- enemyActivity: enemies, hostile forces or threats, including a sentence saying there are none or none are modeled.
- terrain: the ground and the weather. Surfaces, slopes, mud, routes, obstacles, rain, visibility.
- support: vehicles, cameras, sensors, equipment or people that are available or unavailable.
- missionCompletionDeadline: the time by which the whole mission must be finished, with words such as "by", "no later than" or "must be complete". A time when something starts or departs is not a deadline.
- civilInfrastructure: civilians, the public, traffic, buildings, roads, utilities, or access to the site."""

PROMPT_V1 = """Extract statements from the supplied brief. Return one JSON object.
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
as separate entries in document order. Use only the supplied text. Return JSON only."""

PROMPT_V2 = f"""You sort the sentences of a mission brief into six fields and return one JSON object.

The fields:
{FIELD_DEFINITIONS}

Rules:
1. Each passage begins with its paragraph ID in square brackets, such as [3]. Put that number in "paragraph".
2. "evidence" is one whole sentence copied exactly from the passage. Never copy the heading line. Never shorten, reword or fix it.
3. "value": for missionCompletionDeadline, copy only the date and time expression from the evidence, exactly as written. For every other field, copy the evidence sentence again.
4. A sentence can fit more than one field. Add it to every field it fits.
5. Keep sentences that state an absence, such as "No hostile activity is reported." Keep every name, number and word such as no, not, only or all.
6. If two sentences give different values for the same field, keep both entries in document order. Do not choose one.
7. If no sentence fits a field, return [] for that field. Do not guess and do not use outside knowledge."""

PROMPT_V3 = f"""You label every sentence of a mission brief with the fields it belongs to. Return one JSON object.

The fields:
{FIELD_DEFINITIONS}

How to work:
1. The brief is split into paragraphs. Each paragraph starts with a header line such as "## Paragraph 3" or "## Paragraph 3: Terrain". The header is not a sentence. Never return it.
2. Under each header, every line is one sentence. Go through the sentences in order and return one entry for every sentence: {{"paragraph": the number in its header, "evidence": the sentence copied exactly, "fields": [...], "deadline": ...}}.
3. "fields" lists every field the sentence fits. Nearly every sentence fits at least one field, and some fit two. Use [] only for a sentence that fits none of the six, such as a start time.
4. If "fields" contains missionCompletionDeadline, "deadline" is only the date and time words copied from the sentence. Otherwise "deadline" is "".
5. Copy every word. Keep names, numbers, and words such as no, not, only and all.
6. Use only the brief."""

# Worked examples use an unrelated harbour brief: no Scenario 1 names or sentences.
EXAMPLE_V2 = ("""[1] Task
Inspect Pier 4 and return to the dock.

[2] Threats
No hostile activity is reported.

[3] Conditions
Light rain is expected after 09:00.

[4] Schedule
Departure is at 08:30 UTC. All work must be finished by 2027-03-02T11:00:00Z.

[5] Equipment
Boat07 is available. The sonar unit is not available.""", {
    "objectives": [{"paragraph": 1, "evidence": "Inspect Pier 4 and return to the dock.",
                    "value": "Inspect Pier 4 and return to the dock."}],
    "enemyActivity": [{"paragraph": 2, "evidence": "No hostile activity is reported.",
                       "value": "No hostile activity is reported."}],
    "terrain": [{"paragraph": 3, "evidence": "Light rain is expected after 09:00.",
                 "value": "Light rain is expected after 09:00."}],
    "support": [{"paragraph": 5, "evidence": "Boat07 is available.",
                 "value": "Boat07 is available."},
                {"paragraph": 5, "evidence": "The sonar unit is not available.",
                 "value": "The sonar unit is not available."}],
    "missionCompletionDeadline": [
        {"paragraph": 4, "evidence": "All work must be finished by 2027-03-02T11:00:00Z.",
         "value": "2027-03-02T11:00:00Z"}],
    "civilInfrastructure": [],
})

EXAMPLE_V3 = ("""## Paragraph 1
Pier 4 must be photographed, and the boat must return to the dock.
The boat departs at 08:30 UTC on 2 March 2027.

## Paragraph 2: Conditions
Light rain is expected, and the pier deck is slippery.
No hostile activity is reported.

## Paragraph 3: Resources and limits
Boat07 is available, but the sonar unit is not.
The harbour stays open to ferry traffic.
All work must be finished by 11:00 UTC on 2 March 2027.""", {"sentences": [
    {"paragraph": 1, "evidence": "Pier 4 must be photographed, and the boat must return to the dock.",
     "fields": ["objectives"], "deadline": ""},
    {"paragraph": 1, "evidence": "The boat departs at 08:30 UTC on 2 March 2027.",
     "fields": [], "deadline": ""},
    {"paragraph": 2, "evidence": "Light rain is expected, and the pier deck is slippery.",
     "fields": ["terrain"], "deadline": ""},
    {"paragraph": 2, "evidence": "No hostile activity is reported.",
     "fields": ["enemyActivity"], "deadline": ""},
    {"paragraph": 3, "evidence": "Boat07 is available, but the sonar unit is not.",
     "fields": ["support"], "deadline": ""},
    {"paragraph": 3, "evidence": "The harbour stays open to ferry traffic.",
     "fields": ["civilInfrastructure"], "deadline": ""},
    {"paragraph": 3, "evidence": "All work must be finished by 11:00 UTC on 2 March 2027.",
     "fields": ["missionCompletionDeadline"], "deadline": "11:00 UTC on 2 March 2027"},
]})


FIELD_DEFINITIONS_V4 = """- objectives: what the mission must achieve. Areas to observe or inspect, work to do, and returning or coming back to a place.
- enemyActivity: enemies, hostile forces or threats, including a sentence saying there are none or none are modeled.
- terrain: the ground and the weather. Surfaces, slopes, mud, routes, obstacles, rain, visibility.
- support: vehicles, cameras, sensors, equipment or people that are available or unavailable.
- missionStartTime: the time when the mission, run or vehicle starts, departs or is switched on.
- missionCompletionDeadline: the time by which the whole mission must be finished, with words such as "by", "no later than" or "must be complete". A start time is never a deadline.
- civilInfrastructure: civilians, the public, traffic, buildings, roads, utilities, or access to the site."""

PROMPT_V4 = f"""You label every sentence of a mission brief with the fields it belongs to. Return one JSON object.

The fields:
{FIELD_DEFINITIONS_V4}

How to work:
1. The brief is split into paragraphs. Each paragraph starts with a header line such as "## Paragraph 3" or "## Paragraph 3: Terrain". The header is not a sentence. Never return it.
2. Under each header, every line is one sentence. Go through the sentences in order and return one entry for every sentence: {{"paragraph": the number in its header, "evidence": the sentence copied exactly, "fields": [...], "deadline": ..., "start": ...}}.
3. "fields" lists every field the sentence fits. Nearly every sentence fits at least one field, and some fit two. Use [] only for a sentence that fits none of the fields.
4. If "fields" contains missionCompletionDeadline, "deadline" is only the date and time words copied from the sentence. Otherwise "deadline" is "".
5. If "fields" contains missionStartTime, "start" is only the date and time words copied from the sentence. Otherwise "start" is "".
6. Copy every word. Keep names, numbers, and words such as no, not, only and all.
7. Use only the brief."""

EXAMPLE_V4 = (EXAMPLE_V3[0], {"sentences": [
    {**entry, "start": ""} if "departs" not in entry["evidence"] else
    {**entry, "fields": ["missionStartTime"], "start": "08:30 UTC on 2 March 2027"}
    for entry in EXAMPLE_V3[1]["sentences"]]})


@dataclass(frozen=True)
class PromptVersion:
    name: str
    instruction: str
    example: tuple | None  # (brief text, answer) shown as one prior turn
    response_model: type   # Pydantic model enforced through Ollama's `format`
    render: str            # "bracket" or "headers"


PROMPTS = {
    "v1": PromptVersion("v1", PROMPT_V1, None, BriefExtraction, "bracket"),
    "v2": PromptVersion("v2", PROMPT_V2, EXAMPLE_V2, BriefExtraction, "bracket"),
    "v3": PromptVersion("v3", PROMPT_V3, EXAMPLE_V3, SentenceLabels, "headers"),
    "v4": PromptVersion("v4", PROMPT_V4, EXAMPLE_V4, SentenceLabelsV4, "headers"),
}
DEFAULT_PROMPT = "v4"
SENTENCE_FIRST = (SentenceLabels, SentenceLabelsV4)


def brief_text(parsed, render="bracket"):
    """The passages as the model sees them. No words are changed.

    bracket: "[n] Heading" then the body, or "[n] body" without a heading.
    headers: "## Paragraph n: Heading" then one sentence per line (parser split).
    """
    parts = []
    for passage in parsed.passages:
        if render == "headers":
            header = f"## Paragraph {passage.paragraph}" + (
                f": {passage.heading}" if passage.heading else "")
            parts.append("\n".join([header, *passage.sentences]))
        elif passage.heading:
            parts.append(f"[{passage.paragraph}] {passage.heading}\n{passage.body}")
        else:
            parts.append(f"[{passage.paragraph}] {passage.body}")
    return "\n\n".join(parts)


def fixed_turns(prompt_version):
    """The instruction and any worked example: identical for every brief."""
    version = PROMPTS[prompt_version]
    turns = [{"role": "system", "content": version.instruction}]
    if version.example:
        brief, answer = version.example
        turns += [{"role": "user", "content": brief},
                  {"role": "assistant", "content": json.dumps(answer)}]
    return turns


def messages(parsed, prompt_version=DEFAULT_PROMPT):
    text = brief_text(parsed, PROMPTS[prompt_version].render)
    return fixed_turns(prompt_version) + [{"role": "user", "content": text}]


def prompt_fingerprint(prompt_version):
    version = PROMPTS[prompt_version]
    fixed = {"turns": fixed_turns(prompt_version), "render": version.render,
             "schema": response_schema(version.response_model)}
    return hashlib.sha256(json.dumps(fixed, sort_keys=True).encode()).hexdigest()


def ollama_base():
    return os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")


def call_model(turns, *, model=DEFAULT_MODEL, base=None, schema=None, options=None):
    """One structured-output chat request. Returns the raw content and run metadata."""
    base = base or ollama_base()
    options = {**OPTIONS, **(options or {})}
    payload = {"model": model, "messages": turns, "stream": False, "keep_alive": "10m",
               "format": schema or response_schema(), "options": options}
    if rag.can_think(model):
        payload["think"] = False
    started = time.perf_counter()
    result = rag.post(base, "/api/chat", payload)
    elapsed = time.perf_counter() - started
    message = result.get("message", {})
    return {"content": message.get("content") or "",
            "thinking_present": bool(message.get("thinking")),
            "finish_reason": result.get("done_reason"),
            "usage": {k: v for k, v in result.items() if k.endswith(("_count", "_duration"))},
            "seconds": round(elapsed, 2),
            # Ollama applies `format` as a grammar; the RKLLM server cannot and says so.
            "format_enforced": result.get("format_enforced", True),
            "request": {"backend": "ollama /api/chat", "server": base, "model": model,
                        "options": options, "think": payload.get("think"),
                        "format": "Pydantic JSON schema"}}


FENCE = re.compile(r"^```[A-Za-z]*\s*\n(.*?)\n?```$", re.S)


def json_payload(content):
    """The JSON object in a response. Schema-constrained output (Ollama) is returned
    unchanged. Unconstrained output (the RKLLM NPU server) may wrap the object in a
    Markdown code fence or text; then the outermost {...} is taken if it parses.
    Anything else is returned unchanged so verify() reports it."""
    try:
        json.loads(content)
        return content
    except json.JSONDecodeError:
        pass
    text = content.strip()
    fenced = FENCE.match(text)
    candidates = [fenced.group(1)] if fenced else []
    if "{" in text and "}" in text:
        candidates.append(text[text.index("{"):text.rindex("}") + 1])
    for candidate in candidates:
        try:
            json.loads(candidate)
            return candidate
        except json.JSONDecodeError:
            continue
    return content


def regroup(content, model=SentenceLabels):
    """Sentence-first response -> field JSON, plus sentences given no field.

    Each label becomes an entry. A deadline's value is the copied deadline words, a
    start time's value the copied start words; every other value is the sentence.
    Malformed input passes through unchanged so verify() reports it.
    """
    try:
        data = model.model_validate_json(content)
    except ValidationError:
        return content, []
    fields = {f.name: [] for f in (EXTRACTED_FIELDS if model is SentenceLabelsV4 else FIELDS)}
    unassigned = []
    for sentence in data.sentences:
        if not sentence.fields:
            unassigned.append({"paragraph": sentence.paragraph, "evidence": sentence.evidence})
        for name in dict.fromkeys(sentence.fields):
            if name == DEADLINE.name:
                value = sentence.deadline
            elif name == START_TIME.name:
                value = sentence.start
            else:
                value = sentence.evidence
            fields[name].append({"paragraph": sentence.paragraph,
                                 "evidence": sentence.evidence, "value": value})
    return json.dumps(fields), unassigned


# Verification ------------------------------------------------------------------------

@dataclass
class Record:
    """A verified entry, ready for the RDF adapter."""
    field: str
    paragraph: int
    evidence: str  # the source sentence(s), taken from the passage, not the model
    value: str     # the source sentence, or the deadline expression from the source
    model_evidence: str
    model_value: str


@dataclass
class Rejection:
    field: str
    index: int
    reason: str
    entry: object


@dataclass
class Verification:
    accepted: list[Record] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    schema_errors: list[str] = field(default_factory=list)
    duplicates: int = 0

    def as_dict(self):
        return {"accepted": [asdict(r) for r in self.accepted],
                "rejected": [asdict(r) for r in self.rejected],
                "schema_errors": self.schema_errors, "duplicates": self.duplicates}


def _key(text):
    """Comparison key: canonical text without one trailing sentence mark."""
    return re.sub(r"[.!?]$", "", normalize(text))


def find_sentences(passage, evidence):
    """Return the source text of the whole sentence(s) equal to `evidence`, or None."""
    sentences = passage.sentences
    target = _key(evidence)
    for start in range(len(sentences)):
        for end in range(start + 1, len(sentences) + 1):
            joined = " ".join(sentences[start:end])
            if _key(joined) == target:
                return joined
            if len(_key(joined)) > len(target):
                break
    return None


def diagnose(parsed, passage, evidence):
    """Why the evidence is not a whole sentence of the cited passage."""
    key = _key(evidence)
    if passage.heading and key == _key(passage.heading):
        return "evidence is the heading, not a body sentence"
    for other in parsed.passages:
        if other is not passage and find_sentences(other, evidence):
            return f"evidence is in paragraph {other.paragraph}, not {passage.paragraph}"
    if key and key in _key(passage.body):
        return "evidence is part of a sentence (words dropped)"
    if any(key and key in _key(p.body) for p in parsed.passages):
        return "evidence is part of a sentence in another paragraph"
    return "evidence is not in the brief"


def verify(parsed, content):
    """Check six-field JSON against the parsed brief. Nothing unverified survives."""
    result = Verification()
    try:
        data = json.loads(content)
    except json.JSONDecodeError as exc:
        result.schema_errors.append(f"Response is not JSON: {exc}")
        return result
    if not isinstance(data, dict):
        result.schema_errors.append("Response is not a JSON object")
        return result
    for extra in sorted(set(data) - set(FIELD_BY_NAME)):
        result.schema_errors.append(f"Unexpected key {extra!r} ignored")
    seen = set()
    for spec in EXTRACTED_FIELDS:
        entries = data.get(spec.name)
        if entries is None:
            if spec in FIELDS:  # the optional start-time field may be absent (v1-v3)
                result.schema_errors.append(f"Missing key {spec.name!r}")
            continue
        if not isinstance(entries, list):
            result.schema_errors.append(f"{spec.name!r} is not a list")
            continue
        for index, raw in enumerate(entries):
            def reject(reason):
                result.rejected.append(Rejection(spec.name, index, reason, raw))

            try:
                entry = Entry.model_validate(raw)
            except ValidationError as exc:
                reject(f"malformed entry: {exc.errors()[0]['msg']}")
                continue
            if not entry.evidence.strip() or not entry.value.strip():
                reject("empty evidence or value")
                continue
            passage = parsed.passage(entry.paragraph)
            if passage is None:
                reject(f"paragraph {entry.paragraph} does not exist")
                continue
            evidence = find_sentences(passage, entry.evidence)
            if evidence is None:
                reject(diagnose(parsed, passage, entry.evidence))
                continue
            if spec.name in TIME_FIELDS:
                source = normalize(evidence)
                start = source.lower().find(normalize(entry.value).lower())
                if start < 0:
                    reject("time value is not copied from the evidence")
                    continue
                value = source[start:start + len(normalize(entry.value))]
            else:
                if _key(entry.value) != _key(evidence):
                    reject("value is not the evidence sentence")
                    continue
                value = evidence
            key = (spec.name, entry.paragraph, _key(evidence), _key(value))
            if key in seen:
                result.duplicates += 1
                continue
            seen.add(key)
            result.accepted.append(Record(spec.name, entry.paragraph, evidence, value,
                                          entry.evidence, entry.value))
    return result


def sentence_coverage(parsed, verification, unassigned):
    """Brief sentences that no accepted record cites, and those the model left unlabeled."""
    cited = {(r.paragraph, _key(s)) for r in verification.accepted
             for s in re.split(r"(?<=[.!?])\s+", r.evidence)}
    uncited = [{"paragraph": p.paragraph, "sentence": s} for p in parsed.passages
               for s in p.sentences if (p.paragraph, _key(s)) not in cited]
    return {"uncited_sentences": uncited, "model_unassigned": unassigned}


# Deadline typing -------------------------------------------------------------------

MONTHS = {name: n for n, name in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}
ISO = re.compile(r"\b(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}(?::\d{2})?)(Z|[+-]\d{2}:\d{2})")
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
DAY_MONTH = re.compile(r"\b(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})\b")
MONTH_DAY = re.compile(r"\b([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})\b")
CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(UTC|GMT|Z)\b", re.IGNORECASE)
NAMED = re.compile(r"\b(noon|midnight)\s+(UTC|GMT)\b", re.IGNORECASE)


def parse_deadline(expression):
    """Return (aware UTC datetime, None) or (None, reason it needs clarification).

    Accepted: ISO 8601 with Z or an offset; or one calendar date with one clock time
    marked UTC/GMT/Z. Anything without an explicit date, time and zone is ambiguous.
    """
    text = normalize(expression)
    if re.search(r"\bor\b|\beither\b", text, re.IGNORECASE):
        return None, "the expression offers alternatives"
    iso = ISO.findall(text)
    if len(iso) > 1:
        return None, "more than one timestamp in the expression"
    if iso:
        date, clock, zone = iso[0]
        try:
            parsed = datetime.fromisoformat(f"{date}T{clock}{zone}")
        except ValueError as exc:
            return None, f"invalid timestamp: {exc}"
        return parsed.astimezone(timezone.utc), None

    dates = [(int(y), int(m), int(d)) for y, m, d in ISO_DATE.findall(text)]
    dates += [(int(y), MONTHS[month.lower()], int(d))
              for d, month, y in DAY_MONTH.findall(text) if month.lower() in MONTHS]
    dates += [(int(y), MONTHS[month.lower()], int(d))
              for month, d, y in MONTH_DAY.findall(text) if month.lower() in MONTHS]
    times = [(int(h), int(mi), int(s or 0)) for h, mi, s, _ in CLOCK.findall(text)]
    times += [((12, 0, 0) if word.lower() == "noon" else (0, 0, 0))
              for word, _ in NAMED.findall(text)]
    if not dates:
        return None, "no calendar date"
    if not times:
        if re.search(r"\b\d{1,2}:\d{2}\b|\bnoon\b|\bmidnight\b", text, re.IGNORECASE):
            return None, "time has no UTC zone"
        return None, "no clock time"
    if len(set(dates)) > 1 or len(set(times)) > 1:
        return None, "more than one date or time in the expression"
    try:
        return datetime(*dates[0], *times[0], tzinfo=timezone.utc), None
    except ValueError as exc:
        return None, f"invalid date or time: {exc}"


def extract(parsed, *, model=DEFAULT_MODEL, prompt_version=DEFAULT_PROMPT, base=None,
            caller=call_model):
    """Run one extraction and verify it. `caller` can be replaced to test the adapter."""
    version = PROMPTS[prompt_version]
    turns = messages(parsed, prompt_version)
    response = caller(turns, model=model, base=base or ollama_base(),
                      schema=response_schema(version.response_model))
    content, unassigned = json_payload(response["content"]), []
    if version.response_model in SENTENCE_FIRST:
        content, unassigned = regroup(content, version.response_model)
    verification = verify(parsed, content)
    return {"prompt_version": prompt_version, "prompt_sha256": prompt_fingerprint(prompt_version),
            "model": model, "messages": turns, "response": response,
            "six_field_json": content, "verification": verification,
            "coverage": sentence_coverage(parsed, verification, unassigned)}
