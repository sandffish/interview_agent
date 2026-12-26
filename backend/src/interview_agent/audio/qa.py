"""Live interview Q&A pipeline.

Design goal: **the interviewer's question must come back to the screen as fast as
possible**. Instead of doing "detect question -> then answer" as two LLM round
trips, we make ONE streaming call whose very first line is the cleaned-up
question. The parser below releases that question the instant its line is
complete (usually a few hundred ms into the stream) and treats everything after
it as the spoken-style answer.

Wire format requested from the model::

    question: <one-line restatement of the interviewer's question>
    answer:   <spoken-style answer>

If the transcript contains nothing worth answering the model replies with the
question marker followed by the word meaning "none".
"""

import asyncio
import re
import time
from typing import AsyncGenerator, Iterable, Optional

from interview_agent.chat.engine import ChatEngine
from interview_agent.chat.session import Session
from interview_agent.core.config import AppConfig, get_config
from interview_agent.utils.logger import logger


# --------------------------------------------------------------------------
# Format parsing helpers
# --------------------------------------------------------------------------

_QUESTION_LINE = re.compile(
    r"^[\s>*_#\-•\d\.\)\(]*\**\s*"
    r"(?:面试官(?:问的|提出的)?\s*问题|问题|提问|QUESTION)\s*\**\s*[:：]\s*\**\s*",
    re.IGNORECASE,
)

_ANSWER_LINE = re.compile(
    r"^[\s>*_#\-•\d\.\)\(]*\**\s*"
    r"(?:回答|答案|回复|作答|ANSWER)\s*\**\s*[:：]\s*\**\s*",
    re.IGNORECASE,
)

# Text that could still grow into a full answer marker, so we hold it back briefly.
_PARTIAL_ANSWER = re.compile(
    r"^[\s>*_#\-•\d\.\)\(]*\**\s*(?:回|回答|答|答案|回复|作|作答|a|an|ans|answ|answer)?\**\s*[:：]?\s*$",
    re.IGNORECASE,
)

_INLINE_ANSWER = re.compile(
    r"[\s*_#]*\**\s*(?:回答|答案|回复|作答)\s*\**\s*[:：]\s*",
)

_NO_QUESTION = {
    "无", "无问题", "没有", "没有提问", "暂无", "略", "none", "null", "n/a", "na", "-", "—", "（无）", "(无)",
}

_EDGE_CHARS = " \t\r\n*_#>`:-—•\"'“”《》[]【】"


def clean_fragment(text: str) -> str:
    """Strip markdown/punctuation noise the model may wrap around text."""
    return (text or "").strip().strip(_EDGE_CHARS).strip()


def is_no_question(question: str) -> bool:
    normalized = clean_fragment(question).rstrip("。.！!？?").strip().lower()
    return normalized in _NO_QUESTION


# --------------------------------------------------------------------------
# Streaming parser (pure logic, unit-testable, no I/O)
# --------------------------------------------------------------------------

