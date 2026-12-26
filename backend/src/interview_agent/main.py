import asyncio

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from interview_agent.core.config import get_config
from interview_agent.api.routers import chat, ingestion, rag, audio
from interview_agent.utils.logger import logger


async def _warmup() -> None:
    """Preload the local STT model and warm the embedding connection.

    Done in the background so the server accepts requests immediately, and so
    the first interview question doesn't pay 30-40s of model loading.
    """
    try:
        from interview_agent.audio.stt import SpeechToText

        await SpeechToText().warmup()
    except Exception as exc:  # pragma: no cover - environment dependent
        logger.warning(f"STT warmup skipped: {exc}")

    try:
        from interview_agent.api.deps import get_chat_engine

        engine = get_chat_engine()
        await engine.retrieve_context("准备就绪")
    except Exception as exc:  # pragma: no cover - network dependent
        logger.warning(f"Embedding warmup skipped: {exc}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = get_config()
    logger.info(f"Starting Interview Agent on {config.server.host}:{config.server.port}")
    warmup_task = asyncio.create_task(_warmup(), name="startup-warmup")
    try:
        yield
    finally:
        if not warmup_task.done():
            warmup_task.cancel()
        logger.info("Shutting down Interview Agent")


def create_app() -> FastAPI:
    config = get_config()

    app = FastAPI(
        title="Interview Agent",
        description="RAG-enhanced interview assistant with audio monitoring",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.server.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register routers
    app.include_router(chat.router)
    app.include_router(ingestion.router)
    app.include_router(rag.router)
    app.include_router(audio.router)

    @app.get("/")
    async def root():
        return {
            "name": "Interview Agent",
            "version": "0.1.0",
            "docs": "/docs",
            "endpoints": {
                "chat": "/api/chat",
                "sessions": "/api/chat/sessions",
                "upload": "/api/ingestion/upload",
                "rag_items": "/api/rag/items",
                "rag_search": "/api/rag/search",
                "rag_stats": "/api/rag/stats",
                "rag_query": "/api/rag/query?q=...",
                "audio_devices": "/api/audio/devices",
                "audio_ws": "/api/audio/ws",
            },
        }

    return app


app = create_app()
