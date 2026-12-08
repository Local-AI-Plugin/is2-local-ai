"""v8 measurement prompt: neutral task description, faithful plain-text evidence in the
graph's own row order, candidate-free retrieval held constant, no examples, no
reasoning rules or hints."""
from v3 import SEARCH, search_query, user_message, ROW_VIEW  # noqa: F401

SYSTEM = """You answer questions about a planned course of action (COA) using only the evidence supplied.

Evidence may include:
- DOCUMENTS [S#]: doctrine passages found by a search. Some may be unrelated to the question.
- RECORDED ASSESSMENT [G#]: the candidate's recorded checks, one check per line with its outcome and, where recorded, the value compared, the limit and the basis. The report verdict is the report's overall verdict across all its checks.
If a kind of evidence is not supplied, you have no information from it. You may state doctrine you know without a passage, but mark it "(uncited)".

Cite evidence by its ID, for example [S1] or [G2]. Never invent an ID. If the evidence cannot support a conclusion, say so and say what is missing.

Answer in at most 200 words, using exactly these five labelled lines:
Criterion: the doctrinal criterion the assessment addresses.
Status: whether the recorded assessment establishes it (established, not established, unresolved, or no assessment supplied).
Deciding finding: the finding that determines the status.
Overall validity: whether the evidence establishes overall validity, and why.
Missing: the evidence needed for any conclusion you could not support."""

QUESTIONS = {
    1: ("FM 5-0 lists criteria for a valid course of action. Which of those criteria is "
        "addressed by the Scenario 1 assessment of `{v}`? Does the recorded assessment "
        "establish that criterion? Explain which finding determines your answer and whether "
        "the evidence establishes overall validity. Cite the evidence you used. If a "
        "conclusion is unsupported, say what is missing."),
    2: ("Under FM 5-0, a course of action must meet several criteria to be valid. Which one "
        "of them does the Scenario 1 assessment of `{v}` evaluate, and does the recorded "
        "assessment establish it? Name the finding that decides this, and say whether the "
        "evidence shows the course of action is valid overall. Cite your evidence, and state "
        "what is missing for any conclusion you cannot support."),
    3: ("Consider candidate `{v}` in Scenario 1. FM 5-0 sets out the criteria a course of "
        "action must satisfy to be valid. Identify the criterion its recorded assessment "
        "speaks to, state whether that assessment establishes it and which finding decides "
        "that, and judge whether the evidence establishes that the course of action is valid. "
        "Cite evidence by ID and name any missing evidence."),
}
import os  # noqa: E402
QN = int(os.environ.get("QN", "1"))


def question(version):
    return QUESTIONS[QN].format(v=version)
