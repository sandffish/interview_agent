from pydantic import BaseModel
from typing import Optional


class ImportTextRequest(BaseModel):
    content: str
    source_name: str = "direct_input"


class ImportResultResponse(BaseModel):
    file_path: str
    conversations_found: int
    summaries_stored: int
    errors: list[str]
    success: bool


class RAGItemResponse(BaseModel):
    id: str
    content: str
    metadata: dict


class RAGListResponse(BaseModel):
    items: list[RAGItemResponse]
    total: int
    page: int
    size: int
    pages: int


class RAGSearchResponse(BaseModel):
    items: list[RAGItemResponse]


class RAGStatsResponse(BaseModel):
    total_chunks: int
    by_source: dict[str, int]
    by_type: dict[str, int]


class RAGQueryResponse(BaseModel):
    query: str
    results: list[dict]
