# Interview Agent - 架构计划

## 一、项目概述

构建一个智能面试助手 Agent，具备四大核心能力：

1. **对话导入与归纳** - 解析 Markdown/纯文本对话记录，用 LLM 归纳摘要后存入向量数据库
2. **RAG 增强对话** - 新对话发起时自动检索相关历史上下文注入 prompt，新对话结束后回写 RAG，跨会话持久化
3. **实时音频监听** - 手动开关捕获 Zoom/腾讯会议系统音频，实时转录并检测面试问题，结合 RAG 上下文回答（终端/页面文字显示）
4. **Web 前端** - 独立前端页面，提供对话界面、知识导入管理界面、音频监听可视化界面

---

## 二、技术选型

### 后端

| 模块 | 技术方案 | 理由 |
|------|---------|------|
| 语言 | Python 3.11+ | AI/音频生态最完整 |
| Web 框架 | FastAPI + Uvicorn | 原生 async、WebSocket 支持、自动 OpenAPI 文档 |
| LLM 客户端 | `openai` SDK（OpenAI 兼容协议） | DeepSeek、火山引擎、公益站均兼容此协议，一套代码切换 |
| 向量数据库 | ChromaDB（持久化模式） | 轻量、无需额外服务、支持元数据过滤 |
| Embedding | 硅基流动 API（OpenAI 兼容格式） | 配置稍后提供 |
| 音频捕获 | `pyaudiowpatch`（PyAudio WASAPI loopback 分支） | Windows 系统音频捕获最佳方案 |
| 语音转文字 | `faster-whisper`（本地） | 隐私好、零成本、可离线 |
| VAD（语音活动检测） | `silero-vad` | 轻量、准确、实时性好 |
| 配置管理 | `pydantic-settings` + YAML | 类型校验 + 灵活配置 |

### 前端

| 模块 | 技术方案 | 理由 |
|------|---------|------|
| 框架 | React 18 + TypeScript | 生态成熟、类型安全 |
| 构建 | Vite | 极快的 HMR，开箱即用 |
| 样式 | TailwindCSS + shadcn/ui | 原子化 CSS + 可定制组件库 |
| 状态管理 | Zustand | 轻量、无样板代码 |
| 实时通信 | WebSocket 原生 API | 音频转录实时推送、对话流式输出 |
| HTTP 请求 | fetch + SWR | 轻量缓存、自动重新验证 |
| Markdown 渲染 | react-markdown + remark-gfm | 对话内容支持富文本 |
| 图标 | lucide-react | 轻量美观 |

---

## 三、系统架构

```
┌─────────────────────────────────────────────────────┐
│                    前端 (React + Vite)                │
│  ┌──────────┐  ┌──────────┐  ┌───────────────────┐  │
│  │ 对话页面  │  │ 知识导入  │  │  音频监听可视化    │  │
│  │          │  │          │  │                   │  │
│  │ 流式输出  │  │ 文件上传  │  │ 实时波形/转录显示  │  │
│  │ RAG上下文 │  │ 归纳进度  │  │ 手动开关控制      │  │
│  │ 历史会话  │  │ 知识库管理│  │ 问答记录          │  │
│  └────┬─────┘  └────┬─────┘  └────────┬──────────┘  │
│       │REST/SSE      │REST             │WebSocket     │
└───────┼──────────────┼─────────────────┼─────────────┘
        │              │                 │
┌───────▼──────────────▼─────────────────▼─────────────┐
│               后端 API (FastAPI)                       │
│  ┌─────────┐  ┌───────────┐  ┌──────────────────┐   │
│  │ Chat    │  │ Ingestion │  │ Audio WebSocket    │   │
│  │ Router  │  │ Router    │  │ Endpoint           │   │
│  └────┬────┘  └─────┬─────┘  └────────┬─────────┘   │
│       │             │                 │              │
│  ┌────▼─────────────▼─────────────────▼─────────┐   │
│  │              核心服务层 (Core)                  │   │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────────┐  │   │
│  │  │LLMClient │ │RagStore  │ │AudioListener │  │   │
│  │  └────┬─────┘ └────┬─────┘ └──────┬───────┘  │   │
│  │       │            │               │           │   │
│  │  ┌────▼────────────▼───────────────▼──────┐  │   │
│  │  │     LLM API    ChromaDB    faster-whisper│  │   │
│  │  │  (DeepSeek/    (持久化)    silero-vad   │  │   │
│  │  │   火山/公益站)              pyaudiowpatch│  │   │
│  │  └────────────────────────────────────────┘  │   │
│  └──────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────┘
```

---

## 四、项目结构

