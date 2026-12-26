from pydantic import BaseModel
from typing import Optional


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    provider: Optional[str] = None


class ChatSessionInfo(BaseModel):
    id: str
    turn_count: int
    provider: str


class RAGContextItem(BaseModel):
    content: str
    metadata: dict
    final_score: Optional[float] = None
    similarity: Optional[float] = None
    time_factor: Optional[float] = None
    days_old: Optional[float] = None