class QuestionFirstParser:
    """Split a streamed question/answer response into events.

    Events are (kind, text, meta) tuples where kind is "question" or "answer".
    """

    def __init__(self, fallback_question: str = "", max_head_chars: int = 240):
        self.fallback_question = (fallback_question or "").strip()
        self.max_head_chars = max_head_chars
        self._buf = ""
        self._stage = "question"
        self._question = ""
        self._skipped = False
        self._answer_started = False
        self._pending_prefix = ""
        self._awaiting_question_text = False

    # -- public API --------------------------------------------------------

    def feed(self, chunk: str) -> list[tuple[str, str, dict]]:
        if not chunk:
            return []
        self._buf += chunk
        events: list[tuple[str, str, dict]] = []
        if self._stage == "question":
            events.extend(self._extract_question())
        if self._stage == "answer":
            events.extend(self._drain_answer())
        return events

    def finish(self) -> list[tuple[str, str, dict]]:
        events: list[tuple[str, str, dict]] = []
        if self._stage == "question":
            tail = self._buf
            self._buf = ""
            match = _QUESTION_LINE.match(tail)
            question = clean_fragment(tail[match.end():]) if match else ""
            if not question and self._awaiting_question_text:
                question = clean_fragment(tail)
            if question:
                events.extend(self._finish_question(question))
            else:
                events.extend(self._fallback_to_answer(tail))
        events.extend(self._drain_answer(force=True))
        return events

    @property
    def question(self) -> str:
        return self._question

    @property
    def skipped(self) -> bool:
        return self._skipped

    # -- internals ---------------------------------------------------------

    def _extract_question(self) -> list[tuple[str, str, dict]]:
        events: list[tuple[str, str, dict]] = []
        while self._stage == "question":
            line, sep, rest = self._buf.partition("\n")
            if not sep:
                if len(self._buf) > self.max_head_chars:
                    # Model ignored the format entirely; the whole thing is the answer.
                    events.extend(self._fallback_to_answer(self._buf))
                    self._buf = ""
                return events

            self._buf = rest
            match = _QUESTION_LINE.match(line)
            if match:
                question = clean_fragment(line[match.end():])
                if not question:
                    # Marker with the actual question on the following line.
                    self._awaiting_question_text = True
                    continue
                return events + self._finish_question(question)
            if not line.strip():
                continue  # tolerate blank lines before the question

            if self._awaiting_question_text:
                self._awaiting_question_text = False
                return events + self._finish_question(clean_fragment(line))

            # The first real line carries no marker -> the model ignored the format.
            events.extend(self._fallback_to_answer(line + "\n"))
            return events
        return events

    def _finish_question(self, question: str) -> list[tuple[str, str, dict]]:
        # Occasionally the model puts both markers on a single line.
        inline = _INLINE_ANSWER.search(question)
        if inline:
            self._buf = question[inline.start():] + self._buf
            question = question[:inline.start()]

        question = clean_fragment(question)
        self._question = question
        self._stage = "answer"
        self._awaiting_question_text = False
        self._skipped = is_no_question(question)
        if not question:
            self._question = self.fallback_question
        return [("question", self._question, {"skipped": self._skipped, "fallback": False})]

    def _fallback_to_answer(self, leaked: str) -> list[tuple[str, str, dict]]:
        self._stage = "answer"
        self._awaiting_question_text = False
        self._buf = leaked + self._buf
        self._question = self.fallback_question or clean_fragment(leaked.split("\n", 1)[0])
        self._skipped = not self._question
        return [("question", self._question, {"skipped": self._skipped, "fallback": True})]

    def _drain_answer(self, force: bool = False) -> list[tuple[str, str, dict]]:
        if not self._buf:
            return []
        text = self._buf

        if not self._answer_started:
            text = self._pending_prefix + text
            self._pending_prefix = ""
            match = _ANSWER_LINE.match(text)
            if match:
                text = text[match.end():]
                self._answer_started = True
            elif not force and len(text) <= 16 and _PARTIAL_ANSWER.match(text):
                # Might be a half-arrived answer marker -> wait for the rest.
                self._pending_prefix = text
                self._buf = ""
                return []
            else:
                self._answer_started = True

        self._buf = ""
        return [("answer", text, {})] if text else []


# --------------------------------------------------------------------------
# Prompt + orchestrator
# --------------------------------------------------------------------------

_QUESTION_LABEL = "问题"
_ANSWER_LABEL = "回答"

_FORMAT_INSTRUCTION = """

## 本次输出的特殊要求（最高优先级）
你正在实时辅助一场面试，屏幕上会逐字显示你的输出，所以顺序至关重要：
必须先输出面试官的问题，再输出回答，并且严格使用下面两行开头的格式，不要输出任何其它文字：

问题：<把面试官刚才问的内容复述成一句规范、完整、口语化的中文问题>
回答：<你的回答>

硬性规则：
- 第一行必须以"问题："开头，问题本身只占一行，不要换行、不要用 Markdown 标题或编号。
- 第二行必须以"回答："开头，后面直接跟回答内容。
- 转录文本来自语音识别，可能有个别错别字或用词偏差，请结合语境自动纠正后再复述问题。
- 如果转录内容只是寒暄、确认、"嗯""好的"之类的无意义内容，或根本没有需要回答的问题，那么只输出一行"问题：无"，不要输出"回答："。
- 回答部分控制在 {max_answer_chars} 字以内，用面试口述的口气，不要 Markdown 标题、不要编号列表。
"""