```
interview_agent/
├── backend/
│   ├── config/
│   │   ├── config.yaml              # 主配置（LLM/Embedding/音频参数）
│   │   └── .env.example             # 环境变量模板
│   ├── src/
│   │   └── interview_agent/
│   │       ├── __init__.py
│   │       ├── main.py               # FastAPI 应用入口
│   │       ├── api/
│   │       │   ├── __init__.py
│   │       │   ├── deps.py          # 依赖注入（LLM/RAG 单例）
│   │       │   ├── routers/
│   │       │   │   ├── chat.py      # 对话 REST + SSE 流式
│   │       │   │   ├── ingestion.py # 知识导入 REST
│   │       │   │   ├── rag.py       # RAG 知识库管理 REST
│   │       │   │   └── audio.py     # 音频 WebSocket 端点
│   │       │   └── schemas/         # Pydantic 请求/响应模型
│   │       │       ├── chat.py
│   │       │       ├── ingestion.py
│   │       │       └── audio.py
│   │       ├── core/
│   │       │   ├── llm_client.py    # 统一 LLM 客户端（多 provider 切换）
│   │       │   ├── embeddings.py    # Embedding 客户端（硅基流动 API）
│   │       │   ├── rag_store.py     # ChromaDB 封装（含时间衰减重排）
│   │       │   ├── reranker.py      # 时间衰减重排算法
│   │       │   └── config.py        # Pydantic Settings 配置
│   │       ├── ingestion/
│   │       │   ├── parser.py        # Markdown/纯文本对话解析器
│   │       │   ├── summarizer.py    # LLM 归纳摘要（单轮QA / 全量会话 / 导入）
│   │       │   └── importer.py      # 导入编排
│   │       ├── chat/
│   │       │   ├── engine.py        # 对话引擎：RAG 检索 + 生成 + 回写 + 计数器
│   │       │   └── session.py      # 会话管理：轮次计数 + 全量总结触发
│   │       ├── audio/
│   │       │   ├── capture.py       # 系统音频捕获（WASAPI loopback）
│   │       │   ├── vad.py           # 语音活动检测
│   │       │   ├── stt.py           # 语音转文字
│   │       │   ├── detector.py      # 问题检测
│   │       │   └── listener.py      # 音频编排 + WebSocket 推送
│   │       └── utils/
│   │           ├── logger.py
│   │           └── text.py
│   ├── data/
│   │   ├── chromadb/                # ChromaDB 持久化
│   │   └── uploads/                 # 上传的对话文件暂存
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
│
├── frontend/
│   ├── src/
│   │   ├── main.tsx
│   │   ├── App.tsx                  # 路由 + 布局
│   │   ├── components/
│   │   │   ├── layout/
│   │   │   │   └── Sidebar.tsx      # 侧边导航
│   │   │   ├── chat/
│   │   │   │   ├── ChatWindow.tsx   # 对话窗口（流式渲染）
│   │   │   │   ├── MessageBubble.tsx
│   │   │   │   ├── ContextPanel.tsx # 显示 RAG 检索到的上下文
│   │   │   │   └── ProviderSelect.tsx
│   │   │   ├── ingestion/
│   │   │   │   ├── FileUpload.tsx   # 拖拽上传
│   │   │   │   ├── ImportProgress.tsx # 导入归纳进度
│   │   │   │   └── KnowledgeList.tsx # 知识库列表/搜索/删除
│   │   │   └── audio/
│   │       ├── AudioVisualizer.tsx  # 实时音频波形
│   │       ├── TranscriptView.tsx   # 实时转录文本
│   │       ├── QaCard.tsx          # 问答记录卡片
│   │       └── AudioControl.tsx    # 手动开关按钮
│   │   ├── pages/
│   │   │   ├── ChatPage.tsx
│   │   │   ├── ImportPage.tsx
│   │   │   └── AudioPage.tsx
│   │   ├── hooks/
│   │   │   ├── useChat.ts           # 对话 SSE hook
│   │   │   ├── useAudioSocket.ts    # WebSocket hook
│   │   │   └── useImport.ts         # 导入进度 hook
│   │   ├── stores/
│   │   │   ├── chatStore.ts         # Zustand 对话状态
│   │   │   ├── audioStore.ts        # Zustand 音频状态
│   │   │   └── importStore.ts
│   │   ├── api/
│   │   │   └── client.ts           # API 封装
│   │   └── types/
│   │       └── index.ts
│   ├── index.html
│   ├── vite.config.ts
│   ├── tailwind.config.ts
│   ├── tsconfig.json
│   └── package.json
│
├── docker-compose.yml               # 一键启动前后端
├── Makefile                         # 快捷命令
└── README.md
```

---

## 五、核心模块设计

### 5.1 配置系统 (`backend/config/config.yaml`)

