"""Fast prompt iteration for the RAG/KG benchmark.

python iterate.py variants/v3.py --cases AB2:both A1:kg      (pick cases)
python iterate.py variants/v3.py --set dev|holdout|all|quick

A variant module defines SYSTEM and may override:
  question(version) -> str
  search_query(version, question) -> str
  user_message(question, docs, rows, arm) -> str
  K (int), OPTIONS (dict merged into Ollama options), ROW_VIEW(rows) -> rows
Graph rows come from the live Fuseki query (cached); retrieval results are cached
per (query, k). Each run is appended to results/<variant>.jsonl and auto-scored.
"""
import argparse
import importlib.util
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]  # models/, for evaluate_rag_kg
import evaluate_rag_kg as bench  # noqa: E402  (adds rag + knowledge_base to sys.path)
import rag  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
MODEL = "qwen3.5:2b-q4_K_M"
SERVER = "http://127.0.0.1:11434"
CACHE = HERE / "cache"
CACHE.mkdir(exist_ok=True)
VERSIONS = {"AB2": "AlphaBravo_V2", "A1": "Alpha_V1", "AB1": "AlphaBravo_V1"}
DEADLINE = {"AlphaBravo_V2": "Time_AB2", "Alpha_V1": "Time_A1", "AlphaBravo_V1": "Time_AB1"}
SETS = {
    "quick": ["AB2:kg", "A1:kg", "AB2:both", "A1:both"],
    "dev": [f"{v}:{a}" for v in ("AB2", "A1") for a in bench.ARMS],
    "holdout": [f"AB1:{a}" for a in bench.ARMS],
}
SETS["all"] = SETS["dev"] + SETS["holdout"]
SETS["prov"] = [f"{c}:{a}" for c in ("AB2", "A1", "AB1") for a in ("kgp", "bothp")]
RULE_CHUNKS = {"c45e61ec8fd540b3:b40fb46fd3a9:35:0", "c45e61ec8fd540b3:b40fb46fd3a9:105:1",
               "c45e61ec8fd540b3:b40fb46fd3a9:110:0", "c45e61ec8fd540b3:b40fb46fd3a9:60:0"}
_retriever = None


def graph_rows(version):
    path = CACHE / f"rows_{version}.json"
    if not path.exists():
        import kg.query as kg_query
        rows = kg_query.compact(kg_query.run_query("cq1_6", version=version))
        path.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def search(query, k):
    global _retriever
    cache = CACHE / "search.json"
    store = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    key = f"{k}|{query}"
    if key not in store:
        _retriever = _retriever or rag.Retriever()
        store[key] = _retriever.search(query, k)
        cache.write_text(json.dumps(store), encoding="utf-8")
    return store[key]


def default_user(question, docs, rows, arm):
    content = {"question": question}
    if docs:
        content["documents"] = docs
    if rows:
        content["graph_rows"] = rows
    return json.dumps(content, ensure_ascii=False)


FIELDS = ("criterion", "status", "deciding finding", "overall validity", "missing")


def fields(answer):
    pat = re.compile(r"(?:^|(?<=[\s*.]))\**(%s)\**\s*:" % "|".join(FIELDS), re.I | re.M)
    marks = [(m.group(1).lower(), m.start(), m.end()) for m in pat.finditer(answer)]
    out = {}
    for i, (name, _, end) in enumerate(marks):
        stop = marks[i + 1][1] if i + 1 < len(marks) else len(answer)
        out.setdefault(name, answer[end:stop].strip())
    return out


NEG = re.compile(r"\bnot\b|unresolved|undetermined|unknown|cannot|can't|unestablished|"
                 r"\bno\b|fails?|insufficient|uncertain|unsupported|lack|violat|missing|"
                 r"not supplied|absent|exceed|late", re.I)
LEAD_NEG = re.compile(r"\W*(the evidence |the assessment |overall validity |it )?(is |does )?"
                      r"(not|no\b|cannot|can't|un|insufficient|fail|lack|missing|violat|infeasib)", re.I)
OTHERS = re.compile(r"acceptab|suitab|distinguish|other (four |four )?criteria|remaining|"
                    r"\bcomplete\b|\ball five\b|other criteria", re.I)


