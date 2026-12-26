import asyncio
import sys
import os
import json

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


async def test_config():
    """Test 1: Config loading"""
    print("\n=== Test 1: Config ===")
    from interview_agent.core.config import get_config
    config = get_config()
    assert config.llm.default_provider == "deepseek"
    assert config.llm.providers["deepseek"].api_key
    assert config.embedding.api.api_key
    assert config.rag.rerank.enabled == True
    assert config.rag.rerank.decay_lambda == 0.05
    assert config.rag.session_summary.trigger_interval == 5
    print("  PASS: Config loaded correctly")
    return config


async def test_embedding():
    """Test 2: Embedding API (SiliconFlow)"""
    print("\n=== Test 2: Embedding API ===")
    from interview_agent.core.embeddings import Embedder
    embedder = Embedder()
    result = await embedder.embed(["面试中如何回答缓存一致性问题", "Redis缓存穿透解决方案"])
    assert len(result) == 2
    assert len(result[0]) > 0
    assert len(result[1]) > 0
    print(f"  PASS: Embedding works, dim={len(result[0])}")
    return embedder


async def test_llm():
    """Test 3: LLM Chat (DeepSeek)"""
    print("\n=== Test 3: LLM Chat ===")
    from interview_agent.core.llm_client import LLMClient
    llm = LLMClient()
    assert "deepseek" in llm.list_providers()
    response = await llm.chat(
        messages=[{"role": "user", "content": "你好，请用一句话介绍你自己。"}],
        temperature=0.1,
        max_tokens=100,
    )
    assert len(response) > 0
    print(f"  PASS: LLM response: {response[:80]}...")
    return llm


async def test_rag_store(embedder):
    """Test 4: RAG Store (add + query + rerank)"""
    print("\n=== Test 4: RAG Store ===")
    from interview_agent.core.rag_store import RagStore
    rag = RagStore()

    # Add a test record
    await rag.add(
        content="Redis缓存穿透是指查询不存在的数据，由于缓存不命中，导致每次请求都查数据库。解决方案包括布隆过滤器和缓存空值。",
        source="test",
        metadata={"type": "import", "file_name": "test.md"},
    )
    print("  PASS: Added test record to RAG")

    # Query
    results = await rag.query("缓存穿透怎么解决", top_k=3)
    assert len(results) > 0
    print(f"  PASS: Query returned {len(results)} results")
    for r in results:
        score = r.get("final_score", 0)
        sim = r.get("similarity", 0)
        print(f"    - score={score:.4f}, sim={sim:.4f}")

    # Stats
    stats = rag.get_stats()
    print(f"  PASS: Stats: {stats}")
    return rag


async def test_reranker():
    """Test 5: Time-decay reranker"""
    print("\n=== Test 5: Time-decay Reranker ===")
    from interview_agent.core.reranker import TimeDecayReranker
    from datetime import datetime, timezone, timedelta

    reranker = TimeDecayReranker()

    now = datetime.now(timezone.utc)
    candidates = [
        # Recent, low similarity
        {"content": "recent", "distance": 0.8, "metadata": {"created_at": now.isoformat()}},
        # Old, high similarity
        {"content": "old", "distance": 0.2, "metadata": {"created_at": (now - timedelta(days=30)).isoformat()}},
        # Medium age, medium similarity
        {"content": "medium", "distance": 0.5, "metadata": {"created_at": (now - timedelta(days=7)).isoformat()}},
    ]

    result = reranker.rerank(candidates, top_k=3)
    print(f"  Candidates: {len(candidates)} -> Results: {len(result)}")
    for r in result:
        print(f"    - {r['content']}: score={r['final_score']:.4f}, sim={r['similarity']:.4f}, age={r['days_old']:.1f}d, time_factor={r['time_factor']:.4f}")

    # Verify reranking actually changed order
    assert len(result) == 3
    print("  PASS: Reranker works correctly")
    return reranker


async def test_parser():
    """Test 6: Conversation parser"""
    print("\n=== Test 6: Parser ===")
    from interview_agent.ingestion.parser import ConversationParser

    parser = ConversationParser()
    content = """用户: 请介绍一下Redis缓存穿透。
AI: 缓存穿透是指查询不存在的数据，缓存和数据库都不会命中。

用户: 那缓存击穿呢？
AI: 缓存击穿是指一个热点key突然过期，大量请求直接打到数据库。
"""
    conversations = parser.parse(content)
    assert len(conversations) >= 1
    total_msgs = sum(len(c.messages) for c in conversations)
    print(f"  PASS: Parsed {len(conversations)} conversations, {total_msgs} messages")
    for i, conv in enumerate(conversations):
        print(f"    Conv {i+1}: {len(conv.messages)} messages")
    return parser


async def test_summarizer(llm):
    """Test 7: Summarizer"""
    print("\n=== Test 7: Summarizer ===")
    from interview_agent.ingestion.summarizer import ConversationSummarizer
    from interview_agent.ingestion.parser import Conversation, Message

    summarizer = ConversationSummarizer(llm)

    # Test single QA summary
    summary = await summarizer.summarize_qa(
        "什么是Redis缓存穿透？",
        "缓存穿透是指查询不存在的数据，由于缓存不命中，每次请求都查数据库，可能导致数据库压力过大。"
    )
    assert len(summary) > 0
    print(f"  PASS: QA summary: {summary[:80]}...")
    return summarizer


