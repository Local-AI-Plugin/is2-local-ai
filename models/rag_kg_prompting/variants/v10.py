"""v10: v9's prompt and chain, plus two tests.

Test 1 (kgv): the chain ends with a validity line computed by code from the verdict and
coverage, the way a provenance query would, in place of v9's coverage line.
Test 2 (bothl): instead of 5 searched passages, the only document is the passage the
ontology would link to the criterion, resolved from an authored location (document +
paragraph), not a chunk ID.
Both (bothlv): linked passage + chain with the validity line.
Controls are v9's kgp (chain, no validity line) and bothp (chain + 5 searched passages).
"""
import json
import os
import re
import sys
from pathlib import Path

import v9
from v9 import SYSTEM, ROW_VIEW, question, _name  # noqa: F401

QN = int(os.environ.get("QN", "1"))
v9.QN = QN
EXTRA_ARMS = {"kgv": (False, True), "bothl": (True, True), "bothlv": (True, True)}
VALIDITY_ARMS = {"kgv", "bothlv"}

# Authored criterion -> doctrine link: where the definition lives, as a person cites it.
FEASIBLE_SOURCE = {"document": "FM 5-0 Planning and Orders Production.pdf", "paragraph": "5-92"}


def _resolve(location):
    import rag
    chunks = json.loads((rag.STORE / "chunks.json").read_text(encoding="utf-8"))
    para = re.escape(location["paragraph"])
    hits = [c for c in chunks if c["source"] == location["document"]
            and re.search(rf"(?<![\d-]){para}\.\s", c["text"])]
    if not hits:
        sys.exit(f"linked passage not in index: {location}")
    return hits[0]


_linked = None


def linked_docs(arm):
    global _linked
    if arm not in ("bothl", "bothlv"):
        return None
    _linked = _linked or _resolve(FEASIBLE_SOURCE)
    return [_linked]


def validity(checks):
    report = _name(checks[0]["report"])
    verdict = checks[0]["verdict"]
    driver = [r for r in checks if r["outcome"] != "pass"]
    cite = " ".join(f"[{r['id']}]" for r in driver)
    untested = "acceptable, suitable, distinguishable and complete have no recorded checks"
    if verdict == "infeasible":
        why = f"Feasible is not met {cite}, and {untested}"
    elif verdict == "unresolved":
        why = f"Feasible is unresolved {cite}, and {untested}"
    else:
        why = f"Feasible is established by {report}, but {untested}"
    return (f"COA validity: not established. FM 5-0 [G6] requires a valid COA to meet all "
            f"five criteria; {why}.")


def user_message(question, docs, rows, arm):
    if arm not in EXTRA_ARMS:
        return v9.user_message(question, docs, rows, arm)
    chain = v9.provenance(rows).split("\n")
    if docs:
        chain[1] += f" Passage: [{docs[0]['id']}]."
    if arm in VALIDITY_ARMS:
        checks = [r for r in rows if r["id"] != "G6"]
        chain[-1] = validity(checks)
    out = []
    if docs:
        out.append("DOCUMENTS")
        out += [f"[{d['id']}] {d['source'].removesuffix('.pdf')}, page {d['page']}: "
                f"{re.sub(r'\s+', ' ', d['text'])}" for d in docs]
        out.append("")
    out += chain
    out += ["", "QUESTION", question]
    return "\n".join(out)
