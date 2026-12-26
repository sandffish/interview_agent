import math
from datetime import datetime, timezone
from typing import List, Dict, Any
from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger


class TimeDecayReranker:
    """Time-decay reranker for RAG retrieval results.

    Reorders candidates by: final_score = similarity * exp(-lambda * days_old)
    """

    def __init__(self, config: AppConfig | None = None):
        self._config = config or get_config()
        self._enabled = self._config.rag.rerank.enabled
        self._lambda = self._config.rag.rerank.decay_lambda
        self._top_n = self._config.rag.rerank.rerank_top_n
        logger.info(
            f"Reranker initialized: enabled={self._enabled}, "
            f"lambda={self._lambda}, rerank_top_n={self._top_n}"
        )

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def candidate_count(self) -> int:
        """Number of candidates to retrieve before reranking."""
        return self._top_n

    def rerank(
        self,
        candidates: List[Dict[str, Any]],
        top_k: int,
    ) -> List[Dict[str, Any]]:
        """Rerank candidates by time-decayed score.

        Args:
            candidates: List of dicts with keys: 'content', 'distance', 'metadata'
            top_k: Number of results to return after reranking

        Returns:
            Reordered list of candidates
        """
        if not self._enabled or len(candidates) <= 1:
            return candidates[:top_k]

        now = datetime.now(timezone.utc)
        scored = []

        for cand in candidates:
            # Convert chroma distance to similarity (cosine distance: 0=identical, 2=opposite)
            distance = cand.get("distance", 0.5)
            similarity = max(0.0, 1.0 - distance)

            # Parse created_at timestamp
            created_at_str = cand.get("metadata", {}).get("created_at", "")
            if created_at_str:
                try:
                    created_at = datetime.fromisoformat(
                        created_at_str.replace("Z", "+00:00")
                    )
                    if created_at.tzinfo is None:
                        created_at = created_at.replace(tzinfo=timezone.utc)
                    days_old = (now - created_at).total_seconds() / 86400.0
                except (ValueError, TypeError):
                    days_old = 0.0
            else:
                days_old = 0.0

            # Time decay factor
            time_factor = math.exp(-self._lambda * days_old)
            final_score = similarity * time_factor

            scored.append({
                **cand,
                "similarity": similarity,
                "days_old": days_old,
                "time_factor": time_factor,
                "final_score": final_score,
            })

        scored.sort(key=lambda x: x["final_score"], reverse=True)
        result = scored[:top_k]

        logger.debug(
            f"Reranked {len(candidates)} candidates -> {len(result)} results. "
            f"Top score: {result[0]['final_score']:.4f}" if result else "No results"
        )
        return result
