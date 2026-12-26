from typing import List
from interview_agent.core.llm_client import LLMClient
from interview_agent.ingestion.parser import Conversation, ParsedDocument, DocType
from interview_agent.utils.logger import logger
from interview_agent.utils.text import truncate


class ConversationSummarizer:
    """LLM-powered conversation & document summarizer."""

    def __init__(self, llm: LLMClient):
        self._llm = llm

    async def summarize_conversation(self, conversation: Conversation) -> str:
        """Summarize an imported conversation into structured knowledge."""
        text = conversation.to_text()
        if len(text) > 12000:
            text = truncate(text, 12000)

        prompt = f"""你是一个面试对话分析助手。请分析以下对话记录，提取结构化信息：

1. 【话题标签】2-5个关键词标签
2. 【核心摘要】100-200字概述对话主要内容
3. 【关键技术点】列出讨论的技术要点
4. 【重要问答】提取有价值的问答对（如有）
5. 【可复用知识】哪些内容在未来面试/对话中值得引用

对话内容：
{text}"""

        response = await self._llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        logger.debug(f"Conversation summary generated: {len(response)} chars")
        return response

    async def summarize_qa(self, question: str, answer: str) -> str:
        """Summarize a single Q&A exchange for RAG storage."""
        prompt = f"""请用简洁的语言概括以下问答对的核心知识点（50-100字），确保包含关键技术术语，便于未来检索：

问题：{question}
回答：{answer}"""

        response = await self._llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        return response

    async def summarize_session(
        self,
        transcript: str,
        turn_range: str,
        session_id: str,
    ) -> str:
        """Generate a full session summary covering all turns."""
        if len(transcript) > 12000:
            transcript = truncate(transcript, 12000)

        prompt = f"""你是一个面试对话分析助手。以下是本次会话第 {turn_range} 轮的全部对话记录。
请生成一份结构化的全量会话总结：

1. 【核心主题】本次会话讨论的主要技术领域（2-3个关键词）
2. 【主题演进】按时间顺序梳理讨论话题如何展开
3. 【关键结论】对话中形成的决策、方案、结论
4. 【技术要点汇总】合并去重后列出所有技术要点
5. 【值得复用的知识】哪些内容对未来面试/对话最有价值

对话记录：
{transcript}"""

        response = await self._llm.chat(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        logger.info(f"Session summary generated for session={session_id}, turns={turn_range}")
        return response

    async def process_knowledge_section(self, section: str, file_name: str = "") -> str:
        """Process a knowledge document section through LLM.

        The LLM will:
        1. Extract key technical concepts
        2. Structure the content for better retrieval
        3. Add topic tags for metadata
        """
        if len(section) < 50:
            return section

        text = truncate(section, 8000)

        prompt = f"""你是一个知识整理助手。以下是一段技术文档内容，请整理为适合知识库检索的结构化格式：

1. 提取 2-5 个【话题标签】（关键词）
2. 生成 50-100 字的【摘要】
3. 保留原文中的核心技术要点、代码结构、架构设计等关键信息，去除冗余
4. 如果原文有代码块，保留代码的关键部分（可适当精简注释和空行）
5. 如果是面试相关内容，保留面试问答要点

请直接输出整理后的内容（包含标签、摘要和正文），不要添加额外的解释。

原文：
{text}"""

        try:
            response = await self._llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
            )
            logger.debug(f"Knowledge section processed: {len(section)} -> {len(response)} chars")
            return response
        except Exception as e:
            logger.warning(f"LLM processing failed for section, using raw: {e}")
            return section

    async def process_document(self, doc: ParsedDocument) -> List[str]:
        """Process a parsed document and return content chunks for RAG storage.

        For conversation docs: summarize each conversation.
        For knowledge docs: process each section through LLM.
        """
        contents: List[str] = []

        if doc.is_conversation:
            for i, conv in enumerate(doc.conversations):
                if conv.is_empty():
                    continue
                logger.info(f"Summarizing conversation {i+1}/{len(doc.conversations)}")
                summary = await self.summarize_conversation(conv)
                contents.append(summary)
        else:
            for i, section in enumerate(doc.knowledge_sections):
                logger.info(f"Processing knowledge section {i+1}/{len(doc.knowledge_sections)}")
                processed = await self.process_knowledge_section(section, doc.file_name)
                contents.append(processed)

        return contents