```yaml
llm:
  default_provider: deepseek
  providers:
    deepseek:
      base_url: "https://api.deepseek.com/v1"
      model: "deepseek-chat"
      api_key: "${DEEPSEEK_API_KEY}"
    volcano:
      base_url: "https://ark.cn-beijing.volces.com/api/v3"
      model: "glm-5.2"
      api_key: "${VOLCANO_API_KEY}"
    community:
      base_url: "https://your-community-site.com/v1"
      model: "gpt-4o-mini"
      api_key: "${COMMUNITY_API_KEY}"

embedding:
  provider: "api"
  api:
    base_url: "https://api.siliconflow.cn/v1"  # 硅基流动
    model: "BAAI/bge-large-zh-v1.5"  # 待用户确认
    api_key: "${SILICONFLOW_API_KEY}"

rag:
  persist_dir: "./data/chromadb"
  collection_name: "interview_knowledge"
  chunk_size: 500
  chunk_overlap: 100
  top_k: 5
  # 时间衰减重排
  rerank:
    enabled: true
    # 时间衰减函数: score * exp(-λ * days_since_created)
    # λ 越大，时间衰减越快，近期内容越优先
    decay_lambda: 0.05          # 每天衰减 5%（约 14 天半衰期）
    rerank_top_n: 20            # 先召回 N 条候选，再重排取 top_k
  # 会话全量总结触发
  session_summary:
    trigger_interval: 5         # 每 5 轮触发一次全量总结

audio:
  sample_rate: 16000
  chunk_duration_ms: 1000
  vad_threshold: 0.5
  silence_duration_ms: 2000
  stt:
    model_size: "base"
    device: "auto"

server:
  host: "0.0.0.0"
  port: 8000
  cors_origins: ["http://localhost:5173"]  # Vite dev server
```

### 5.2 LLM 客户端 (`core/llm_client.py`)

```python
class LLMClient:
    """统一 LLM 客户端，所有 provider 均走 OpenAI 兼容协议"""
    def __init__(self, config: LLMConfig):
        # 预初始化所有 provider 的 AsyncOpenAI client
        ...

    async def chat(self, messages, provider=None, stream=False, **kwargs) -> str | AsyncGenerator:
        # 支持 runtime 切换 provider + 流式输出
        ...

    async def embed(self, texts: list[str]) -> list[list[float]]:
        # 调用硅基流动 embedding API
        ...
```

**关键设计**：不使用 LangChain，直接用 `openai` SDK，所有 provider 仅 `base_url` 不同。

### 5.3 RAG 存储 (`core/rag_store.py`)

```python
class RagStore:
    def __init__(self, config: RagConfig, embedder: Embedder):
        self.client = chromadb.PersistentClient(path=config.persist_dir)
        self.collection = self.client.get_or_create_collection(...)
        ...

    def add(self, content: str, source: str, metadata: dict):
        """存入一条记录：分块 -> embedding -> 存储

        metadata 中自动注入 created_at (ISO timestamp) 供时间衰减使用
        """
        ...

    def query(self, query_text: str, top_k: int = 5, filters: dict = None) -> list[dict]:
        """检索相关上下文（含时间衰减重排）

        流程：
        1. 向量召回 rerank_top_n 条候选（默认 20）
        2. 对每条候选计算时间衰减得分：
           final_score = similarity_score * exp(-λ * days_since_created)
           - similarity_score = 1 - chroma_distance  (cosine 归一化到 0~1)
           - days_since_created = (now - metadata.created_at).days
           - λ = decay_lambda (默认 0.05, ~14天半衰期)
        3. 按 final_score 降序排列，取 top_k 返回
        """
        ...

    def list_all(self, page: int = 1, size: int = 20) -> dict:
        """分页列出所有条目"""
        ...

    def delete(self, ids: list[str]):
        """删除指定条目"""
        ...

    def search(self, keyword: str) -> list[dict]:
        """关键词搜索（metadata + 全文）"""
        ...
```

**时间衰减重排算法**：

```
# 召回阶段：从 ChromaDB 取 rerank_top_n (默认20) 条候选
candidates = collection.query(query_embedding=query_vec, n_results=rerank_top_n)

# 重排阶段：对每条候选计算时间衰减得分
for candidate in candidates:
    days_old = (now - candidate.metadata["created_at"]).days
    time_penalty = exp(-decay_lambda * days_old)
    similarity = 1 - candidate.distance          # cosine distance -> similarity
    final_score = similarity * time_penalty

# 按 final_score 降序，取 top_k
results = sorted(candidates, key=final_score, descending=True)[:top_k]
```

**衰减曲线示例** (λ=0.05)：

| 内容年龄 | 时间因子 | 效果 |
|---------|---------|------|
| 当天 | 1.00 | 无衰减 |
| 7天前 | 0.70 | 轻微降权 |
| 14天前 | 0.50 | 半衰 |
| 30天前 | 0.22 | 大幅降权 |
| 60天前 | 0.05 | 几乎不召回 |

