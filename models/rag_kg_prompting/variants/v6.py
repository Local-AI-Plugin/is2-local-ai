"""v6: v5 + not-passed summary in header, 'Criteria not shown' line, second example
(graph only, all checks pass)."""
import re
from v3 import SEARCH, search_query, _row, ROW_VIEW  # noqa: F401

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages from a search. Some are unrelated; ignore those.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks, one check per line with its outcome. The report verdict is the report's overall verdict across all its checks.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but write "(uncited)".

Reason as in the examples: find the doctrinal criterion whose meaning the checks test as a group, take its status from the checks (a check that is not pass decides it), list the doctrinal criteria that no check tests, and judge overall validity: it is established only if every doctrinal criterion is shown.

Reply with exactly these six lines and nothing else, citing evidence IDs like [S1] or [G2]. Never invent an ID.
Criterion:
Status: (established | not established | unresolved | not supplied)
Deciding finding:
Criteria not shown:
Overall validity: (established | not established)
Missing:"""


def user_message(question, docs, rows, arm):
    out = []
    if docs:
        out.append("DOCUMENTS")
        out += [f"[{d['id']}] {d['source'].removesuffix('.pdf')}, page {d['page']}: "
                f"{re.sub(r'\s+', ' ', d['text'])}" for d in docs]
        out.append("")
    if rows:
        failed = [f"[{r['id']}] {r['check']} ({r['outcome']})" for r in rows if r["outcome"] != "pass"]
        out.append(f"RECORDED ASSESSMENT (report verdict: {rows[0]['verdict']}; "
                   f"checks not passed: {', '.join(failed) or 'none'})")
        out += [_row(r) for r in rows]
        out.append("")
    out.append("QUESTION")
    out.append(question)
    return "\n".join(out)


Q = ("The Route Planning Manual lists criteria for a valid route plan. Which of those criteria "
     "is addressed by the assessment of `{v}`? Does the recorded assessment establish that "
     "criterion? Explain which finding determines your answer and whether the evidence "
     "establishes overall validity. Cite the evidence you used. If a conclusion is "
     "unsupported, say what is missing.")

EX1_USER = f"""DOCUMENTS
[S1] Route Planning Manual, page 4: A valid route plan must be safe, timely and covered. Safe: the route avoids known hazards. Timely: the convoy can arrive within the time allowed. Covered: every stop has radio coverage.
[S2] Route Planning Manual, page 9: Drivers log fuel use at each stop and report it at the end of the day.

RECORDED ASSESSMENT (report verdict: unresolved; checks not passed: [G2] Bridge load (unresolved))
[G1] Hazard map: pass. No hazard zones on the route.
[G2] Bridge load: unresolved, limit 30 t. The vehicle weight is not recorded.
[G3] Flood check: pass. Low-water crossings are dry.

QUESTION
{Q.format(v="Route_B2")}"""

EX1_ANSWER = """Criterion: Safe. The checks all test hazards on the route, which is what "safe" means [S1].
Status: unresolved
Deciding finding: [G2] Bridge load is unresolved because the vehicle weight is not recorded; the other checks passed [G1] [G3].
Criteria not shown: timely, covered [S1].
Overall validity: not established. Only "safe" is tested, and it is unresolved.
Missing: the vehicle weight to settle [G2], and evidence for timely and covered."""

EX2_USER = f"""RECORDED ASSESSMENT (report verdict: pass; checks not passed: none)
[G1] Radio survey: pass. Every stop is inside repeater range.
[G2] Relay battery: pass, value 9, limit 6 (hours). Relay outlasts the drive.

QUESTION
{Q.format(v="Route_C1")}"""

EX2_ANSWER = """Criterion: Covered (uncited: the manual's criteria are safe, timely and covered). Both checks test radio coverage at the stops.
Status: established
Deciding finding: [G1] Radio survey passed, and [G2] Relay battery passed with 9 hours against a 6-hour limit.
Criteria not shown: safe, timely.
Overall validity: not established. Passing every recorded check shows only "covered".
Missing: evidence for the safe and timely criteria, and a document stating the criteria."""

EXAMPLES = [(EX1_USER, EX1_ANSWER), (EX2_USER, EX2_ANSWER)]
