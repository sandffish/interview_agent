from fastapi import APIRouter, Depends, HTTPException, Query
from interview_agent.api.deps import get_rag, get_llm
from interview_agent.api.schemas.ingestion import (
    RAGListResponse,
    RAGSearchResponse,
    RAGStatsResponse,
    RAGItemResponse,
    RAGQueryResponse,
)
from interview_agent.core.rag_store import RagStore
from interview_agent.core.llm_client import LLMClient

router = APIRouter(prefix="/api/rag", tags=["rag"])


@router.get("/items", response_model=RAGListResponse)
async def list_items(
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    rag: RagStore = Depends(get_rag),
):
    """List RAG items with pagination."""
    data = rag.list_all(page=page, size=size)
    return RAGListResponse(**data)


@router.get("/search", response_model=RAGSearchResponse)
async def search(
    keyword: str = Query(..., min_length=1),
    rag: RagStore = Depends(get_rag),
):
    """Search RAG items by keyword."""
    items = rag.search(keyword)
    return RAGSearchResponse(items=[RAGItemResponse(**item) for item in items])


@router.delete("/items/{item_id}")
async def delete_item(
    item_id: str,
    rag: RagStore = Depends(get_rag),
):
    """Delete a RAG item by ID."""
    rag.delete([item_id])
    return {"deleted": item_id}


@router.get("/stats", response_model=RAGStatsResponse)
async def get_stats(
    rag: RagStore = Depends(get_rag),
):
    """Get RAG collection statistics."""
    stats = rag.get_stats()
    return RAGStatsResponse(**stats)


@router.get("/query", response_model=RAGQueryResponse)
async def query_rag(
    q: str = Query(..., min_length=1),
    top_k: int = Query(5, ge=1, le=20),
    rag: RagStore = Depends(get_rag),
):
    """Query RAG with semantic search (includes time-decay reranking)."""
    results = await rag.query(q, top_k=top_k)
    return RAGQueryResponse(query=q, results=results)


@router.get("/llm/providers")
async def list_providers(
    llm: LLMClient = Depends(get_llm),
):
    """List available LLM providers."""
    return {"providers": llm.list_providers()}
