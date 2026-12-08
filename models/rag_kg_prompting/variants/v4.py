"""v4: v3 evidence layout + an answer form that makes the model reason in order."""
from v3 import SEARCH, search_query, user_message, ROW_VIEW  # noqa: F401

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages from a search. Some are unrelated; ignore those.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks, one check per line with its outcome. The report verdict is the report's overall verdict across all its checks.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but write "(uncited)".

Fill in this form once, line by line, and write nothing else. Cite evidence IDs like [S1] or [G2]; never invent an ID.
Doctrine criteria: <every criterion a valid COA must meet, with its meaning and source ID>
Checks not passed: <ID, check and outcome of each recorded check whose outcome is not pass; "none"; or "no recorded assessment">
Criterion: <the one doctrinal criterion whose meaning the recorded checks test together>
Status: <established | not established | unresolved | not supplied>
Deciding finding: <the check, with its ID, that decides the status: a check that was not passed decides it; if all passed, the check that compares a value against a limit>
Criteria not shown: <doctrinal criteria that no recorded check tests>
Overall validity: <established | not established>. A COA is valid only if every doctrinal criterion is shown.
Missing: <evidence needed for what you could not conclude>"""
