"""Show the top-5 RAG hits for each query; * marks a rule chunk."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import iterate
for q in sys.argv[1:]:
    print("\n#", q)
    for h in iterate.search(q, 5):
        mark = "*" if h["chunk_id"] in iterate.RULE_CHUNKS else " "
        print(mark, h["chunk_id"].split(":",1)[1], h["source"][:25], h["text"][:90].replace("\n"," "))
