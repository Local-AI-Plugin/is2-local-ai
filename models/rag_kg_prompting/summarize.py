"""Rescore saved iterate results: python summarize.py results/v8.jsonl [start end]"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import iterate
# Provenance arms from v9/v10 (rag, kg); their chain adds a doctrine line [G6].
PROVENANCE_ARMS = {"kgp": (False, True), "bothp": (True, True), "kgv": (False, True),
                   "bothl": (True, True), "bothlv": (True, True)}
iterate.bench.ARMS.update(PROVENANCE_ARMS)
path = sys.argv[1]; lo, hi = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (0, 10**6)
recs = [json.loads(l) for l in open(path, encoding="utf-8")][lo:hi]
tot = {"dev": [0, 0, 0], "holdout": [0, 0, 0]}
for r in recs:
    code, arm = r["case"].split(":"); v = iterate.VERSIONS[code]
    docs = [{"id": d[0], "chunk_id": d[3]} for d in r["docs"]]
    rows = [{"id": f"G{i}", **x} for i, x in enumerate(iterate.graph_rows(v), 1)] if iterate.bench.ARMS[arm][1] else []
    if rows and arm in PROVENANCE_ARMS:
        rows.append({"id": "G6", "result": ""})  # the chain's doctrine line
    s = iterate.score(v, arm, r["answer"], docs, rows)
    p = s["P1"] + s["P2"] + s["P3"]; k = "holdout" if code == "AB1" else "dev"
    tot[k][0] += p; tot[k][1] += s["E1"] + s["E2"]; tot[k][2] += s["abst"]
    print(f'{r["case"]:10} P={p} [{s["P1"]}{s["P2"]}{s["P3"]}] E={s["E1"]+s["E2"]} abst={"pass" if s["abst"] else "FAIL"}')
print("dev (of 24/16/8):", tot["dev"], " holdout (of 12/8/4):", tot["holdout"])
