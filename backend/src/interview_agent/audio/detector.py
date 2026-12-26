from typing import Tuple
from interview_agent.core.llm_client import LLMClient
from interview_agent.utils.logger import logger


class QuestionDetector:
    """Detect if transcribed text contains a question that needs answering."""

    def __init__(self, llm: LLMClient):
        self._llm = llm

    async def is_question(self, text: str) -> Tuple[bool, str]:
        """Determine if text is a question worth answering.

        Returns: (is_question, extracted_question)
        """
        if not text or len(text.strip()) < 5:
            return False, ""

        prompt = f"""判断以下转录文本是否包含一个需要回答的问题或讨论话题。
        即使不是标准的问句（没有问号），只要说话者在寻求信息、解释或讨论某个话题，也应当视为需要回答。

        只回答 JSON 格式：{{"is_question": true/false, "question": "提取或改写的问题（如果是）"}}

        转录文本：
        {text}"""

        try:
            import json
            response = await self._llm.chat(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
            )

            # Parse JSON from response
            response = response.strip()
            # Try to find JSON in response
            if "{" in response:
                start = response.index("{")
                end = response.rindex("}") + 1
                result = json.loads(response[start:end])
                return result.get("is_question", False), result.get("question", text)

            # Fallback: if contains question mark
            if "?" in text or "？" in text or "怎么" in text or "如何" in text:
                return True, text
            return False, ""
        except Exception as e:
            logger.error(f"Question detection error: {e}")
            # Fallback: check for question marks
            if "?" in text or "？" in text or "怎么" in text or "如何" in text:
                return True, text
            return False, ""
