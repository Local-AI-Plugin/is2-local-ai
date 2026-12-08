"""Rescore an official evaluate_rag_kg.py run log with the iterate.py scorer."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import iterate
recs = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")][1:]
tot = [0, 0, 0]
for r in recs:
    docs = [{**d, "chunk_id": d.get("chunk_id")} for d in r["documents"]]
    s = iterate.score(r["version"], r["arm"], r["answer"], docs, r["graph_rows"])
    p = s["P1"] + s["P2"] + s["P3"]; tot[0] += p; tot[1] += s["E1"] + s["E2"]; tot[2] += s["abst"]
    print(r["version"], r["arm"], p, s)
print(tot)
