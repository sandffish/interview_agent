import asyncio
import threading
from typing import List, Optional

from openai import AsyncOpenAI

from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger

# Share SentenceTransformer instances across Embedder objects (startup warmup
# and the RAG store each build one).
_ST_MODEL_CACHE: dict[tuple, object] = {}
_ST_MODEL_LOCK = threading.Lock()


class Embedder:
    """Embedding client with two interchangeable backends.

    ``local`` - sentence-transformers on CPU (BAAI/bge-small-zh-v1.5).
                ~80ms per query, works offline, 512-dim. **Default.**
    ``api``   - SiliconFlow / OpenAI-compatible endpoint. Measured ~18s per
                query from this machine, far too slow for the live interview
                loop, so it is only used when explicitly selected.
    """

    # bge-zh models want this instruction prepended on the *query* side only.
    QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："

    def __init__(self, config: AppConfig | None = None):
        self._config = config or get_config()
        emb = self._config.embedding
        self._provider = (emb.provider or "local").lower()
        self._dim: Optional[int] = None
        self._client = None
        self._model = ""
        self._st_model = None
        self._local_cfg = emb.local

        if self._provider == "api":
            api_cfg = emb.api
            self._client = AsyncOpenAI(
                base_url=api_cfg.base_url,
                api_key=api_cfg.api_key,
                timeout=float(getattr(api_cfg, "timeout_s", 20) or 20),
                max_retries=0,
            )
            self._model = api_cfg.model
            logger.info(f"Initialized Embedder: provider=api model={self._model}")
        else:
            self._model = self._local_cfg.model
            logger.info(f"Initialized Embedder: provider=local model={self._model}")

    # ------------------------------------------------------------------
    # Info
    # ------------------------------------------------------------------

    @property
    def provider(self) -> str:
        return self._provider

    @property
    def dim(self) -> Optional[int]:
        return self._dim

    # ------------------------------------------------------------------
    # Local backend
    # ------------------------------------------------------------------

    def _load_local(self):
        if self._st_model is not None:
            return
        from sentence_transformers import SentenceTransformer

        key = (self._local_cfg.model, self._local_cfg.device)
        with _ST_MODEL_LOCK:
            model = _ST_MODEL_CACHE.get(key)
            if model is None:
                model = SentenceTransformer(
                    self._local_cfg.model,
                    device=self._local_cfg.device,
                )
                _ST_MODEL_CACHE[key] = model
                logger.info(f"Local embedder loaded: {self._local_cfg.model}")
        self._st_model = model

    def _encode_sync(self, texts: List[str], is_query: bool) -> List[List[float]]:
        self._load_local()
        payload = list(texts)
        if is_query and self._local_cfg.query_instruction:
            payload = [self.QUERY_INSTRUCTION + t for t in payload]
        vectors = self._st_model.encode(
            payload,
            batch_size=self._local_cfg.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [v.tolist() for v in vectors]

    # ------------------------------------------------------------------
    # API backend
    # ------------------------------------------------------------------

    async def _embed_api(self, texts: List[str]) -> List[List[float]]:
        response = await self._client.embeddings.create(input=texts, model=self._model)
        return [item.embedding for item in response.data]

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Embed documents (no query instruction)."""
        if not texts:
            return []
        if self._provider == "api":
            embeddings = await self._embed_api(texts)
        else:
            embeddings = await asyncio.to_thread(self._encode_sync, texts, False)
        if self._dim is None and embeddings:
            self._dim = len(embeddings[0])
            logger.info(f"Embedding dimension: {self._dim}")
        return embeddings

    async def embed_one(self, text: str) -> List[float]:
        """Embed a single *query* string (adds the bge retrieval instruction)."""
        if not text:
            return []
        if self._provider == "api":
            result = await self._embed_api([text])
        else:
            result = await asyncio.to_thread(self._encode_sync, [text], True)
        if self._dim is None and result:
            self._dim = len(result[0])
            logger.info(f"Embedding dimension: {self._dim}")
        return result[0] if result else []

    async def warmup(self) -> None:
        if self._provider != "api":
            try:
                await asyncio.to_thread(self._load_local)
                await self.embed_one("预热")
            except Exception as exc:  # pragma: no cover - environment dependent
                logger.warning(f"Embedder warmup skipped: {exc}")