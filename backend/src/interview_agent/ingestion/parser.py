import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
from pathlib import Path
from interview_agent.utils.logger import logger


class DocType(Enum):
    """Auto-detected document type."""
    CURSOR_CHAT = "cursor_chat"       # Cursor exported chat (**User** / **Cursor** markers)
    QA_CONVERSATION = "qa_conversation"  # Standard QA format (用户: / AI: / Human: / Assistant:)
    KNOWLEDGE_DOC = "knowledge_doc"    # Plain knowledge document (article, notes, code analysis)
    CODE_DOC = "code_doc"             # Code-heavy document


@dataclass
class Message:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class Conversation:
    messages: List[Message] = field(default_factory=list)

    def to_text(self) -> str:
        lines = []
        for msg in self.messages:
            lines.append(f"{msg.role}: {msg.content}")
        return "\n".join(lines)

    def is_empty(self) -> bool:
        return len(self.messages) == 0


@dataclass
class ParsedDocument:
    """Result of parsing a document."""
    doc_type: DocType
    conversations: List[Conversation] = field(default_factory=list)
    knowledge_sections: List[str] = field(default_factory=list)  # For knowledge docs
    raw_text: str = ""
    file_name: str = ""

    @property
    def is_conversation(self) -> bool:
        return self.doc_type in (DocType.CURSOR_CHAT, DocType.QA_CONVERSATION)

    @property
    def is_knowledge(self) -> bool:
        return self.doc_type in (DocType.KNOWLEDGE_DOC, DocType.CODE_DOC)