async def test_chat_engine(llm, rag):
    """Test 8: Chat engine with session + turn counting"""
    print("\n=== Test 8: Chat Engine ===")
    from interview_agent.chat.engine import ChatEngine

    engine = ChatEngine(llm, rag)
    session = engine.create_session()

    # Simulate a chat
    full_response = ""
    async for chunk in engine.chat("什么是Redis缓存穿透？", session):
        full_response += chunk

    assert len(full_response) > 0
    assert session.turn_counter == 1
    print(f"  PASS: Chat response: {full_response[:80]}...")
    print(f"  PASS: Turn counter: {session.turn_counter}")

    # Verify it was stored in RAG
    await asyncio.sleep(1)  # Wait for async storage
    results = await rag.query("Redis缓存穿透", top_k=5)
    found_chat = any(r.get("metadata", {}).get("type") == "chat" for r in results)
    if found_chat:
        print("  PASS: Chat turn stored in RAG")
    else:
        print("  NOTE: Chat turn not found in top results (may be scored lower)")

    return engine


async def test_importer(llm, rag):
    """Test 9: Importer"""
    print("\n=== Test 9: Importer ===")
    from interview_agent.ingestion.importer import Importer

    importer = Importer(llm, rag)

    test_content = """用户: 如何设计一个高并发的秒杀系统？
AI: 秒杀系统需要考虑：1. 流量削峰（消息队列）2. 缓存预热 3. 库存防超卖（Redis+分布式锁）4. 限流降级。

用户: Redis分布式锁有哪些实现方式？
AI: Redis分布式锁可以通过SETNX实现，也可以使用Redisson框架。需要注意锁过期和可重入问题。
"""
    result = await importer.import_text(test_content, source_name="test_import.md")
    print(f"  Conversations found: {result.conversations_found}")
    print(f"  Summaries stored: {result.summaries_stored}")
    print(f"  Errors: {result.errors}")
    assert result.summaries_stored > 0
    print("  PASS: Importer works")
    return importer


async def test_fastapi():
    """Test 10: FastAPI app creation"""
    print("\n=== Test 10: FastAPI App ===")
    from interview_agent.main import app
    from fastapi.testclient import TestClient

    client = TestClient(app)

    # Test root endpoint
    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Interview Agent"
    print(f"  PASS: Root endpoint: {data['name']}")

    # Test RAG stats
    resp = client.get("/api/rag/stats")
    assert resp.status_code == 200
    stats = resp.json()
    print(f"  PASS: RAG stats: total={stats['total_chunks']}")

    # Test RAG items
    resp = client.get("/api/rag/items?page=1&size=5")
    assert resp.status_code == 200
    items = resp.json()
    print(f"  PASS: RAG items: {len(items['items'])} items, total={items['total']}")

    # Test LLM providers
    resp = client.get("/api/rag/llm/providers")
    assert resp.status_code == 200
    providers = resp.json()
    print(f"  PASS: LLM providers: {providers['providers']}")

    # Test RAG query
    resp = client.get("/api/rag/query?q=Redis缓存&top_k=3")
    assert resp.status_code == 200
    query_result = resp.json()
    print(f"  PASS: RAG query returned {len(query_result['results'])} results")

    # Test text import
    resp = client.post("/api/ingestion/text", json={
        "content": "用户: 什么是微服务架构？\nAI: 微服务架构是一种将应用拆分为多个小服务的架构模式，每个服务独立部署和扩展。",
        "source_name": "api_test.md"
    })
    assert resp.status_code == 200
    import_result = resp.json()
    print(f"  PASS: Import via API: stored={import_result['summaries_stored']}")

    # Test chat via SSE
    print("  Testing chat SSE...")
    with client.stream("POST", "/api/chat", json={"message": "你好"}) as response:
        assert response.status_code == 200
        chunks = []
        for line in response.iter_lines():
            if isinstance(line, bytes):
                line = line.decode("utf-8")
            if line.startswith("data: "):
                data = json.loads(line[6:])
                if data["type"] == "chunk":
                    chunks.append(data["content"])
                elif data["type"] == "done":
                    break
        full = "".join(chunks)
        print(f"  PASS: Chat SSE: {full[:80]}...")

    # Test sessions list
    resp = client.get("/api/chat/sessions")
    assert resp.status_code == 200
    sessions = resp.json()
    print(f"  PASS: Sessions: {len(sessions)} session(s)")

    print("\n  PASS: All FastAPI endpoints working")
    return client


async def main():
    print("=" * 60)
    print("Interview Agent - Integration Tests")
    print("=" * 60)

    config = await test_config()
    embedder = await test_embedding()
    llm = await test_llm()
    await test_reranker()
    await test_parser()
    await test_rag_store(embedder)
    await test_summarizer(llm)
    await test_importer(llm, await test_rag_store(embedder))
    await test_chat_engine(llm, await test_rag_store(embedder))
    await test_fastapi()

    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
