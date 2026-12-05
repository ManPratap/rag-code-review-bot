"""
Owns all Chroma read/write operations.

Three collections per repo, kept separate rather than blended into one:

  code_chunks     - functions/classes from code_analyser.py
  review_history  - past PR review comments (github_service.fetch_past_review_comments)
  style_guide     - CONTRIBUTING.md / style docs, chunked as prose

Kept apart because rag_engine.py retrieves and weights them differently —
"similar code" and "relevant style rule" are different questions with
different noise profiles, and blending them into one similarity search
just makes the top-k noisier.
"""

import os
import chromadb
from chromadb.utils import embedding_functions

from app.core.config import settings
from app.services.github_service import walk_source_files
from app.services.code_analyser import chunk_file

os.makedirs(settings.chroma_persist_dir, exist_ok=True)
_client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
_embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=settings.embedding_model)


def _collection(name: str, repo_full_name: str):
    safe_repo = repo_full_name.replace("/", "__")
    return _client.get_or_create_collection(
        name=f"{name}__{safe_repo}",
        embedding_function=_embed_fn,
    )


def index_repository(repo_full_name: str, local_path: str) -> int:
    collection = _collection("code_chunks", repo_full_name)

    ids, documents, metadatas = [], [], []
    for abs_path in walk_source_files(local_path):
        rel_path = os.path.relpath(abs_path, local_path)
        try:
            with open(abs_path, "rb") as f:
                source_bytes = f.read()
        except OSError:
            continue

        for i, chunk in enumerate(chunk_file(rel_path, source_bytes)):
            if not chunk.content.strip():
                continue
            ids.append(f"{rel_path}::{i}::{chunk.start_line}")
            documents.append(chunk.content)
            metadatas.append({
                "file_path": chunk.file_path,
                "start_line": chunk.start_line,
                "end_line": chunk.end_line,
                "symbol_name": chunk.symbol_name or "",
                "chunk_type": chunk.chunk_type,
            })

    if ids:
        BATCH = 100
        for i in range(0, len(ids), BATCH):
            collection.upsert(
                ids=ids[i:i + BATCH],
                documents=documents[i:i + BATCH],
                metadatas=metadatas[i:i + BATCH],
            )

    return len(ids)


def index_review_history(repo_full_name: str, comments: list[dict]):
    if not comments:
        return
    collection = _collection("review_history", repo_full_name)
    collection.upsert(
        ids=[c["id"] for c in comments],
        documents=[c["body"] for c in comments],
        metadatas=[{"file_path": c["file_path"], "verdict": c.get("verdict", "unknown")} for c in comments],
    )


def index_style_guide(repo_full_name: str, text: str, source_name: str = "CONTRIBUTING.md"):
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        return
    collection = _collection("style_guide", repo_full_name)
    collection.upsert(
        ids=[f"{source_name}::{i}" for i in range(len(paragraphs))],
        documents=paragraphs,
        metadatas=[{"source": source_name} for _ in paragraphs],
    )


def get_collections(repo_full_name: str):
    return {
        "code_chunks": _collection("code_chunks", repo_full_name),
        "review_history": _collection("review_history", repo_full_name),
        "style_guide": _collection("style_guide", repo_full_name),
    }


def semantic_search(repo_full_name: str, query: str, top_k: int = 5) -> list[dict]:
    """Powers the Knowledgebase page — free-text search across the
    indexed codebase ('where is authentication handled?')."""
    collection = _collection("code_chunks", repo_full_name)
    results = collection.query(query_texts=[query], n_results=top_k)

    if not results["documents"] or not results["documents"][0]:
        return []

    out = []
    for doc, meta, dist in zip(results["documents"][0], results["metadatas"][0], results["distances"][0]):
        out.append({
            "file_path": meta["file_path"],
            "symbol_name": meta.get("symbol_name") or None,
            "start_line": meta["start_line"],
            "end_line": meta["end_line"],
            "snippet": doc[:400],
            "distance": dist,
        })
    return out
