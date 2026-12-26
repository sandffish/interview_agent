import os
import re
import yaml
from pathlib import Path
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings
from typing import Optional


def _load_env(env_path: Path):
    """Load .env file into os.environ if it exists."""
    if not env_path.exists():
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip()
                if key and key not in os.environ:
                    os.environ[key] = value


class LLMProviderConfig(BaseModel):
    base_url: str
    model: str
    api_key: str = ""


class LLMConfig(BaseModel):
    default_provider: str = "deepseek"
    providers: dict[str, LLMProviderConfig] = {}


class EmbeddingAPIConfig(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    timeout_s: float = 20.0


class EmbeddingLocalConfig(BaseModel):
    """Local sentence-transformers embedder (offline, ~80ms/query)."""

    model: str = "BAAI/bge-small-zh-v1.5"
    device: str = "cpu"
    batch_size: int = 32
    query_instruction: str = "为这个句子生成表示以用于检索相关文章："


class EmbeddingConfig(BaseModel):
    # "local" = sentence-transformers（快、离线）；"api" = 硅基流动（实测 ~18s/次）
    provider: str = "local"
    api: EmbeddingAPIConfig = EmbeddingAPIConfig()
    local: EmbeddingLocalConfig = EmbeddingLocalConfig()


class RerankConfig(BaseModel):
    enabled: bool = True
    decay_lambda: float = 0.05
    rerank_top_n: int = 20


class SessionSummaryConfig(BaseModel):
    trigger_interval: int = 5


class RagConfig(BaseModel):
    persist_dir: str = "./data/chromadb"
    collection_name: str = "interview_knowledge"
    chunk_size: int = 500
    chunk_overlap: int = 100
    top_k: int = 5
    rerank: RerankConfig = RerankConfig()
    session_summary: SessionSummaryConfig = SessionSummaryConfig()


class AudioSttConfig(BaseModel):
    # "local" = faster-whisper on CPU (fast, offline, ~1-2s per question).
    # "api"   = SiliconFlow SenseVoice (needs network, measured 25-60s -> fallback only).
    provider: str = "local"
    model_size: str = "small"
    device: str = "auto"
    compute_type: str = ""  # "" -> auto (int8 on CPU)
    language: str = "zh"
    beam_size: int = 1
    # Biases whisper toward simplified Chinese + correct domain terms.
    initial_prompt: str = (
        "以下是普通话面试对话，请使用简体中文并加上标点。常见术语：RAG、大模型、Agent、"
        "向量数据库、检索增强生成、微调、prompt。"
    )
    api_model: str = "FunAudioLLM/SenseVoiceSmall"
    # Hard cap on the online STT call so a slow API can never stall the interview.
    api_timeout_s: float = 20.0


class InterviewConfig(BaseModel):
    """Tuning for the live interview question/answer pipeline."""

    question_first: bool = True
    max_answer_chars: int = 500
    # RAG lookup is best-effort: if it is slower than this we answer without
    # historical context rather than making the interviewer wait.
    retrieval_timeout_s: float = 5.0


class HotkeyConfig(BaseModel):
    """System-wide hotkeys (Windows) so recording works while Zoom has focus."""

    enabled: bool = True
    # 开始 / 停止录制。注意：注册后该键会被本程序独占，其他软件收不到。
    toggle: str = "f2"
    # 可选的"强制停止"键，例如 "ctrl+alt+x"；None = 不注册。
    stop: str | None = None


class AudioConfig(BaseModel):
    sample_rate: int = 16000
    chunk_duration_ms: int = 500
    vad_threshold: float = 0.5
    silence_duration_ms: int = 1200
    min_utterance_ms: int = 600
    max_utterance_ms: int = 60000
    device: int | str | None = None
    # 全局热键在还没点过按钮时的默认模式：manual（推荐）或 auto
    default_mode: str = "manual"
    stt: AudioSttConfig = AudioSttConfig()
    interview: InterviewConfig = InterviewConfig()
    hotkeys: HotkeyConfig = HotkeyConfig()


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])


class AppConfig(BaseSettings):
    llm: LLMConfig = LLMConfig()
    embedding: EmbeddingConfig = EmbeddingConfig()
    rag: RagConfig = RagConfig()
    audio: AudioConfig = AudioConfig()
    server: ServerConfig = ServerConfig()

    @classmethod
    def from_yaml(cls, config_path: str | Path) -> "AppConfig":
        config_path = Path(config_path)
        with open(config_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)

        def resolve_env(value):
            if isinstance(value, str):
                return re.sub(
                    r"\$\{(\w+)\}",
                    lambda m: os.environ.get(m.group(1), ""),
                    value,
                )
            elif isinstance(value, dict):
                return {k: resolve_env(v) for k, v in value.items()}
            elif isinstance(value, list):
                return [resolve_env(v) for v in value]
            return value

        resolved = resolve_env(raw)
        cfg = cls(**resolved)

        # Anchor relative data paths to the backend root (the folder that holds
        # config/), so the ChromaDB store does not silently depend on the
        # current working directory the server happens to be started from.
        root = Path(config_path).resolve().parent.parent
        persist = Path(cfg.rag.persist_dir)
        if not persist.is_absolute():
            cfg.rag.persist_dir = str((root / persist).resolve())
        return cfg

    def get_provider(self, name: str | None = None) -> LLMProviderConfig:
        provider_name = name or self.llm.default_provider
        if provider_name not in self.llm.providers:
            raise ValueError(f"LLM provider '{provider_name}' not found in config")
        return self.llm.providers[provider_name]


_config: Optional[AppConfig] = None


def get_config(config_path: str | Path | None = None) -> AppConfig:
    global _config
    if _config is None:
        # Load .env file
        base_dir = Path(__file__).parent.parent.parent.parent
        env_path = base_dir / "config" / ".env"
        _load_env(env_path)

        if config_path is None:
            config_path = base_dir / "config" / "config.yaml"
        _config = AppConfig.from_yaml(config_path)
    return _config


def reload_config(config_path: str | Path | None = None) -> AppConfig:
    global _config
    base_dir = Path(__file__).parent.parent.parent.parent
    env_path = base_dir / "config" / ".env"
    _load_env(env_path)

    if config_path is None:
        config_path = base_dir / "config" / "config.yaml"
    _config = AppConfig.from_yaml(config_path)
    return _config
