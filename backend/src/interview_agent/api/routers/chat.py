import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from interview_agent.api.deps import get_chat_engine
from interview_agent.api.schemas.chat import ChatRequest
from interview_agent.chat.engine import ChatEngine
from interview_agent.utils.logger import logger

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.get("/sessions")
async def list_sessions(
    chat: ChatEngine = Depends(get_chat_engine),
) -> list[dict]:
    return chat.session_manager.list_sessions()


@router.post("")
async def chat(
    req: ChatRequest,
    chat_engine: ChatEngine = Depends(get_chat_engine),
):
    """Send a message and get a streamed response via SSE."""
    if req.session_id:
        session = chat_engine.session_manager.get_session(req.session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")
    else:
        session = chat_engine.create_session(provider=req.provider)

    session_id = session.id
    user_message = req.message

    async def event_stream():
        full_response = ""
        try:
            yield f"data: {json.dumps({'type': 'session', 'session_id': session_id})}\n\n"

            async for chunk in chat_engine.chat(user_message, session, req.provider):
                full_response += chunk
                yield f"data: {json.dumps({'type': 'chunk', 'content': chunk})}\n\n"

            # Signal completion with question + answer for manual save
            yield f"data: {json.dumps({'type': 'done', 'turn': session.turn_counter, 'question': user_message, 'answer': full_response})}\n\n"

        except Exception as e:
            logger.error(f"Chat stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': str(e)})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/save")
async def save_turn(
    req: dict,
    chat_engine: ChatEngine = Depends(get_chat_engine),
):
    """Manually save a Q&A turn to RAG knowledge base."""
    question = req.get("question", "")
    answer = req.get("answer", "")
    if not question or not answer:
        raise HTTPException(status_code=400, detail="question and answer are required")

    success = await chat_engine.save_turn_to_rag(0, question, answer)
    return {"saved": success}
