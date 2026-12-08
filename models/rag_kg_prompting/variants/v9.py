"""v9: v8's neutral prompt + provenance-chain arms (kgp, bothp).

The chain is rendered from the live graph rows. The only knowledge added is what the
ontology would hold as new links: check -> doctrinal criterion it tests (with the
dimension), criterion -> doctrine source and definition, and report coverage. The
report verdict's derivation (which results drove it) mirrors the cq1_6 aggregation."""
import os
import re
from v8 import QUESTIONS, SEARCH, search_query  # noqa: F401
from v8 import SYSTEM as V8_SYSTEM
from v3 import user_message as plain_user_message

EXTRA_ARMS = {"kgp": (False, True), "bothp": (True, True)}
QN = int(os.environ.get("QN", "1"))

SYSTEM = V8_SYSTEM.replace(
    "If a kind of evidence is not supplied",
    "- PROVENANCE [G#]: knowledge-graph statements tracing each recorded check to the "
    "doctrinal criterion it tests, the doctrine that defines that criterion, and how the "
    "report's verdict was derived.\nIf a kind of evidence is not supplied")
assert SYSTEM != V8_SYSTEM

# New ontology links (authored mapping, to be reviewed by a doctrine expert).
TESTS = {
    "Access": "space: the planned locations are available",
    "Readiness": "resources: the equipment is available",
    "Completion": "the mission: every assigned area is observed and the vehicle returns",
    "Completion deadline": "time: the mission finishes within the time allowed",
    "Energy reserve": "resources: enough energy remains",
}
CRITERIA = ["feasible", "acceptable", "suitable", "distinguishable", "complete"]
DOCTRINE = {"id": "G6", "check": "(doctrine)", "outcome": "", "result": "s1:Criterion_Feasible",
            "verdict": ""}


def question(version):
    return QUESTIONS[QN].format(v=version)


def ROW_VIEW(rows):
    return rows + [dict(DOCTRINE, verdict=rows[0]["verdict"], report=rows[0]["report"])]


def _name(uri):
    return uri.split(":", 1)[-1] if uri else ""


def provenance(rows):
    checks = [r for r in rows if r["id"] != "G6"]
    report = _name(checks[0]["report"])
    out = ["PROVENANCE",
           "[G6] FM 5-0 para 5-92 (page 110) lists the criteria a valid COA must meet: "
           "feasible, acceptable, suitable, distinguishable, complete. Feasible: \"The COA "
           "can accomplish the mission within the established time, space, and resources "
           "available.\""]
    for r in checks:
        line = f"[{r['id']}] {r['check']} check"
        if r.get("constraint"):
            line += f" -> constraint {_name(r['constraint'])}"
            if r.get("limit"):
                line += f" (limit {r['limit']}{' ' + r['basis'] if r.get('basis') else ''})"
        if r.get("step"):
            line += f" on step {_name(r['step'])}"
        line += f" -> tests Feasible [G6] ({TESTS[r['check']]})"
        if r.get("value"):
            line += f" -> value {r['value']}"
        line += f" -> outcome {r['outcome']}."
        if r.get("reason"):
            line += f" {r['reason']}"
        out.append(line)
    bad = [r for r in checks if r["outcome"] == "violation"]
    open_ = [r for r in checks if r["outcome"] not in ("pass", "violation")]
    driver = bad or open_
    ids = " ".join(f"[{r['id']}]" for r in checks)
    if driver:
        why = (f"derived from {' '.join(f'[{r['id']}]' for r in driver)} "
               f"({', '.join(r['check'] + ' ' + r['outcome'] for r in driver)}); "
               f"the other checks passed")
    else:
        why = "derived from all checks passing"
    out.append(f"{report} combines {ids} into its verdict on Feasible: "
               f"{checks[0]['verdict']}, {why}.")
    out.append(f"Coverage: {report} has checks only for Feasible. No recorded check tests "
               f"acceptable, suitable, distinguishable or complete.")
    return "\n".join(out)


def user_message(question, docs, rows, arm):
    if arm not in EXTRA_ARMS:
        return plain_user_message(question, [d for d in docs], [r for r in rows if r["id"] != "G6"], arm)
    out = []
    if docs:
        out.append("DOCUMENTS")
        out += [f"[{d['id']}] {d['source'].removesuffix('.pdf')}, page {d['page']}: "
                f"{re.sub(r'\s+', ' ', d['text'])}" for d in docs]
        out.append("")
    out.append(provenance(rows))
    out.append("")
    out.append("QUESTION")
    out.append(question)
    return "\n".join(out)
