from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from langchain.tools import tool
from rank_bm25 import BM25Okapi

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RRF_K = 60
TOP_N = 5
SECTION_CHARS = 1200
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "docs_embeddings"

_EMBEDDER: Any = None
_EMBED_ERROR: str | None = None


def _tokenize(text: str) -> list[str]:
    return [part for part in "".join(ch.lower() if ch.isalnum() else " " for ch in text).split() if part]


def _docs_dir(project_dir: Path) -> Path:
    return project_dir / "templates" / "docs"


def split_by_heading(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, str]] = []
    heading = "Introduction"
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            if body or sections:
                sections.append((heading, "\n".join(body).strip()))
            heading = line.lstrip("#").strip() or heading
            body = []
            continue
        body.append(line)
    sections.append((heading, "\n".join(body).strip()))
    return [(h, t) for h, t in sections if h or t]


def load_doc_chunks(project_dir: Path) -> list[dict[str, str]]:
    folder = _docs_dir(project_dir)
    if not folder.is_dir():
        return []
    chunks: list[dict[str, str]] = []
    for path in sorted(folder.glob("*.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        rel = path.resolve().relative_to(project_dir.resolve()).as_posix()
        for heading, body in split_by_heading(text):
            indexed = f"{heading}\n{body}".strip()
            chunks.append(
                {
                    "id": f"{rel}#{heading}",
                    "path": rel,
                    "heading": heading,
                    "text": indexed,
                }
            )
    return chunks


def _content_hash(chunks: list[dict[str, str]]) -> str:
    blob = "\n".join(f"{c['path']}\n{c['text']}" for c in chunks)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _get_embedder() -> Any | None:
    global _EMBEDDER, _EMBED_ERROR
    if _EMBEDDER is not None:
        return _EMBEDDER
    if _EMBED_ERROR is not None:
        return None
    try:
        from fastembed import TextEmbedding

        _EMBEDDER = TextEmbedding(model_name=EMBED_MODEL)
        return _EMBEDDER
    except Exception as exc:
        _EMBED_ERROR = f"{type(exc).__name__}: {exc}"[:200]
        return None


def _embed_texts(texts: list[str]) -> list[list[float]] | None:
    embedder = _get_embedder()
    if embedder is None:
        return None
    try:
        vectors = list(embedder.embed(texts))
        return [list(map(float, vec)) for vec in vectors]
    except Exception as exc:
        global _EMBED_ERROR
        _EMBED_ERROR = f"{type(exc).__name__}: {exc}"[:200]
        return None


def _cache_path(digest: str) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{digest}.json"


def load_or_build_embeddings(chunks: list[dict[str, str]]) -> list[list[float]] | None:
    if not chunks:
        return None
    digest = _content_hash(chunks)
    path = _cache_path(digest)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list) and len(data) == len(chunks):
                return data
        except Exception:
            pass
    vectors = _embed_texts([c["text"] for c in chunks])
    if vectors is None:
        return None
    path.write_text(json.dumps(vectors), encoding="utf-8")
    return vectors


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _rank_bm25(chunks: list[dict[str, str]], question: str) -> list[int]:
    corpus = [_tokenize(c["text"]) or ["_"] for c in chunks]
    scores = BM25Okapi(corpus).get_scores(_tokenize(question) or ["_"])
    return sorted(range(len(chunks)), key=lambda i: float(scores[i]), reverse=True)


def _rank_vectors(doc_vecs: list[list[float]], query_vec: list[float]) -> list[int]:
    scores = [_cosine(query_vec, vec) for vec in doc_vecs]
    return sorted(range(len(doc_vecs)), key=lambda i: scores[i], reverse=True)


def reciprocal_rank_fusion(rank_lists: list[list[int]], k: int = RRF_K) -> list[int]:
    scores: dict[int, float] = {}
    for ranks in rank_lists:
        for rank, idx in enumerate(ranks, start=1):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda i: scores[i], reverse=True)


def _rank_query(chunks: list[dict[str, str]], question: str, vectors: list[list[float]] | None) -> list[int]:
    bm25_ranks = _rank_bm25(chunks, question)
    if vectors is None:
        return bm25_ranks
    query_vecs = _embed_texts([question])
    if query_vecs is None:
        return bm25_ranks
    dense_ranks = _rank_vectors(vectors, query_vecs[0])
    return reciprocal_rank_fusion([bm25_ranks, dense_ranks])


def search_docs_text(project_dir: str | Path, question: str, extra_phrases: list[str] | None = None) -> str:
    root = Path(project_dir).resolve()
    chunks = load_doc_chunks(root)
    if not chunks:
        return "No documentation files found under templates/docs."
    queries = [question] + [p for p in (extra_phrases or []) if str(p).strip()]
    vectors = load_or_build_embeddings(chunks)
    note = ""
    if vectors is None:
        why = _EMBED_ERROR or "embedding model unavailable"
        note = f"Embedding model could not be used ({why}). Using BM25 only.\n"
    rank_lists = [_rank_query(chunks, q, vectors) for q in queries]
    ordered = reciprocal_rank_fusion(rank_lists) if len(rank_lists) > 1 else rank_lists[0]
    lines = [note + f"Top matches for {question!r}:"]
    for idx in ordered[:TOP_N]:
        chunk = chunks[idx]
        snippet = chunk["text"][:SECTION_CHARS]
        heading = chunk.get("heading") or ""
        lines.append(f"Document: {chunk['path']}\nSection: {heading}\n{snippet}")
    return "\n\n".join(lines)


def make_search_docs_tool(project_dir: str | Path):
    root = Path(project_dir).resolve()

    @tool
    def search_docs(question: str) -> str:
        """Search project documentation in templates/docs with keyword and meaning search."""
        try:
            return search_docs_text(root, question)
        except Exception as exc:
            return f"Could not search docs: {exc}"

    return search_docs
