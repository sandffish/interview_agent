import uuid
from dataclasses import dataclass, field
from typing import List, Optional
from interview_agent.core.config import AppConfig, get_config
from interview_agent.core.rag_store import RagStore
from interview_agent.core.llm_client import LLMClient
from interview_agent.ingestion.summarizer import ConversationSummarizer
from interview_agent.utils.logger import logger


@dataclass
class TurnRecord:
    turn: int
    question: str
    answer: str


@dataclass
class Session:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    turn_counter: int = 0
    turns: List[TurnRecord] = field(default_factory=list)
    provider: Optional[str] = None

    def add_turn(self, question: str, answer: str):
        self.turn_counter += 1
        self.turns.append(TurnRecord(self.turn_counter, question, answer))

    def should_trigger_summary(self, interval: int) -> bool:
        return self.turn_counter > 0 and self.turn_counter % interval == 0

    def get_transcript(self) -> str:
        lines = []
        for t in self.turns:
            lines.append(f"用户: {t.question}\n助手: {t.answer}\n")
        return "\n".join(lines)

    def get_recent_transcript(self) -> str:
        """Get transcript up to and including the current turn."""
        return self.get_transcript()


class SessionManager:
    """Manages chat sessions, turn counting, and session summary triggers."""

    def __init__(
        self,
        llm: LLMClient,
        rag: RagStore,
        config: AppConfig | None = None,
    ):
        self._llm = llm
        self._rag = rag
        self._config = config or get_config()
        self._summarizer = ConversationSummarizer(llm)
        self._sessions: dict[str, Session] = {}

    def create_session(self, provider: Optional[str] = None) -> Session:
        session = Session(provider=provider)
        self._sessions[session.id] = session
        logger.info(f"Created session: {session.id}")
        return session

    def get_session(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)

    def list_sessions(self) -> list[dict]:
        return [
            {
                "id": s.id,
                "turn_count": s.turn_counter,
                "provider": s.provider or self._config.llm.default_provider,
            }
            for s in self._sessions.values()
        ]

    async def maybe_trigger_session_summary(self, session: Session) -> Optional[str]:
        """If turn counter hits interval, generate and store a session summary."""
        interval = self._config.rag.session_summary.trigger_interval
        if not session.should_trigger_summary(interval):
            return None

        transcript = session.get_transcript()
        turn_range = f"1-{session.turn_counter}"

        logger.info(
            f"Triggering session summary: session={session.id}, "
            f"turns={turn_range}"
        )

        summary = await self._summarizer.summarize_session(
            transcript=transcript,
            turn_range=turn_range,
            session_id=session.id,
        )

        await self._rag.add(
            content=summary,
            source="session_summary",
            metadata={
                "type": "session_summary",
                "session_id": session.id,
                "turn_range": turn_range,
            },
        )

        logger.info(f"Session summary stored: session={session.id}")
        return summary