_USER_TEMPLATE = """面试官刚才说的话（语音实时转录，可能有识别错误）：

{transcript}

请按照要求的格式，先输出"问题：..."，再输出"回答：..."。"""


class InterviewResponder:
    """Turns a speech transcript into (question, streamed answer) events."""

    def __init__(self, engine: ChatEngine, config: AppConfig | None = None):
        self._engine = engine
        self._config = config or get_config()
        self._interview_cfg = self._config.audio.interview

    def _build_system_prompt(self, context_results: Iterable[dict]) -> str:
        system = self._engine.build_system_prompt(list(context_results))
        if self._interview_cfg.question_first:
            system += _FORMAT_INSTRUCTION.format(
                max_answer_chars=self._interview_cfg.max_answer_chars
            )
        return system

    def _build_messages(
        self,
        transcript: str,
        context_results: list[dict],
        session: Session,
    ) -> list[dict]:
        messages = [{"role": "system", "content": self._build_system_prompt(context_results)}]
        for turn in session.turns[-6:]:
            messages.append({"role": "user", "content": turn.question})
            messages.append({"role": "assistant", "content": turn.answer})
        messages.append({"role": "user", "content": _USER_TEMPLATE.format(transcript=transcript)})
        return messages

    async def stream(
        self,
        transcript: str,
        session: Session,
        provider: Optional[str] = None,
    ) -> AsyncGenerator[dict, None]:
        """Yield question_detected (fast) then answer_chunk events."""
        transcript = (transcript or "").strip()
        if not transcript:
            return

        started = time.perf_counter()

        # RAG context is best-effort: a slow or broken retriever must never
        # delay the interviewer's question.
        context_results: list[dict] = []
        try:
            context_results = await asyncio.wait_for(
                self._engine.retrieve_context(transcript),
                timeout=self._interview_cfg.retrieval_timeout_s,
            )
            if context_results:
                logger.info(f"Interview RAG context: {len(context_results)} chunks")
        except asyncio.TimeoutError:
            logger.warning(
                f"RAG retrieval exceeded {self._interview_cfg.retrieval_timeout_s}s, "
                f"answering without context"
            )
        except Exception as exc:
            logger.warning(f"RAG retrieval failed, answering without context: {exc}")

        try:
            messages = self._build_messages(transcript, context_results, session)
            stream = await self._engine.llm.chat(
                messages=messages,
                provider=provider or session.provider,
                stream=True,
                temperature=0.4,
            )
        except Exception as exc:  # network dependent
            logger.error(f"Interview LLM setup failed: {exc}")
            yield {"type": "error", "data": f"LLM 调用失败: {exc}"}
            return

        parser = QuestionFirstParser(fallback_question=transcript)
        answer_parts: list[str] = []
        state = {"question": "", "skipped": False}

        def handle(events: list[tuple[str, str, dict]]) -> list[dict]:
            out: list[dict] = []
            for kind, text, meta in events:
                if kind == "question":
                    state["question"] = text
                    state["skipped"] = bool(meta.get("skipped"))
                    out.append(
                        {
                            "type": "question_detected",
                            "data": {
                                "question": text,
                                "skipped": state["skipped"],
                                "fallback": bool(meta.get("fallback")),
                                "latency_ms": int((time.perf_counter() - started) * 1000),
                            },
                        }
                    )
                elif text:
                    answer_parts.append(text)
                    out.append({"type": "answer_chunk", "data": text})
            return out

        try:
            async for chunk in stream:
                for event in handle(parser.feed(chunk)):
                    yield event
        except Exception as exc:  # network dependent
            logger.error(f"Interview LLM stream failed: {exc}")
            yield {"type": "error", "data": f"LLM 流式输出中断: {exc}"}

        for event in handle(parser.finish()):
            yield event

        answer = "".join(answer_parts).strip()
        question = state["question"] or transcript

        yield {
            "type": "answer_done",
            "data": {
                "question": question,
                "answer": "" if state["skipped"] else answer,
                "skipped": state["skipped"],
                "total_ms": int((time.perf_counter() - started) * 1000),
            },
        }

        if not state["skipped"] and question and answer:
            try:
                await self._engine.record_interview_turn(session, question, answer)
            except Exception as exc:  # pragma: no cover
                logger.error(f"Failed to record interview turn: {exc}")