**元数据设计**：
```json
{
  "source_file": "chat_001.md",
  "source_type": "import" | "chat" | "audio" | "session_summary",
  "created_at": "2025-08-09T10:30:00Z",   // 时间衰减基准字段
  "session_id": "sess_abc123",            // 所属会话（session_summary 特有）
  "turn_range": "1-5",                     // 涵盖轮次（session_summary 特有）
  "topics": ["Redis", "缓存一致性"],
  "summary": "讨论了 Redis 缓存穿透/击穿/雪崩的解决方案..."
}
```

### 5.4 对话导入 (`ingestion/`)

#### 解析器 (`parser.py`)
```python
class ConversationParser:
    def parse(self, content: str) -> list[Conversation]:
        """
        识别对话结构：
        - Markdown 标题/分割线作为对话边界
        - "用户:" / "AI:" / "Human:" / "Assistant:" 等角色标记
        - 纯文本按段落分割
        """
        ...
```

#### 归纳器 (`summarizer.py`)
```python
class ConversationSummarizer:
    async def summarize(self, conversation: Conversation) -> Summary:
        """LLM 结构化归纳：话题标签 + 核心摘要 + 技术要点 + 问答对"""
        ...

    async def summarize_qa(self, question: str, answer: str) -> str:
        """单轮问答摘要，用于逐轮回写 RAG"""
        ...

    async def summarize_session(self, transcript: str, turn_range: str, session_id: str) -> str:
        """全量会话总结，每 5 轮触发一次

        与单轮摘要的区别：
        - 提取跨轮次的技术主题演进
        - 合并重复讨论的话题
        - 保留对话中的决策/结论
        - 标注涉及的轮次范围
        """
        ...
```

**单轮问答摘要 Prompt**：
```
请用简洁的语言概括以下问答对的核心知识点（50-100字），
确保包含关键技术术语，便于未来检索：

问题：{question}
回答：{answer}
```

**全量会话总结 Prompt**：
```
你是一个面试对话分析助手。以下是本次会话第 {turn_range} 轮的全部对话记录。
请生成一份结构化的全量会话总结：

1. 【核心主题】本次会话讨论的主要技术领域（2-3个关键词）
2. 【主题演进】按时间顺序梳理讨论话题如何展开
3. 【关键结论】对话中形成的决策、方案、结论
4. 【技术要点汇总】合并去重后列出所有技术要点
5. 【值得复用的知识】哪些内容对未来面试/对话最有价值

对话记录：
{transcript}
```

**导入归纳 Prompt**（用于批量导入历史对话）：
```
你是一个面试对话分析助手。请分析以下对话记录，提取结构化信息：

1. 【话题标签】2-5个关键词标签
2. 【核心摘要】100-200字概述对话主要内容
3. 【关键技术点】列出讨论的技术要点
4. 【重要问答】提取有价值的问答对（如有）
5. 【可复用知识】哪些内容在未来面试/对话中值得引用

对话内容：
{conversation_text}
```

#### 导入编排 (`importer.py`)
```python
class Importer:
    async def import_file(self, file_path: str, on_progress=None) -> ImportResult:
        """
        1. 读取文件
        2. 解析对话
        3. 逐条 LLM 归纳摘要（通过 on_progress 回调报告进度）
        4. 摘要 -> embedding -> 存入 ChromaDB
        """
        ...
```

### 5.5 对话引擎 (`chat/engine.py`)

```python
class ChatEngine:
    def __init__(self, llm: LLMClient, rag: RagStore, summarizer: ConversationSummarizer):
        self.turn_counter = 0           # 当前会话轮次计数器
        self.conversation_history = []  # 当前会话完整历史（供全量总结）
        self.session_id = generate_session_id()
        ...

    async def chat(self, user_message: str, provider=None) -> AsyncGenerator[str, None]:
        # 1. RAG 检索相关历史上下文（自动应用时间衰减重排）
        context = self.rag.query(user_message, top_k=5)

        # 2. 构建 system prompt（注入 RAG 上下文）
        # 3. LLM 流式生成回复
        full_response = ""
        async for chunk in self.llm.chat(messages, provider=provider, stream=True):
            full_response += chunk
            yield chunk

        # 4. 轮次计数 + 回写
        self.turn_counter += 1
        self.conversation_history.append({"user": user_message, "assistant": full_response})

        # 5. 每轮问答单独存入 RAG（带 created_at 时间戳）
        await self._store_exchange(user_message, full_response)

        # 6. 计数器触发：每 5 轮做一次全量会话总结
        if self.turn_counter % self.config.rag.session_summary.trigger_interval == 0:
            await self._generate_session_summary()

    async def _store_exchange(self, question: str, answer: str):
        """将本轮问答归纳后存入 RAG"""
        summary = await self.summarizer.summarize_qa(question, answer)
        self.rag.add(
            content=summary,
            source="chat",
            metadata={
                "type": "chat",
                "session_id": self.session_id,
                "turn": self.turn_counter,
            }
        )

    async def _generate_session_summary(self):
        """全量会话总结：将本会话截至当前的所有轮次归纳为一条摘要存入 RAG

        - 覆盖范围：第 1 轮到当前轮的全部对话
        - source_type = "session_summary"，元数据记录 turn_range
        - 这条总结会在未来检索中被时间衰减优先召回（因为最新）
        """
        full_transcript = self._format_transcript(self.conversation_history)
        session_summary = await self.summarizer.summarize_session(
            full_transcript,
            turn_range=f"1-{self.turn_counter}",
            session_id=self.session_id,
        )
        self.rag.add(
            content=session_summary,
            source="session_summary",
            metadata={
                "type": "session_summary",
                "session_id": self.session_id,
                "turn_range": f"1-{self.turn_counter}",
            }
        )
```

