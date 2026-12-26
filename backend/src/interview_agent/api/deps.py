from fastapi import Depends
from interview_agent.core.config import AppConfig, get_config
from interview_agent.core.llm_client import LLMClient
from interview_agent.core.rag_store import RagStore
from interview_agent.chat.engine import ChatEngine
from interview_agent.ingestion.importer import Importer

# Singletons
_llm: LLMClient | None = None
_rag: RagStore | None = None
_chat: ChatEngine | None = None
_importer: Importer | None = None


def get_app_config() -> AppConfig:
    return get_config()


def get_llm() -> LLMClient:
    global _llm
    if _llm is None:
        _llm = LLMClient()
    return _llm


def get_rag() -> RagStore:
    global _rag
    if _rag is None:
        _rag = RagStore()
    return _rag


def get_chat_engine() -> ChatEngine:
    global _chat
    if _chat is None:
        _chat = ChatEngine(get_llm(), get_rag())
    return _chat


def get_importer() -> Importer:
    global _importer
    if _importer is None:
        _importer = Importer(get_llm(), get_rag())
    return _importer
