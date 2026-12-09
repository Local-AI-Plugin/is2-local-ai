"""Index brief passages in local RAG, one index per brief revision.

Uses the RAG pipeline's embedding model (software/rag, bge-small-en-v1.5) and FAISS.
Each revision is a separate index under software/rag/data/briefs/<key>/, keyed by
the revision IRI. Every row carries the revision IRI, revision label, document
SHA-256, paragraph ID, heading and original locator.

Isolation: search() takes a revision IRI and opens only that revision's index, so
a query cannot return another revision's passages, the doctrine corpus, the
Scenario 1 individuals or an answer key. Extraction does not use retrieval at all;
it receives the complete brief.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "rag"))
import rag  # noqa: E402

INDEX_ROOT = rag.ROOT / "data" / "briefs"


def index_dir(revision_iri, root=INDEX_ROOT):
    return Path(root) / hashlib.sha256(str(revision_iri).encode()).hexdigest()[:24]


def build(revision_iri, revision_label, parsed, *, root=INDEX_ROOT, model=None,
          progress=None):
    """Index one revision's passages. Re-indexing the same document is a no-op.

    `progress(phase)` is called with "weights" before the embedding model loads and
    "chunks" before the passages are embedded.
    """
    progress = progress or (lambda phase: None)
    import faiss

    target = index_dir(revision_iri, root)
    manifest_path = target / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["document_sha256"] != parsed.sha256:
            raise ValueError(f"{revision_label} is already indexed from a different document")
        return {**manifest, "reused": True}
    if model is None:
        progress("weights")
        model = rag.embedding_model()
    progress("chunks")
    rows = [{"revision": str(revision_iri), "revision_label": revision_label,
             "document_sha256": parsed.sha256, "paragraph": p.paragraph,
             "heading": p.heading, "locator": p.locator, "text": p.body}
            for p in parsed.passages]
    texts = [f"{r['heading']}: {r['text']}" if r["heading"] else r["text"] for r in rows]
    for text in texts:
        if len(model.tokenizer(text)["input_ids"]) > model.max_seq_length:
            raise ValueError("A passage exceeds the embedding limit")
    vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True,
                           show_progress_bar=False).astype("float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    target.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(target / "vectors.faiss"))
    (target / "passages.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    manifest = {"revision": str(revision_iri), "revision_label": revision_label,
                "document_sha256": parsed.sha256, "passages": len(rows),
                "built_utc": datetime.now(timezone.utc).isoformat(),
                "embedding": json.loads((rag.MODEL / "download_manifest.json")
                                        .read_text(encoding="utf-8"))}
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {**manifest, "reused": False}


def search(revision_iri, question, k=3, *, root=INDEX_ROOT, model=None):
    """Top-k passages of exactly one revision."""
    import faiss

    target = index_dir(revision_iri, root)
    if not (target / "manifest.json").exists():
        raise LookupError(f"No passage index for {revision_iri}")
    rows = json.loads((target / "passages.json").read_text(encoding="utf-8"))
    if any(row["revision"] != str(revision_iri) for row in rows):
        raise ValueError("Index rows belong to another revision")
    model = model or rag.embedding_model()
    vector = model.encode([rag.QUERY_PREFIX + question], normalize_embeddings=True,
                          convert_to_numpy=True).astype("float32")
    index = faiss.read_index(str(target / "vectors.faiss"))
    scores, ids = index.search(vector, min(k, len(rows)))
    return [{**rows[int(i)], "score": float(s)} for s, i in zip(scores[0], ids[0])]