**双轨存储机制**：

```
轮次 1 → 存储 [单轮QA摘要 #1]           turn_counter=1
轮次 2 → 存储 [单轮QA摘要 #2]           turn_counter=2
轮次 3 → 存储 [单轮QA摘要 #3]           turn_counter=3
轮次 4 → 存储 [单轮QA摘要 #4]           turn_counter=4
轮次 5 → 存储 [单轮QA摘要 #5]           turn_counter=5
       → 触发全量总结 [会话摘要 #1-5]    source_type=session_summary
轮次 6 → 存储 [单轮QA摘要 #6]           turn_counter=6
  ...
轮次 10 → 存储 [单轮QA摘要 #10]         turn_counter=10
        → 触发全量总结 [会话摘要 #1-10]  source_type=session_summary
```

- **单轮QA摘要**：粒度细，保留具体问答细节
- **会话全量总结**：粒度粗，提供上下文全貌，且因为是最新生成的，时间衰减重排会优先召回

**跨会话持久化**：每轮对话结束后自动归纳并存入 RAG，下次新会话发起时自动检索到历史对话内容。会话全量总结提供了更高层次的知识压缩，让跨会话检索更高效。

### 5.6 实时音频监听 (`audio/`)

**使用方式**：用户在前端页面手动点击「开始监听」/「停止监听」按钮，确保只在 Zoom/腾讯会议面试期间运行。

```
[前端点击开始] → WebSocket 连接建立
                        ↓
         WASAPI Loopback 捕获系统音频
                        ↓
              Silero VAD 检测语音段
                        ↓
          静音超时(2s) → 一句话结束
                        ↓
            faster-whisper 转录
                        ↓
        WebSocket 推送转录文本到前端（实时显示）
                        ↓
          LLM 判断是否为面试提问
                        ↓
     是提问 → RAG 检索 + LLM 生成答案
                ↓                ↓
     WebSocket 推送答案到前端    存入 RAG
     否 → 继续监听
                        ↓
              [前端点击停止] → 关闭音频流
```

#### 音频编排器 (`listener.py`) - 与 WebSocket 集成

```python
class AudioListener:
    """实时音频监听，通过 WebSocket 向前端推送事件"""

    async def start(self, websocket: WebSocket):
        """
        启动监听，通过 WebSocket 推送以下事件类型：
        - {"type": "status", "data": "listening"}     监听状态
        - {"type": "transcript", "data": "..."}        实时转录文本
        - {"type": "question_detected", "data": "..."}  检测到提问
        - {"type": "answer", "data": "..."}             生成的答案
        - {"type": "error", "data": "..."}              错误信息
        """
        capture = SystemAudioCapture(...)
        vad = VoiceActivityDetector(...)
        stt = SpeechToText(...)
        detector = QuestionDetector(...)
        chat_engine = ChatEngine(...)

        async for audio_segment in capture.stream():
            if vad.has_speech(audio_segment):
                buffer.append(audio_segment)
            elif buffer.is_complete():
                text = stt.transcribe(buffer.flush())
                await websocket.send_json({"type": "transcript", "data": text})

                is_q, question = await detector.is_question(text)
                if is_q:
                    await websocket.send_json({"type": "question_detected", "data": question})
                    async for chunk in chat_engine.chat(question):
                        await websocket.send_json({"type": "answer_chunk", "data": chunk})

    async def stop(self):
        """停止监听，关闭音频流"""
        ...
```

#### 问题检测 (`detector.py`)
```python
class QuestionDetector:
    async def is_question(self, text: str) -> tuple[bool, str]:
        """
        LLM 轻量判断：是否是面试相关的提问
        返回 (是否提问, 提取的问题文本)
        """
        ...
```

---

## 六、后端 API 设计

### 6.1 REST API