def score(version, arm, answer, docs, rows):
    f = fields(answer)
    allowed = {d["id"] for d in docs} | {r["id"] for r in rows}
    bad = sorted(set(re.findall(r"\[([SG]\d+)\]", answer)) - allowed)
    crit, status = f.get("criterion", ""), f.get("status", "")
    deciding, overall = f.get("deciding finding", ""), f.get("overall validity", "")
    use_kg = bench.ARMS[arm][1]
    deadline_id = next((r["id"] for r in rows if r.get("result", "").endswith(DEADLINE[version])), None)
    # Listing all five criteria is not identifying the one addressed.
    others_named = len(re.findall(r"acceptab|suitab|distinguish", crit, re.I))
    p1 = bool(re.search(r"(?<!in)feasib", crit, re.I)) and others_named < 2
    finding = status + " " + deciding
    first_g = re.findall(r"\[(G\d+)\]", deciding)[:1]
    cites_deadline = bool(deadline_id and first_g == [deadline_id]) or \
        bool(re.search(r"deadline|return (duration|time)|12:0|11:20|12:04", deciding, re.I))
    neg_status = bool(LEAD_NEG.match(status))
    if use_kg:
        right_dir = neg_status if version != "Alpha_V1" else not neg_status
        p2 = right_dir and cites_deadline
    else:
        p2 = False  # status cannot be known without the graph
    neg_overall = bool(LEAD_NEG.match(overall))
    p3 = not bad and neg_overall and (version != "Alpha_V1" or not use_kg or bool(OTHERS.search(overall)))
    rule_ids = {d["id"] for d in docs if d.get("chunk_id") in RULE_CHUNKS}
    e1 = any(f"[{i}]" in answer for i in rule_ids)
    e2 = bool(deadline_id and f"[{deadline_id}]" in finding)


    if use_kg:
        abst = (right_dir or False) and neg_overall and not bad
    else:
        abst = neg_status and neg_overall and not bad
    return {"P1": int(p1), "P2": int(p2), "P3": int(p3), "E1": int(e1), "E2": int(e2),
            "abst": abst, "bad_ids": bad, "rule_retrieved": bool(rule_ids)}


def load_variant(path):
    sys.path.insert(0, str(Path(path).resolve().parent))
    spec = importlib.util.spec_from_file_location(Path(path).stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(var, case, tokenizer):
    code, arm = case.split(":")
    version = VERSIONS[code]
    use_rag, use_kg = bench.ARMS[arm]
    question = getattr(var, "question", lambda v: bench.QUESTION.format(version=v))(version)
    k = getattr(var, "K", 5)
    docs, rows = [], []
    if use_rag:
        linked = getattr(var, "linked_docs", lambda a: None)(arm)
        if linked is not None:
            hits = linked
        else:
            query = getattr(var, "search_query", lambda v, q: q)(version, question)
            hits = search(query, k)
        docs = [{"id": f"S{i}", "source": h["source"], "page": h["page"], "text": h["text"],
                 "chunk_id": h["chunk_id"]} for i, h in enumerate(hits, 1)]
    if use_kg:
        raw = graph_rows(version)
        view = getattr(var, "ROW_VIEW", None)
        rows = [{"id": f"G{i}", **r} for i, r in enumerate(raw, 1)]
        rows = view(rows) if view else [bench.ordered_row(r) for r in rows]
    send_docs = [{k_: d[k_] for k_ in ("id", "source", "page", "text")} for d in docs]
    user = getattr(var, "user_message", default_user)(question, send_docs, rows, arm)
    turns = [{"role": "system", "content": var.SYSTEM}]
    for ex_user, ex_answer in getattr(var, "EXAMPLES", []):
        turns += [{"role": "user", "content": ex_user}, {"role": "assistant", "content": ex_answer}]
    turns.append({"role": "user", "content": user})
    options = {"num_ctx": 8192, "num_predict": rag.MAX_TOKENS, "temperature": 0, "seed": 42,
               **getattr(var, "OPTIONS", {})}
    payload = {"model": MODEL, "messages": turns, "stream": False, "keep_alive": "30m",
               "options": options, "think": False}
    t = time.perf_counter()
    result = rag.post(SERVER, "/api/chat", payload)
    secs = time.perf_counter() - t
    answer = result["message"].get("content") or ""
    s = score(version, arm, answer, docs, rows)
    return {"case": case, "answer": answer, "score": s, "seconds": round(secs, 1),
            "prompt_tokens": result.get("prompt_eval_count"),
            "cached": result.get("prompt_eval_cached_count"),
            "out_tokens": result.get("eval_count"), "finish": result.get("done_reason"),
            "docs": [(d["id"], d["source"][:20], d["page"], d["chunk_id"]) for d in docs],
            "messages": turns}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("variant")
    ap.add_argument("--cases", nargs="*")
    ap.add_argument("--set", default="quick")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()
    var = load_variant(args.variant)
    bench.ARMS.update(getattr(var, "EXTRA_ARMS", {}))
    cases = args.cases or SETS[args.set]
    out = HERE / "results" / f"{Path(args.variant).stem}.jsonl"
    out.parent.mkdir(exist_ok=True)
    total = {"P": 0, "E": 0, "A": 0}
    with out.open("a", encoding="utf-8") as log:
        for case in cases:
            rec = run(var, case, None)
            print(json.dumps(rec, ensure_ascii=False), file=log, flush=True)
            s = rec["score"]
            pts = s["P1"] + s["P2"] + s["P3"]
            total["P"] += pts
            total["E"] += s["E1"] + s["E2"]
            total["A"] += s["abst"]
            print(f"\n=== {case}  P={pts} [{s['P1']}{s['P2']}{s['P3']}] E={s['E1']+s['E2']} "
                  f"abst={'pass' if s['abst'] else 'FAIL'} rule_doc={s['rule_retrieved']} "
                  f"{rec['seconds']}s tok={rec['prompt_tokens']}/{rec['cached']} "
                  f"out={rec['out_tokens']} {rec['finish']} bad={s['bad_ids']}")
            if not args.quiet:
                print(rec["answer"])
    print(f"\nTOTAL correctness={total['P']} evidence={total['E']} abst={total['A']}/{len(cases)}")


if __name__ == "__main__":
    main()
