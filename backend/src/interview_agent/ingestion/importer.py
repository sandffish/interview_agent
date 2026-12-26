import asyncio
from pathlib import Path
from typing import Callable, Optional
from interview_agent.core.llm_client import LLMClient
from interview_agent.core.rag_store import RagStore
from interview_agent.ingestion.parser import DocumentParser, ParsedDocument, DocType
from interview_agent.ingestion.summarizer import ConversationSummarizer
from interview_agent.utils.logger import logger


class ImportResult:
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.doc_type: str = ""
        self.conversations_found: int = 0
        self.sections_found: int = 0
        self.summaries_stored: int = 0
        self.errors: list[str] = []

    @property
    def success(self) -> bool:
        return self.summaries_stored > 0 and not self.errors

    def to_dict(self) -> dict:
        return {
            "file_path": self.file_path,
            "doc_type": self.doc_type,
            "conversations_found": self.conversations_found,
            "sections_found": self.sections_found,
            "summaries_stored": self.summaries_stored,
            "errors": self.errors,
            "success": self.success,
        }


class Importer:
    """Orchestrates: parse -> LLM process -> embed -> store."""

    def __init__(
        self,
        llm: LLMClient,
        rag: RagStore,
        parser: DocumentParser | None = None,
        summarizer: ConversationSummarizer | None = None,
    ):
        self._llm = llm
        self._rag = rag
        self._parser = parser or DocumentParser()
        self._summarizer = summarizer or ConversationSummarizer(llm)

    async def import_file(
        self,
        file_path: str,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
    ) -> ImportResult:
        """Import a single file: parse -> process -> store."""
        result = ImportResult(file_path)
        path = Path(file_path)

        if not path.exists():
            result.errors.append(f"File not found: {file_path}")
            return result

        try:
            doc = self._parser.parse_file(str(path))
        except Exception as e:
            result.errors.append(f"Parse error: {e}")
            return result

        result.doc_type = doc.doc_type.value
        result.conversations_found = len(doc.conversations)
        result.sections_found = len(doc.knowledge_sections)

        if doc.is_conversation and not doc.conversations:
            result.errors.append("No conversations found")
            return result
        elif doc.is_knowledge and not doc.knowledge_sections:
            result.errors.append("No content sections found")
            return result

        # Process document through LLM
        total = len(doc.conversations) + len(doc.knowledge_sections)
        processed = 0

        try:
            contents = await self._summarizer.process_document(doc)
        except Exception as e:
            logger.error(f"Document processing failed: {e}")
            result.errors.append(f"LLM processing error: {e}")
            return result

        # Store each processed content chunk
        for content in contents:
            processed += 1
            if on_progress:
                on_progress(processed, len(contents), f"Storing {processed}/{len(contents)}")

            if not content.strip():
                continue

            try:
                await self._rag.add(
                    content=content,
                    source=path.name,
                    metadata={
                        "type": "import",
                        "file_name": path.name,
                        "doc_type": doc.doc_type.value,
                    },
                )
                result.summaries_stored += 1
            except Exception as e:
                logger.error(f"Storage error: {e}")
                result.errors.append(f"Storage error: {e}")

        if on_progress:
            on_progress(total, total, "Import complete")

        logger.info(
            f"Import complete: {result.summaries_stored} chunks stored "
            f"from {file_path} (type={doc.doc_type.value})"
        )
        return result

    async def import_text(
        self,
        content: str,
        source_name: str = "direct_input",
    ) -> ImportResult:
        """Import directly from text content."""
        result = ImportResult(source_name)

        try:
            doc = self._parser.parse(content, file_name=source_name)
        except Exception as e:
            result.errors.append(f"Parse error: {e}")
            return result

        result.doc_type = doc.doc_type.value
        result.conversations_found = len(doc.conversations)
        result.sections_found = len(doc.knowledge_sections)

        try:
            contents = await self._summarizer.process_document(doc)
        except Exception as e:
            logger.error(f"Document processing failed: {e}")
            result.errors.append(f"LLM processing error: {e}")
            return result

        for content_chunk in contents:
            if not content_chunk.strip():
                continue
            try:
                await self._rag.add(
                    content=content_chunk,
                    source=source_name,
                    metadata={
                        "type": "import",
                        "file_name": source_name,
                        "doc_type": doc.doc_type.value,
                    },
                )
                result.summaries_stored += 1
            except Exception as e:
                logger.error(f"Storage error: {e}")
                result.errors.append(str(e))

        return result

    async def preview_document(self, file_path: str) -> dict:
        """Parse a file and return a preview without importing.

        Allows the user to see what was detected before committing to import.
        """
        path = Path(file_path)
        if not path.exists():
            return {"error": f"File not found: {file_path}"}

        try:
            doc = self._parser.parse_file(str(path))
        except Exception as e:
            return {"error": str(e)}

        preview = {
            "file_name": doc.file_name,
            "doc_type": doc.doc_type.value,
            "is_conversation": doc.is_conversation,
            "conversations": [],
            "sections": [],
            "raw_preview": doc.raw_text[:2000] + "..." if len(doc.raw_text) > 2000 else doc.raw_text,
        }

        if doc.is_conversation:
            for i, conv in enumerate(doc.conversations):
                conv_preview = {
                    "index": i,
                    "message_count": len(conv.messages),
                    "preview": conv.to_text()[:500] + "..." if len(conv.to_text()) > 500 else conv.to_text(),
                }
                preview["conversations"].append(conv_preview)
        else:
            for i, section in enumerate(doc.knowledge_sections):
                preview["sections"].append({
                    "index": i,
                    "length": len(section),
                    "preview": section[:500] + "..." if len(section) > 500 else section,
                })

        return preview