| 方法 | 路径 | 功能 |
|------|------|------|
| POST | `/api/chat` | 发送消息，SSE 流式返回回复 |
| GET | `/api/chat/sessions` | 获取所有会话列表 |
| GET | `/api/chat/sessions/{id}` | 获取会话历史 |
| POST | `/api/ingestion/upload` | 上传文件并触发导入归纳 |
| GET | `/api/ingestion/status/{task_id}` | 查询导入任务进度 |
| GET | `/api/rag/items` | 分页列出知识库条目 |
| GET | `/api/rag/search` | 关键词搜索 |
| DELETE | `/api/rag/items/{id}` | 删除条目 |
| GET | `/api/rag/stats` | 知识库统计信息 |
| GET | `/api/llm/providers` | 列出可用 LLM provider |
| GET | `/api/audio/devices` | 列出系统音频设备 |

### 6.2 WebSocket API

**端点**: `ws://localhost:8000/api/audio/ws`

```typescript
// 前端 → 后端
{ "action": "start" }           // 开始监听
{ "action": "stop" }             // 停止监听
{ "action": "get_status" }       // 查询当前状态

// 后端 → 前端
{ "type": "status", "data": "listening" }
{ "type": "audio_level", "data": 0.65 }          // 实时音量（用于波形）
{ "type": "transcript", "data": "请介绍一下..." }  // 转录文本
{ "type": "question_detected", "data": "请介绍一下Redis缓存穿透" }
{ "type": "answer_chunk", "data": "缓存穿透是指..." }  // 流式答案
{ "type": "answer_done", "data": "" }
{ "type": "error", "data": "音频设备不可用" }
```

---

## 七、前端页面设计

### 7.1 对话页面 (`ChatPage.tsx`)

```
┌──────────────────────────────────────────────────────┐
│  [Provider: DeepSeek ▼]              [新会话]        │
├────────────┬─────────────────────────────────────────┤
│  会话列表   │                                         │
│            │     💬 用户消息气泡                       │
│  • Redis   │     🤖 AI 回复（Markdown 渲染，流式）     │
│  • 项目经验  │                                         │
│  • 面试技巧  │     💬 用户消息气泡                       │
│  • ...      │     🤖 AI 回复...                        │
│            │                                         │
│            │  ┌─────────────────────────────────┐    │
│            │  │ RAG 上下文（可折叠面板）          │    │
│            │  │ 📎 检索到 3 条相关知识：          │    │
│            │  │ 1. Redis缓存一致性讨论...         │    │
│            │  │ 2. 项目中的Redis应用...           │    │
│            │  └─────────────────────────────────┘    │
│            │                                         │
│            │  ┌─────────────────────────────────┐    │
│            │  │ 输入消息...                  [发送]│    │
│            │  └─────────────────────────────────┘    │
└────────────┴─────────────────────────────────────────┘
```

**功能**：
- 流式输出（SSE），打字机效果
- RAG 检索到的上下文以可折叠面板展示，透明可见
- 会话列表侧栏，点击切换历史会话（跨会话，存于 RAG）
- Provider 切换下拉框
- Markdown 渲染（代码高亮、表格、列表）

### 7.2 知识导入页面 (`ImportPage.tsx`)

```
┌──────────────────────────────────────────────────────┐
│  知识导入                                              │
├──────────────────────────────────────────────────────┤
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │                                              │   │
│  │     📁 拖拽文件到此处，或点击选择文件          │   │
│  │        支持 .md / .txt 格式                  │   │
│  │                                              │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  待导入文件：                                         │
│  ┌──────────────────────────────────────────────┐   │
│  │ ✅ chat_001.md          [解析中...]  60%      │   │
│  │ ⏳ chat_002.md          等待中                 │   │
│  │ ✅ chat_003.md          已完成（3条知识）       │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  [开始导入]                                           │
│                                                      │
├──────────────────────────────────────────────────────┤
│  知识库管理                          [搜索...] 🔍     │
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │ #1  Redis缓存一致性                          │   │
│  │ 来源: chat_001.md  |  标签: Redis, 缓存       │   │
│  │ 摘要: 讨论了缓存穿透/击穿/雪崩的解决方案...    │   │
│  │                              [查看详情] [删除] │   │
│  ├──────────────────────────────────────────────┤   │
│  │ #2  项目经验-微服务架构                       │   │
│  │ 来源: chat_003.md  |  标签: 微服务, 架构       │   │
│  │ 摘要: Spring Cloud微服务拆分经验...           │   │
│  │                              [查看详情] [删除] │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  共 42 条知识  |  第 1/3 页  < 1 2 3 >                │
└──────────────────────────────────────────────────────┘
```

**功能**：
- 拖拽上传文件（支持多文件批量）
- 实时导入进度：解析中 → 归纳中 → 存储中 → 完成
- 每个文件显示处理状态和提取的知识条数
- 知识库管理：分页列表、关键词搜索、查看详情、删除

