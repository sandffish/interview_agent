import uuid
import chromadb
from datetime import datetime, timezone
from typing import Optional
from interview_agent.core.config import AppConfig, get_config
from interview_agent.core.embeddings import Embedder
from interview_agent.core.reranker import TimeDecayReranker
from interview_agent.utils.logger import logger
from interview_agent.utils.text import split_text, clean_text


class RagStore:
    """ChromaDB-backed RAG store with time-decay reranking."""

    def __init__(
        self,
        config: AppConfig | None = None,
        embedder: Optional[Embedder] = None,
    ):
        self._config = config or get_config()
        self._embedder = embedder or Embedder(self._config)
        self._reranker = TimeDecayReranker(self._config)

        self._client = chromadb.PersistentClient(
            path=self._config.rag.persist_dir,
        )
        self._collection = self._client.get_or_create_collection(
            name=self._config.rag.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            f"RagStore initialized: collection='{self._config.rag.collection_name}', "
            f"count={self._collection.count()}"
        )

    async def add(self, content: str, source: str, metadata: Optional[dict] = None):
        """Store a record: chunk -> embed -> persist."""
        metadata = metadata or {}
        now_iso = datetime.now(timezone.utc).isoformat()

        # Inject timestamp
        if "created_at" not in metadata:
            metadata["created_at"] = now_iso
        metadata["source"] = source

        content = clean_text(content)
        chunks = split_text(
            content,
            chunk_size=self._config.rag.chunk_size,
            overlap=self._config.rag.chunk_overlap,
        )
        embeddings = await self._embedder.embed(chunks)

        for i, (chunk, embedding) in enumerate(zip(chunks, embeddings)):
            doc_id = str(uuid.uuid4())
            chunk_metadata = {
                **metadata,
                "chunk_index": i,
                "total_chunks": len(chunks),
            }
            self._collection.add(
                ids=[doc_id],
                embeddings=[embedding],
                documents=[chunk],
                metadatas=[chunk_metadata],
            )

        logger.info(f"Added record from source='{source}': {len(chunks)} chunks")

    async def query(
        self,
        query_text: str,
        top_k: int = 5,
        filters: Optional[dict] = None,
    ) -> list[dict]:
        """Retrieve relevant context with time-decay reranking."""
        # Determine how many candidates to fetch
        n_results = top_k
        if self._reranker.enabled:
            n_results = min(self._reranker.candidate_count, self._collection.count() or top_k)
            n_results = max(n_results, top_k)

        query_embedding = await self._embedder.embed_one(query_text)
        if not query_embedding:
            logger.warning("Empty query embedding, returning empty results")
            return []

        results = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=filters,
        )

        # Flatten results
        candidates = []
        if results and results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                candidates.append({
                    "content": doc,
                    "distance": results["distances"][0][i] if results.get("distances") else 0.5,
                    "metadata": results["metadatas"][0][i] if results.get("metadatas") else {},
                    "id": results["ids"][0][i] if results.get("ids") else str(i),
                })

        # Rerank
        reranked = self._reranker.rerank(candidates, top_k)
        return reranked

    def list_all(self, page: int = 1, size: int = 20) -> dict:
        """Paginated listing of all stored records."""
        count = self._collection.count()
        all_data = self._collection.get(
            limit=size,
            offset=(page - 1) * size,
        )
        items = []
        if all_data and all_data["documents"]:
            for i, doc in enumerate(all_data["documents"]):
                items.append({
                    "id": all_data["ids"][i],
                    "content": doc,
                    "metadata": all_data["metadatas"][i] if all_data.get("metadatas") else {},
                })
        return {
            "items": items,
            "total": count,
            "page": page,
            "size": size,
            "pages": (count + size - 1) // size if size > 0 else 1,
        }

    def search(self, keyword: str) -> list[dict]:
        """Keyword search through documents."""
        results = self._collection.get(
            where_document={"$contains": keyword},
        )
        items = []
        if results and results["documents"]:
            for i, doc in enumerate(results["documents"]):
                items.append({
                    "id": results["ids"][i],
                    "content": doc,
                    "metadata": results["metadatas"][i] if results.get("metadatas") else {},
                })
        return items

    def delete(self, ids: list[str]):
        """Delete records by ID."""
        self._collection.delete(ids=ids)
        logger.info(f"Deleted {len(ids)} records")

    def get_stats(self) -> dict:
        """Get collection statistics."""
        count = self._collection.count()
        all_meta = self._collection.get(include=["metadatas"])
        sources: dict[str, int] = {}
        types: dict[str, int] = {}
        if all_meta and all_meta.get("metadatas"):
            for meta in all_meta["metadatas"]:
                src = meta.get("source", "unknown")
                sources[src] = sources.get(src, 0) + 1
                t = meta.get("type", "unknown")
                types[t] = types.get(t, 0) + 1
        return {
            "total_chunks": count,
            "by_source": sources,
            "by_type": types,
        }
