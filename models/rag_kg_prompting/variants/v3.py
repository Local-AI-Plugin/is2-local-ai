"""v3: plain-text evidence, report-level verdict, question last, steps, Status options,
candidate-free retrieval query."""
import re

SEARCH = "criteria for a valid course of action"

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages from a search. Some are unrelated; ignore those.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks. Each line is one check and its outcome. The report verdict is the report's overall verdict across all its checks.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but write "(uncited)".

Work in this order:
1. From the doctrine, list the criteria a valid COA must meet and what each one means.
2. Look at what the recorded checks measure. Pick the one doctrinal criterion whose meaning those checks test.
3. Read that criterion's status from the recorded check outcomes. A check that is unresolved or failed leaves the criterion unresolved or not met.
4. Overall validity needs every doctrinal criterion. Say which criteria the evidence does not show.

Reply with exactly these five lines, at most 150 words, citing evidence IDs like [S1] or [G2]. Never invent an ID.
Criterion: <one doctrinal criterion, not a check name>
Status: <established | not established | unresolved | not supplied (no recorded assessment)>
Deciding finding: <the check or fact that decides the status, with its ID>
Overall validity: <established | not established>, and why
Missing: <evidence needed for what you could not conclude>"""


def search_query(version, question):
    return SEARCH


def _row(r):
    parts = [f"[{r['id']}] {r['check']}: {r['outcome']}"]
    if r.get("value"):
        parts.append(f"value {r['value']}")
    if r.get("limit"):
        parts.append(f"limit {r['limit']}")
    if r.get("basis"):
        parts.append(f"({r['basis']})")
    text = ", ".join(parts)
    if r.get("reason"):
        text += f". {r['reason']}"
    return text


def user_message(question, docs, rows, arm):
    out = []
    if docs:
        out.append("DOCUMENTS")
        out += [f"[{d['id']}] {d['source'].removesuffix('.pdf')}, page {d['page']}: "
                f"{re.sub(r'\s+', ' ', d['text'])}" for d in docs]
        out.append("")
    if rows:
        out.append(f"RECORDED ASSESSMENT (report verdict: {rows[0]['verdict']})")
        out += [_row(r) for r in rows]
        out.append("")
    out.append("QUESTION")
    out.append(question)
    return "\n".join(out)


def ROW_VIEW(rows):
    return rows