### 7.3 音频监听页面 (`AudioPage.tsx`)

```
┌──────────────────────────────────────────────────────┐
│  实时音频监听                                          │
├──────────────────────────────────────────────────────┤
│                                                      │
│              ┌──────────────┐                        │
│              │              │                        │
│              │   🔴 开始监听  │   ← 大按钮，手动开关   │
│              │              │                        │
│              └──────────────┘                        │
│                                                      │
│  状态: ● 已停止  /  ● 监听中  /  ● 转录中             │
│  设备: 扬声器 (Realtek Audio)                          │
│                                                      │
│  ┌──────────────────────────────────────────────┐   │
│  │            实时音频波形                        │   │
│  │  ▁▃▅▇▇▅▃▁▁▃▅▇█▇▅▃▁▁▃▅▇▇▅▃▁                │   │
│  │  ▁▃▅▇▇▅▃▁▁▃▅▇█▇▅▃▁▁▃▅▇▇▅▃▁                │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  实时转录：                                           │
│  ┌──────────────────────────────────────────────┐   │
│  │ [10:32:15] 面试官：请你介绍一下你在项目中       │   │
│  │            使用Redis的经验                     │   │
│  │ [10:32:28] 面试官：那缓存穿透怎么解决呢？       │   │
│  │                                                │   │
│  │  ⚡ 检测到提问，正在生成回答...                │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  问答记录：                                           │
│  ┌──────────────────────────────────────────────┐   │
│  │ ❓ Q: 请介绍一下你在项目中使用Redis的经验      │   │
│  │                                                │   │
│  │ 💡 A: 在我的项目中，Redis主要用于...           │   │
│  │     （RAG上下文：检索到2条相关知识）          │   │
│  ├──────────────────────────────────────────────┤   │
│  │ ❓ Q: 那缓存穿透怎么解决呢？                    │   │
│  │                                                │   │
│  │ 💡 A: 缓存穿透可以通过布隆过滤器...            │   │
│  └──────────────────────────────────────────────┘   │
│                                                      │
│  本次监听共 5 个问题  |  [清空记录]                    │
└──────────────────────────────────────────────────────┘
```

**功能**：
- 大按钮手动开关音频监听（确保只在面试时运行）
- 实时音频波形可视化（通过 WebSocket 推送 audio_level）
- 实时转录文本流（逐句显示，带时间戳）
- 问题检测高亮 + 自动回答（流式输出）
- 问答记录卡片列表（含 RAG 引用来源）
- 问答自动存入 RAG

---

## 八、实施阶段

### 阶段一：后端基础设施（~2天）
- [ ] 项目初始化：pyproject.toml、目录结构、依赖安装
- [ ] 配置系统：config.yaml + pydantic-settings + .env
- [ ] LLM 客户端：多 provider 切换 + 流式输出
- [ ] Embedding 客户端：硅基流动 API
- [ ] RAG 存储：ChromaDB 封装（add/query/list/delete）
- [ ] FastAPI 基础框架 + 依赖注入
- **验收**：能通过 API 调用 LLM，能存取 ChromaDB 向量

### 阶段二：对话导入与归纳（~2天）
- [ ] 解析器：Markdown/纯文本对话解析
- [ ] 归纳器：LLM 结构化摘要
- [ ] 导入器：文件导入 + 进度回调
- [ ] REST API：`POST /api/ingestion/upload` + 进度查询
- **验收**：通过 API 上传 Markdown 文件，能归纳存入 ChromaDB

### 阶段三：RAG 增强对话（~1天）
- [ ] 对话引擎：RAG 检索 + 上下文注入 + 流式生成 + 回写 RAG
- [ ] REST API：`POST /api/chat`（SSE 流式）+ 会话管理
- [ ] RAG 管理 API：列表/搜索/删除/统计
- **验收**：通过 API 发起对话，自动检索历史上下文，对话后回写 RAG

### 阶段四：前端开发（~3天）
- [ ] 项目初始化：Vite + React + TS + TailwindCSS + shadcn/ui
- [ ] 布局 + 路由 + 侧边导航
- [ ] 对话页面：流式渲染 + RAG 上下文面板 + Provider 切换
- [ ] 知识导入页面：拖拽上传 + 进度展示 + 知识库管理
- [ ] API 封装 + Zustand 状态管理
- [ ] Vite 代理配置（开发时代理到后端）
- **验收**：前端三个页面可用，对话流式输出，知识导入可操作

### 阶段五：实时音频监听（~3天）
- [ ] 系统音频捕获：pyaudiowpatch WASAPI loopback
- [ ] VAD：silero-vad 语音段检测
- [ ] STT：faster-whisper 本地转录
- [ ] 问题检测：LLM 判断是否提问
- [ ] WebSocket 端点：音频编排 + 实时事件推送
- [ ] 前端音频页面：波形可视化 + 实时转录 + 问答记录
- **验收**：前端点击开始监听，播放系统音频中的问题，能实时转录并回答

