"""v7: one example; not-passed rows first with capitalised outcome; explicit status rule;
templated overall-validity line; k=3."""
import re
from v3 import SEARCH, search_query, ROW_VIEW  # noqa: F401
from v6 import EX1_USER

K = 3

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages from a search. Some are unrelated; ignore those.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks, one per line. Checks that did not pass are listed first.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but write "(uncited)".

Rules:
- Criterion: the one doctrinal criterion whose meaning the checks test as a group. A check name is not a criterion.
- Status: unresolved if any check is UNRESOLVED; not established if any check is FAILED or VIOLATION; established if every check is pass; not supplied if there is no recorded assessment.
- Deciding finding: the first check listed, with its ID.
- Overall validity: established only if every doctrinal criterion is shown; otherwise not established.

Reply with exactly these six lines and nothing else, citing evidence IDs like [S1] or [G2]. Never invent an ID.
Criterion:
Status:
Deciding finding:
Criteria not shown:
Overall validity: not established, because <criteria not shown> are not shown. (Write "established" only if Criteria not shown is "none".)
Missing:"""


def _row(r):
    outcome = r["outcome"] if r["outcome"] == "pass" else r["outcome"].upper()
    parts = [f"[{r['id']}] {r['check']}: {outcome}"]
    for key in ("value", "limit"):
        if r.get(key):
            parts.append(f"{key} {r[key]}")
    if r.get("basis"):
        parts.append(f"({r['basis']})")
    text = ", ".join(parts)
    return text + (f". {r['reason']}" if r.get("reason") else "")


def user_message(question, docs, rows, arm):
    out = []
    if docs:
        out.append("DOCUMENTS")
        out += [f"[{d['id']}] {d['source'].removesuffix('.pdf')}, page {d['page']}: "
                f"{re.sub(r'\s+', ' ', d['text'])}" for d in docs]
        out.append("")
    if rows:
        ordered = [r for r in rows if r["outcome"] != "pass"] + [r for r in rows if r["outcome"] == "pass"]
        out.append(f"RECORDED ASSESSMENT (report verdict: {rows[0]['verdict']})")
        out += [_row(r) for r in ordered]
        out.append("")
    out.append("QUESTION")
    out.append(question)
    return "\n".join(out)


EX_USER = EX1_USER.replace(
    "RECORDED ASSESSMENT (report verdict: unresolved; checks not passed: [G2] Bridge load (unresolved))\n"
    "[G1] Hazard map: pass. No hazard zones on the route.\n"
    "[G2] Bridge load: unresolved, limit 30 t. The vehicle weight is not recorded.",
    "RECORDED ASSESSMENT (report verdict: unresolved)\n"
    "[G2] Bridge load: UNRESOLVED, limit 30 t. The vehicle weight is not recorded.\n"
    "[G1] Hazard map: pass. No hazard zones on the route.")
assert "UNRESOLVED" in EX_USER

EX_ANSWER = """Criterion: Safe. The checks all test hazards on the route, which is what "safe" means [S1].
Status: unresolved
Deciding finding: [G2] Bridge load is unresolved because the vehicle weight is not recorded.
Criteria not shown: timely, covered [S1].
Overall validity: not established, because timely and covered are not shown and safe is unresolved.
Missing: the vehicle weight to settle [G2], and evidence for timely and covered."""

EXAMPLES = [(EX_USER, EX_ANSWER)]
