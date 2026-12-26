"""Test new parser and importer with the user's actual files."""
import asyncio
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
os.environ.setdefault("PYTHONUTF8", "1")


async def test_parser_cursor_md():
    """Test 1: Parse Cursor-exported markdown."""
    print("\n=== Test 1: Parse Cursor MD ===")
    from interview_agent.ingestion.parser import DocumentParser, DocType

    parser = DocumentParser()
    file_path = r"C:\Users\29068\Desktop\准备\ai数据分析报告nl2sql\cursor_project_architecture_analysis_an.md"
    doc = parser.parse_file(file_path)

    print(f"  Type: {doc.doc_type.value}")
    print(f"  Is conversation: {doc.is_conversation}")
    print(f"  Conversations: {len(doc.conversations)}")
    print(f"  Sections: {len(doc.knowledge_sections)}")

    assert doc.doc_type == DocType.CURSOR_CHAT, f"Expected CURSOR_CHAT, got {doc.doc_type}"
    assert len(doc.conversations) >= 1
    for i, conv in enumerate(doc.conversations):
        print(f"  Conv {i+1}: {len(conv.messages)} messages")
        if conv.messages:
            first = conv.messages[0]
            print(f"    First msg: role={first.role}, content={first.content[:80]}...")

    print("  PASS")
    return doc


async def test_parser_docx():
    """Test 2: Parse .docx knowledge document."""
    print("\n=== Test 2: Parse DOCX ===")
    from interview_agent.ingestion.parser import DocumentParser, DocType

    parser = DocumentParser()
    file_path = r"C:\Users\29068\Desktop\Work&学校资料\简历投递及项目材料\knowledge.docx"
    doc = parser.parse_file(file_path)

    print(f"  Type: {doc.doc_type.value}")
    print(f"  Is knowledge: {doc.is_knowledge}")
    print(f"  Sections: {len(doc.knowledge_sections)}")
    for i, section in enumerate(doc.knowledge_sections[:3]):
        print(f"  Section {i+1}: {len(section)} chars - {section[:60]}...")

    assert doc.doc_type in (DocType.KNOWLEDGE_DOC, DocType.CODE_DOC)
    assert len(doc.knowledge_sections) > 0
    print("  PASS")
    return doc


async def test_importer_cursor(llm, rag):
    """Test 3: Import Cursor MD through full pipeline."""
    print("\n=== Test 3: Import Cursor MD ===")
    from interview_agent.ingestion.importer import Importer

    importer = Importer(llm, rag)
    file_path = r"C:\Users\29068\Desktop\准备\ai数据分析报告nl2sql\cursor_project_architecture_analysis_an.md"
    result = await importer.import_file(file_path)

    print(f"  Doc type: {result.doc_type}")
    print(f"  Conversations: {result.conversations_found}")
    print(f"  Stored: {result.summaries_stored}")
    print(f"  Errors: {result.errors}")

    assert result.summaries_stored > 0
    print("  PASS")


async def test_importer_docx(llm, rag):
    """Test 4: Import DOCX through full pipeline."""
    print("\n=== Test 4: Import DOCX ===")
    from interview_agent.ingestion.importer import Importer

    importer = Importer(llm, rag)
    file_path = r"C:\Users\29068\Desktop\Work&学校资料\简历投递及项目材料\knowledge.docx"
    result = await importer.import_file(file_path)

    print(f"  Doc type: {result.doc_type}")
    print(f"  Sections: {result.sections_found}")
    print(f"  Stored: {result.summaries_stored}")
    print(f"  Errors: {result.errors}")

    assert result.summaries_stored > 0
    print("  PASS")


async def test_preview(llm, rag):
    """Test 5: Preview endpoint."""
    print("\n=== Test 5: Preview ===")
    from interview_agent.ingestion.importer import Importer

    importer = Importer(llm, rag)

    # Preview Cursor MD
    file_path = r"C:\Users\29068\Desktop\准备\ai数据分析报告nl2sql\cursor_project_architecture_analysis_an.md"
    preview = await importer.preview_document(file_path)
    print(f"  Cursor MD preview: type={preview['doc_type']}, convs={len(preview['conversations'])}")

    # Preview DOCX
    file_path = r"C:\Users\29068\Desktop\Work&学校资料\简历投递及项目材料\knowledge.docx"
    preview = await importer.preview_document(file_path)
    print(f"  DOCX preview: type={preview['doc_type']}, sections={len(preview['sections'])}")

    print("  PASS")


async def test_rag_query(llm, rag):
    """Test 6: Verify imported content is searchable."""
    print("\n=== Test 6: RAG Query ===")
    results = await rag.query("NL2SQL Skill Planner 架构", top_k=5)
    print(f"  Query results: {len(results)}")
    for r in results:
        content_preview = r.get("content", "")[:80]
        score = r.get("final_score", 0)
        print(f"    score={score:.4f}: {content_preview}...")

    assert len(results) > 0
    print("  PASS")


async def main():
    print("=" * 60)
    print("Parser & Importer - Real File Tests")
    print("=" * 60)

    await test_parser_cursor_md()
    await test_parser_docx()

    # Full pipeline tests (require LLM + RAG)
    from interview_agent.core.llm_client import LLMClient
    from interview_agent.core.rag_store import RagStore

    llm = LLMClient()
    rag = RagStore()

    await test_preview(llm, rag)
    await test_importer_cursor(llm, rag)
    await test_importer_docx(llm, rag)
    await test_rag_query(llm, rag)

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
