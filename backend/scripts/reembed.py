"""Rebuild the RAG collection with the currently configured embedder.

Switching embedding provider/model changes the vector dimension, and ChromaDB
requires every vector in a collection to share one dimension. This script
re-embeds the existing chunks in place (no LLM calls, no re-import needed).

The old collection is renamed to ``<name>_backup_<timestamp>`` so nothing is
lost if anything goes wrong.

Usage:  python backend/scripts/reembed.py
"""
import asyncio
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, str((__import__("pathlib").Path(__file__).resolve().parent.parent / "src")))

import chromadb

from interview_agent.core.config import get_config
from interview_agent.core.embeddings import Embedder

BATCH = 32


async def main() -> int:
    cfg = get_config()
    name = cfg.rag.collection_name
    print(f"persist_dir: {cfg.rag.persist_dir}")
    print(f"collection : {name}")

    client = chromadb.PersistentClient(path=cfg.rag.persist_dir)
    old = client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})
    total = old.count()
    print(f"existing   : {total} chunks")
    if total == 0:
        print("nothing to migrate.")
        return 0

    data = old.get(include=["documents", "metadatas"])
    ids, docs, metas = data["ids"], data["documents"], data["metadatas"]

    embedder = Embedder(cfg)
    model = cfg.embedding.local.model if embedder.provider == "local" else cfg.embedding.api.model
    print(f"embedder   : provider={embedder.provider} model={model}\n")

    t0 = time.perf_counter()
    vectors: list[list[float]] = []
    for i in range(0, len(docs), BATCH):
        vectors.extend(await embedder.embed(docs[i:i + BATCH]))
        print(f"  embedded {min(i + BATCH, len(docs))}/{len(docs)}", end="\r", flush=True)
    elapsed = time.perf_counter() - t0
    print(f"  embedded {len(vectors)}/{len(docs)} chunks in {elapsed:.2f}s (dim={len(vectors[0])})")

    backup = f"{name}_backup_{datetime.now():%Y%m%d_%H%M%S}"
    old.modify(name=backup)
    print(f"\nold collection renamed -> {backup}")

    new = client.create_collection(name=name, metadata={"hnsw:space": "cosine"})
    for i in range(0, len(docs), 256):
        new.add(
            ids=ids[i:i + 256],
            documents=docs[i:i + 256],
            metadatas=metas[i:i + 256],
            embeddings=vectors[i:i + 256],
        )
    print(f"rebuilt '{name}': {new.count()} chunks")

    query_vec = await embedder.embed_one("RAG 检索优化 怎么做")
    result = new.query(query_embeddings=[query_vec], n_results=3)
    print("\nretrieval smoke test:")
    for doc in result["documents"][0]:
        print(f"  - {doc[:70].replace(chr(10), ' ')}")

    print(f"\nDone. Old vectors kept as '{backup}' (delete it once you are happy).")
    return 0


sys.exit(asyncio.run(main()))