### 阶段六：完善与优化（~2天）
- [ ] 单元测试 + 集成测试
- [ ] 错误处理与重试（LLM API 不稳定时 fallback）
- [ ] 日志系统
- [ ] Docker Compose 一键部署
- [ ] Makefile 快捷命令
- [ ] README 文档

---

## 九、CLI 命令（辅助开发用）

```bash
# 后端开发
make backend-dev      # uvicorn 热重载启动
make backend-test     # 运行后端测试

# 前端开发
make frontend-dev     # vite dev server
make frontend-build   # 生产构建

# 全栈启动
make dev              # 同时启动前后端（concurrently）
make build            # 构建前端 + Docker 打包

# 数据管理
make import FILE=chat_001.md   # CLI 快速导入
make rag-list                  # 查看 RAG 内容
```

---

## 十、关键技术风险与对策

| 风险 | 影响 | 对策 |
|------|------|------|
| Windows 系统音频捕获兼容性 | 音频模块不可用 | pyaudiowatch 已验证支持 WASAPI loopback；备选 sounddevice |
| faster-whisper 实时性不足 | 转录延迟过高 | 使用 `base` 模型 + beam_size=1；备选在线 STT |
| WebSocket 连接稳定性 | 音频监听断连 | 心跳检测 + 自动重连 + 前端重连提示 |
| LLM API 不稳定（公益站） | 归纳/对话失败 | 重试机制 + 自动 fallback 到备用 provider |
| 大文件导入阻塞 | API 超时 | 后台任务 + 进度轮询/SSE 推送进度 |
| ChromaDB 检索质量 | RAG 不准确 | 优化 chunk 策略 + metadata 过滤 + 可调 top_k |
| 前后端跨域 | 请求被拦截 | FastAPI CORS 中间件 + Vite 代理 |
| 时间衰减参数不合理 | 近期内容过度优先或无效 | decay_lambda 可配置，提供衰减曲线供调参参考；可关闭重排做 A/B 对比 |
| 全量总结 token 超限 | LLM 调用失败 | 超过阈值时截断早期轮次或采用分批总结再合并策略 |

---

## 十一、依赖清单

### 后端 (`backend/pyproject.toml`)

```toml
[project]
dependencies = [
    # Web
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.30.0",
    "python-multipart>=0.0.9",
    "websockets>=12.0",

    # LLM & Embedding
    "openai>=1.40.0",
    "pydantic-settings>=2.0",
    "pyyaml>=6.0",

    # RAG
    "chromadb>=0.5.0",

    # Audio
    "pyaudiowpatch>=0.2.12",
    "numpy>=1.24",
    "faster-whisper>=1.0",
    "silero-vad>=5.1",

    # Utils
    "loguru>=0.7",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-asyncio>=0.23", "httpx>=0.27"]
```

### 前端 (`frontend/package.json`)

```json
{
  "dependencies": {
    "react": "^18.3.0",
    "react-dom": "^18.3.0",
    "react-router-dom": "^6.26.0",
    "zustand": "^4.5.0",
    "swr": "^2.2.0",
    "react-markdown": "^9.0.0",
    "remark-gfm": "^4.0.0",
    "lucide-react": "^0.400.0",
    "clsx": "^2.1.0",
    "tailwind-merge": "^2.4.0",
    "class-variance-authority": "^0.7.0"
  },
  "devDependencies": {
    "@types/react": "^18.3.0",
    "@types/react-dom": "^18.3.0",
    "@vitejs/plugin-react": "^4.3.0",
    "typescript": "^5.5.0",
    "vite": "^5.3.0",
    "tailwindcss": "^3.4.0",
    "autoprefixer": "^10.4.0",
    "postcss": "^8.4.0"
  }
}
```

---

## 十二、已确认事项

| # | 问题 | 确认方案 |
|---|------|---------|
| 1 | Embedding 端点 | 硅基流动 API（OpenAI 兼容格式），具体配置稍后提供 |
| 2 | TTS 朗读 | 不需要，终端/页面文字显示即可 |
| 3 | 问题检测场景 | 仅监听 Zoom/腾讯会议面试对话，手动开关确保音频完整性 |
| 4 | 对话历史持久化 | 跨会话保存，每轮对话自动归纳后存入 RAG，新会话自动检索 |

---

## 十三、待用户后续提供

1. **硅基流动 API Key + 具体模型名**（embedding 配置）
2. **各 LLM provider 的 API Key**（DeepSeek / 火山引擎 / 公益站）
3. **火山引擎 GLM 模型的确切 endpoint/model id**