class DocumentParser:
    """Parse various document formats into structured content."""

    # Standard QA role markers
    USER_PATTERNS = [
        r"^(?:用户|我|User|Human|You|用户)\s*[:：]\s*(.*)",
        r"^#{1,3}\s*(?:用户|我|User|Human|You)\s*$",
    ]
    ASSISTANT_PATTERNS = [
        r"^(?:AI|助手|Assistant|GPT|ChatGPT|Claude|Bot|AI助手)\s*[:：]\s*(.*)",
        r"^#{1,3}\s*(?:AI|助手|Assistant|GPT|ChatGPT|Claude|Bot)\s*$",
    ]

    # Cursor-style markers: **User** / **Cursor** / **Assistant**
    CURSOR_USER_PATTERN = r"^\*\*\s*(?:User|用户|Human|You)\s*\*\*\s*$"
    CURSOR_ASSISTANT_PATTERN = r"^\*\*\s*(?:Cursor|Assistant|AI|ChatGPT|Claude|Bot|AI助手)\s*\*\*\s*$"

    def parse_file(self, file_path: str) -> ParsedDocument:
        """Parse a file, auto-detecting format and type."""
        path = Path(file_path)
        content = self._read_file(path)
        return self.parse(content, file_name=path.name)

    def parse(self, content: str, file_name: str = "") -> ParsedDocument:
        """Parse content, auto-detecting document type."""
        content = content.strip()
        doc_type = self._detect_type(content)

        logger.info(f"Parsing '{file_name}': detected type={doc_type.value}, length={len(content)}")

        result = ParsedDocument(
            doc_type=doc_type,
            raw_text=content,
            file_name=file_name,
        )

        if doc_type == DocType.CURSOR_CHAT:
            result.conversations = self._parse_cursor_chat(content)
        elif doc_type == DocType.QA_CONVERSATION:
            result.conversations = self._parse_qa_sections(content)
        else:
            # Knowledge document: split into semantic sections
            result.knowledge_sections = self._split_knowledge_sections(content)

        return result

    def _read_file(self, path: Path) -> str:
        """Read file content, supporting .md, .txt, .docx."""
        suffix = path.suffix.lower()
        if suffix in ('.md', '.txt', '.markdown'):
            return path.read_text(encoding='utf-8')
        elif suffix == '.docx':
            return self._read_docx(path)
        else:
            # Try as text
            return path.read_text(encoding='utf-8')

    def _read_docx(self, path: Path) -> str:
        """Extract text from a .docx file."""
        try:
            from docx import Document
            doc = Document(str(path))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]

            # Also extract table content
            for table in doc.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    if any(cells):
                        paragraphs.append(" | ".join(cells))

            return "\n\n".join(paragraphs)
        except ImportError:
            logger.warning("python-docx not installed, reading as text")
            return path.read_text(encoding='utf-8')
        except Exception as e:
            logger.error(f"Error reading docx: {e}")
            return path.read_text(encoding='utf-8')

    def _detect_type(self, content: str) -> DocType:
        """Auto-detect document type based on content patterns."""
        lines = content.split('\n')
        non_empty_lines = [l for l in lines if l.strip()]

        if not non_empty_lines:
            return DocType.KNOWLEDGE_DOC

        # Check for Cursor-style markers (**User** / **Cursor**)
        cursor_markers = sum(
            1 for l in non_empty_lines
            if re.match(self.CURSOR_USER_PATTERN, l.strip())
            or re.match(self.CURSOR_ASSISTANT_PATTERN, l.strip())
        )
        if cursor_markers >= 2:
            return DocType.CURSOR_CHAT

        # Check for standard QA markers
        qa_markers = sum(
            1 for l in non_empty_lines[:50]
            if self._match_pattern(l, self.USER_PATTERNS) is not None
            or self._match_pattern(l, self.ASSISTANT_PATTERNS) is not None
        )
        if qa_markers >= 2:
            return DocType.QA_CONVERSATION

        # Check if code-heavy (lots of code blocks)
        code_blocks = len(re.findall(r'```', content))
        if code_blocks >= 4:
            return DocType.CODE_DOC

        return DocType.KNOWLEDGE_DOC

    def _parse_cursor_chat(self, content: str) -> List[Conversation]:
        """Parse Cursor-exported chat format.

        Format pattern:
        ---
        **User**
        <content>
        ---
        **Cursor**
        <content>
        ---
        """
        conversations = []
        # Split by --- separators that precede **User** or **Cursor**
        sections = re.split(r'\n---\s*\n', content)

        current_conv = Conversation()
        current_role = None
        current_content: list[str] = []

        for section in sections:
            section = section.strip()
            if not section:
                continue

            lines = section.split('\n')
            first_line = lines[0].strip()

            if re.match(self.CURSOR_USER_PATTERN, first_line):
                if current_role:
                    current_conv.messages.append(
                        Message(role=current_role, content="\n".join(current_content).strip())
                    )
                current_role = "user"
                current_content = lines[1:]
            elif re.match(self.CURSOR_ASSISTANT_PATTERN, first_line):
                if current_role:
                    current_conv.messages.append(
                        Message(role=current_role, content="\n".join(current_content).strip())
                    )
                current_role = "assistant"
                current_content = lines[1:]
            else:
                if current_role:
                    current_content.extend(lines)
                else:
                    # Preamble before any marker (e.g. title)
                    pass

        if current_role:
            current_conv.messages.append(
                Message(role=current_role, content="\n".join(current_content).strip())
            )

        if current_conv.messages:
            conversations.append(current_conv)

        # If the whole thing is one big conversation, that's fine
        logger.info(f"Parsed Cursor chat: {len(conversations)} conversation(s), "
                    f"{sum(len(c.messages) for c in conversations)} messages")
        return conversations

    def _parse_qa_sections(self, content: str) -> List[Conversation]:
        """Parse standard QA format (用户: / AI: style)."""
        conversations: List[Conversation] = []
        sections = self._split_sections(content)

        for section in sections:
            conv = self._parse_qa_section(section)
            if conv and not conv.is_empty():
                conversations.append(conv)

        if not conversations:
            conv = Conversation(messages=[Message(role="user", content=content.strip())])
            conversations.append(conv)

        logger.info(f"Parsed QA: {len(conversations)} conversation(s)")
        return conversations

    def _parse_qa_section(self, section: str) -> Optional[Conversation]:
        """Parse a single QA section."""
        conv = Conversation()
        lines = section.split("\n")
        current_role = None
        current_content: list[str] = []

        for line in lines:
            user_match = self._match_pattern(line, self.USER_PATTERNS)
            assistant_match = self._match_pattern(line, self.ASSISTANT_PATTERNS)

            if user_match is not None:
                if current_role:
                    conv.messages.append(
                        Message(role=current_role, content="\n".join(current_content).strip())
                    )
                current_role = "user"
                current_content = [user_match] if user_match else []
            elif assistant_match is not None:
                if current_role:
                    conv.messages.append(
                        Message(role=current_role, content="\n".join(current_content).strip())
                    )
                current_role = "assistant"
                current_content = [assistant_match] if assistant_match else []
            else:
                if current_role:
                    current_content.append(line)

        if current_role:
            conv.messages.append(
                Message(role=current_role, content="\n".join(current_content).strip())
            )

        return conv if conv.messages else None

    def _split_sections(self, content: str) -> List[str]:
        """Split content by horizontal rules or multiple consecutive newlines."""
        parts = re.split(r"\n[-*_]{3,}\s*\n", content)
        sections = []
        for part in parts:
            part = part.strip()
            if part:
                subsections = re.split(r"\n{3,}", part)
                sections.extend(s.strip() for s in subsections if s.strip())
        return sections

    def _split_knowledge_sections(self, content: str) -> List[str]:
        """Split a knowledge document into semantic sections.

        Strategy:
        1. Split by markdown headers (##, ###)
        2. If no headers, split by double newlines (paragraphs)
        3. Merge very short sections with the previous one
        """
        lines = content.split('\n')
        sections: list[str] = []
        current: list[str] = []

        for line in lines:
            # Detect markdown headers
            if re.match(r'^#{1,4}\s+', line.strip()) and current:
                sections.append('\n'.join(current).strip())
                current = [line]
            else:
                current.append(line)

        if current:
            sections.append('\n'.join(current).strip())

        # If sections are too few, try paragraph-based splitting
        if len(sections) <= 2:
            paragraphs = re.split(r'\n{2,}', content)
            sections = [p.strip() for p in paragraphs if p.strip() and len(p.strip()) > 20]

        # Merge very short sections (< 50 chars) into previous
        merged: list[str] = []
        for section in sections:
            if merged and len(section) < 50:
                merged[-1] += '\n' + section
            else:
                merged.append(section)

        logger.info(f"Split knowledge doc into {len(merged)} sections")
        return merged

    def _match_pattern(self, line: str, patterns: list[str]) -> Optional[str]:
        """Try to match a line against patterns, return captured group or empty string."""
        for pattern in patterns:
            m = re.match(pattern, line.strip(), re.IGNORECASE)
            if m:
                return m.group(1) if m.groups() else ""
        return None
