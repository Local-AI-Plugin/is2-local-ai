"""v5: v3 layout, simple five-line format, one worked example in a fictitious domain."""
from v3 import SEARCH, search_query, user_message, ROW_VIEW  # noqa: F401

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages from a search. Some are unrelated; ignore those.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks, one check per line with its outcome. The report verdict is the report's overall verdict across all its checks.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but write "(uncited)".

Reason as in the example: find the doctrinal criterion whose meaning the checks test as a group, take its status from the checks (a check that is not pass decides it), and judge overall validity against every doctrinal criterion.

Reply with exactly these five lines and nothing else, citing evidence IDs like [S1] or [G2]. Never invent an ID.
Criterion:
Status: (established | not established | unresolved | not supplied)
Deciding finding:
Overall validity: (established | not established)
Missing:"""

EX_USER = """DOCUMENTS
[S1] Route Planning Manual, page 4: A valid route plan must be safe, timely and covered. Safe: the route avoids known hazards. Timely: the convoy can arrive within the time allowed. Covered: every stop has radio coverage.
[S2] Route Planning Manual, page 9: Drivers log fuel use at each stop and report it at the end of the day.

RECORDED ASSESSMENT (report verdict: unresolved)
[G1] Hazard map: pass. No hazard zones on the route.
[G2] Bridge load: unresolved, limit 30 t. The vehicle weight is not recorded.
[G3] Flood check: pass. Low-water crossings are dry.

QUESTION
The Route Planning Manual lists criteria for a valid route plan. Which of those criteria is addressed by the assessment of `Route_B2`? Does the recorded assessment establish that criterion? Explain which finding determines your answer and whether the evidence establishes overall validity. Cite the evidence you used. If a conclusion is unsupported, say what is missing."""

EX_ANSWER = """Criterion: Safe. All three checks test hazards on the route, which is what "safe" means [S1].
Status: unresolved
Deciding finding: [G2] Bridge load is unresolved because the vehicle weight is not recorded; the other checks passed [G1] [G3].
Overall validity: not established. The checks test only "safe", and it is unresolved; no evidence shows "timely" or "covered" [S1].
Missing: the vehicle weight to settle [G2], and evidence for the timely and covered criteria."""

EXAMPLES = [(EX_USER, EX_ANSWER)]
