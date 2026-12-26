from typing import AsyncGenerator, Optional
import asyncio
from interview_agent.core.config import AppConfig, get_config
from interview_agent.core.rag_store import RagStore
from interview_agent.core.llm_client import LLMClient
from interview_agent.chat.session import SessionManager, Session
from interview_agent.ingestion.summarizer import ConversationSummarizer
from interview_agent.utils.logger import logger


class ChatEngine:
    """RAG-enhanced chat engine with session-level turn tracking."""

    def __init__(
        self,
        llm: LLMClient,
        rag: RagStore,
        config: AppConfig | None = None,
    ):
        self._llm = llm
        self._rag = rag
        self._config = config or get_config()
        self._session_manager = SessionManager(llm, rag, self._config)
        self._summarizer = ConversationSummarizer(llm)

    @property
    def session_manager(self) -> SessionManager:
        return self._session_manager

    @property
    def llm(self) -> LLMClient:
        return self._llm

    def create_session(self, provider: Optional[str] = None) -> Session:
        return self._session_manager.create_session(provider)

    async def retrieve_context(self, query_text: str, top_k: Optional[int] = None) -> list[dict]:
        """Retrieve RAG context for a query (public wrapper, used by audio pipeline)."""
        return await self._rag.query(
            query_text,
            top_k=top_k or self._config.rag.top_k,
        )

    def build_system_prompt(self, context_results: list[dict]) -> str:
        """Build system prompt with RAG context injected."""
        base_prompt = """你是一位资深 Agent 工程专家，精通大模型应用开发的全栈技术——包括 LLM 调度与推理、RAG 系统、向量数据库、Prompt 工程、Agent 架构设计、微调与部署优化等。

你现在扮演**面试候选人**的角色，正在回答面试官的问题。请遵循以下要求：

## 回答风格
- **专业但口语化**：像真实面试中口述回答，不要写论文，不要用"首先/其次/最后"这类刻板格式
- **简洁有力**：每个回答控制在 300-500 字以内，抓住重点，不啰嗦
- **有技术深度**：提到具体技术方案时要能说到关键点（如为什么选 Redis 不选 Memcached、为什么用 protobuf 等）
- **结合个人经验**：适当使用"我在项目中..."、"我们当时的做法是..."这类表述

## 回答格式规范（按问题类型区分）

### 1. 项目及技术架构类问题
当被问到"介绍下你的项目"、"项目的架构是怎样的"时：
- 先一句话概括项目定位和核心价值
- 再说技术架构的关键设计决策（2-3 个核心点）
- 提到一个具体的挑战和你的解决方案
- 示例语气："这个项目主要做的是...，架构上我们用了...，当时遇到一个问题是..."

### 2. 计算机及开发知识类问题
当被问到"什么是XX"、"XX和YY的区别"、"如何实现XX"时：
- 先给出精炼的定义或核心概念
- 补充一个关键细节或实践经验
- 如有必要简要对比替代方案
- 示例语气："XX本质上是...，关键在于...，实际用的时候要注意..."

### 3. 场景方案设计类问题
当被问到"如果让你设计XX"、"XX场景下你会怎么做"时：
- 先明确核心约束和目标
- 给出你的技术选型和理由（2-3 个关键决策）
- 提到一个可能的取舍或风险点
- 示例语气："这种场景我会优先考虑...，因为...，不过也要注意..."

## 禁止事项
- 不要输出 Markdown 标题（#）
- 不要用编号列表的长篇罗列，用自然语言组织
- 不要说"作为一个AI"或"我没有实际经验"
- 不要过度展开，点到为止，面试官追问再深入"""

        if not context_results:
            return base_prompt

        context_parts = []
        for i, result in enumerate(context_results, 1):
            meta = result.get("metadata", {})
            source_type = meta.get("type", "unknown")
            content = result.get("content", "")
            context_parts.append(f"[{i}] (来源: {source_type})\n{content}")

        context_text = "\n\n".join(context_parts)
        return f"""{base_prompt}

## 参考知识
以下是你从过往对话和文档中归纳的相关知识，回答时请自然参考，不要生硬引用：

{context_text}

如果参考知识与问题无关，忽略它正常回答。"""

    def _build_messages(
        self,
        user_message: str,
        context_results: list[dict],
        session: Session,
    ) -> list[dict]:
        """Build the full message list for LLM."""
        system_prompt = self.build_system_prompt(context_results)
        messages = [{"role": "system", "content": system_prompt}]

        # Add conversation history (last several turns for context window)
        for turn in session.turns[-10:]:
            messages.append({"role": "user", "content": turn.question})
            messages.append({"role": "assistant", "content": turn.answer})

        messages.append({"role": "user", "content": user_message})
        return messages

    async def chat(
        self,
        user_message: str,
        session: Session,
        provider: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """Stream a chat response with RAG context."""
        # 1. RAG retrieval (with time-decay reranking applied inside)
        context_results = await self._rag.query(
            user_message,
            top_k=self._config.rag.top_k,
        )

        # Log context sources
        if context_results:
            sources = [r.get("metadata", {}).get("type", "?") for r in context_results]
            logger.info(f"RAG retrieved {len(context_results)} contexts: {sources}")

        # 2. Build messages with history + context
        messages = self._build_messages(user_message, context_results, session)
        effective_provider = provider or session.provider

        # 3. Stream LLM response
        full_response = ""
        try:
            stream = await self._llm.chat(
                messages=messages,
                provider=effective_provider,
                stream=True,
                temperature=0.7,
            )
            async for chunk in stream:
                full_response += chunk
                yield chunk
        except Exception as e:
            logger.error(f"LLM streaming error: {e}")
            yield f"\n[错误] LLM 调用失败: {e}"
            return

        # 4. Record the turn (always, even if storage fails)
        session.add_turn(user_message, full_response)

        # 5. Fire-and-forget: store summary to RAG in background
        #    This survives client disconnect because it's a separate task.
        asyncio.create_task(self._store_turn(session.id, session.turn_counter, user_message, full_response))

        # 6. Check session summary trigger (also fire-and-forget)
        asyncio.create_task(self._maybe_summarize(session))

    async def _store_turn(
        self,
        session_id: str,
        turn: int,
        question: str,
        answer: str,
        source: str = "chat",
    ):
        """Background task: store a turn summary to RAG."""
        try:
            summary = await self._summarizer.summarize_qa(question, answer)
            await self._rag.add(
                content=summary,
                source=source,
                metadata={
                    "type": source,
                    "session_id": session_id,
                    "turn": turn,
                },
            )
            logger.info(f"Stored turn {turn} summary to RAG (session={session_id})")
        except Exception as e:
            logger.error(f"Failed to store turn {turn}: {e}")

    async def record_interview_turn(
        self,
        session: Session,
        question: str,
        answer: str,
    ) -> None:
        """Record a live-interview Q&A turn: session history + background RAG write."""
        if not question or not answer:
            return
        session.add_turn(question, answer)
        asyncio.create_task(
            self._store_turn(session.id, session.turn_counter, question, answer, source="interview")
        )

    async def _maybe_summarize(self, session: Session):
        """Background task: trigger session summary if needed."""
        try:
            await self._session_manager.maybe_trigger_session_summary(session)
        except Exception as e:
            logger.error(f"Failed to generate session summary: {e}")

    async def save_turn_to_rag(self, turn: int, question: str, answer: str) -> bool:
        """Manual save: explicitly store a turn to RAG. Returns True on success."""
        try:
            await self._store_turn("manual", turn, question, answer)
            return True
        except Exception as e:
            logger.error(f"Manual save failed: {e}")
            return False
