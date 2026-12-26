"""End-to-end test: verify backend is running and all APIs work."""
import requests
import json
import time

BASE = "http://127.0.0.1:8000"

def test(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    print(f"  [{status}] {name}" + (f": {detail}" if detail else ""))
    return ok

all_pass = True

# 1. Root
r = requests.get(f"{BASE}/")
data = r.json()
all_pass &= test("Root endpoint", r.status_code == 200 and data["name"] == "Interview Agent")

# 2. RAG stats
r = requests.get(f"{BASE}/api/rag/stats")
stats = r.json()
all_pass &= test("RAG stats", r.status_code == 200, f"total={stats['total_chunks']}")

# 3. LLM providers
r = requests.get(f"{BASE}/api/rag/llm/providers")
providers = r.json()
all_pass &= test("LLM providers", r.status_code == 200, f"providers={providers['providers']}")

# 4. Import text
r = requests.post(f"{BASE}/api/ingestion/text", json={
    "content": "用户: 如何实现分布式锁？\nAI: Redis分布式锁可以用SETNX或Redisson实现，需注意锁过期和可重入问题。",
    "source_name": "e2e_test.md"
})
result = r.json()
all_pass &= test("Import text", r.status_code == 200 and result["success"], f"stored={result['summaries_stored']}")

# 5. RAG query
r = requests.get(f"{BASE}/api/rag/query?q=分布式锁&top_k=3")
q_result = r.json()
all_pass &= test("RAG query", r.status_code == 200 and len(q_result["results"]) > 0, f"results={len(q_result['results'])}")

# 6. RAG items list
r = requests.get(f"{BASE}/api/rag/items?page=1&size=5")
items = r.json()
all_pass &= test("RAG items list", r.status_code == 200, f"total={items['total']}")

# 7. RAG search
r = requests.get(f"{BASE}/api/rag/search?keyword=分布式")
search = r.json()
all_pass &= test("RAG search", r.status_code == 200)

# 8. Chat SSE
print("\n  Testing chat SSE stream...")
r = requests.post(f"{BASE}/api/chat", json={"message": "什么是分布式锁？"}, stream=True)
chunks = []
session_id = None
for line in r.iter_lines():
    if line:
        line = line.decode("utf-8")
        if line.startswith("data: "):
            data = json.loads(line[6:])
            if data["type"] == "session":
                session_id = data["session_id"]
            elif data["type"] == "chunk":
                chunks.append(data["content"])
            elif data["type"] == "done":
                break
full = "".join(chunks)
all_pass &= test("Chat SSE stream", len(full) > 0, f"response={full[:60]}...")
all_pass &= test("Session ID assigned", session_id is not None)

# 9. Sessions list
r = requests.get(f"{BASE}/api/chat/sessions")
sessions = r.json()
all_pass &= test("Sessions list", r.status_code == 200 and len(sessions) > 0, f"sessions={len(sessions)}")

# 10. Audio devices (should return even if no pyaudiowpatch)
r = requests.get(f"{BASE}/api/audio/devices")
all_pass &= test("Audio devices endpoint", r.status_code == 200)

# 11. Frontend
try:
    r = requests.get("http://localhost:5173/")
    all_pass &= test("Frontend serving", r.status_code == 200)
except:
    all_pass &= test("Frontend serving", False, "not reachable")

print()
print("=" * 50)
if all_pass:
    print("ALL E2E TESTS PASSED")
else:
    print("SOME TESTS FAILED")
print("=" * 50)
