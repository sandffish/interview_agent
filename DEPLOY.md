# Interview Agent 部署流程

## 1. 环境

- Windows：完整 WASAPI loopback 与系统热键功能所需；其他平台可考虑文字问答，但不提供同等系统采音能力。
- Python 3.11+、Node.js 20+、npm、Git。首次安装和模型下载需要网络；CPU 可运行本地模型，GPU 配置按实际 PyTorch/CUDA 环境调整。

## 2. 安装后端和前端

在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".\backend[audio,dev]" silero-vad
Copy-Item backend/config/.env.example backend/config/.env
New-Item -ItemType Directory -Force backend/data/uploads | Out-Null
cd frontend
npm ci
cd ..
```

`audio` 额外依赖包含 loopback、faster-whisper 和本地 embedding 依赖。`silero-vad` 提供自动监听的语音检测模型；不可用时代码会回退到能量检测。无音频需求时可安装后端基础依赖，并根据配置额外安装 `sentence-transformers`。

## 3. 配置密钥与模型

编辑 `backend/config/.env`，至少填写当前 LLM 提供商的密钥，如 `DEEPSEEK_API_KEY`。其他提供商以及在线 STT/embedding 可使用模板中的相应变量。

在 `backend/config/config.yaml` 核对：

| 配置 | 作用 |
| --- | --- |
| `llm.default_provider` / `providers` | LLM 地址、账号可用模型与环境变量引用 |
| `embedding.provider` | `local` 使用本地模型；`api` 使用在线接口 |
| `embedding.local.model` | 默认 `BAAI/bge-small-zh-v1.5` |
| `audio.stt.provider` | `local` 或 `api` |
| `audio.stt.model_size` | 默认 `small`，更小模型通常更省资源 |
| `audio.device` | 默认输出设备，或指定设备序号/名称 |
| `audio.hotkeys` | 启停热键及开关 |
| `rag.persist_dir` | 相对路径按 backend 根目录解析 |

首次启动保持允许联网，下载 Whisper 与 embedding 模型。模型缓存齐全后可设置 `$env:HF_HUB_OFFLINE="1"`；只有本地模型推理可离线，LLM 云端回答仍需要网络。模型缓存通常位于用户的 Hugging Face 缓存目录，可通过 HF_HOME 调整。

## 4. 启动

安装完成后，在根目录双击 `start.cmd` 或运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

脚本优先使用项目 `.venv` 中的 Python，否则使用 PATH 中的 Python；使用 PATH 中的 npm。默认启动后端 8000、前端 5173 并打开实时页面。停止用 `stop.cmd`。

手动启动（两个终端）：

```powershell
# 终端一，从仓库根目录开始
cd backend
..\.venv\Scripts\python.exe -m uvicorn interview_agent.main:app --host 127.0.0.1 --port 8000
```

```powershell
# 终端二，从仓库根目录开始
cd frontend
npm run dev
```

手动启动建议固定工作目录为 `backend`，使上传目录和日志位置一致。空白部署须创建 `backend/data/uploads`。API 文档为 http://127.0.0.1:8000/docs ，前端为 http://127.0.0.1:5173 。

## 5. 验证

```powershell
Invoke-RestMethod http://127.0.0.1:8000/
Invoke-RestMethod http://127.0.0.1:8000/api/audio/diagnostics
Invoke-RestMethod http://127.0.0.1:8000/api/audio/devices
.\.venv\Scripts\python.exe -m pytest backend/tests/test_qa_parser.py -q
cd frontend
npm run build
```

导入一小段自有资料，先验证文字问答，再在实时页选择实际播放声音的输出设备，录制短问题。需要运行在线或音频端到端测试时，查看相应测试脚本的环境要求；它们可能使用真实设备、下载模型或调用付费接口。

## 6. 构建部署与远程使用

`npm run build` 生成 `frontend/dist/`。生产环境需由静态服务器托管，并把同域 `/api/` 反向代理到后端 8000；`/api/audio/ws` 需要 WebSocket Upgrade，流式问答需要关闭代理缓冲。Vite 的开发代理不会写入构建产物。按前端实际域名调整后端 CORS。

后端应运行在要采集声音的 Windows 电脑上。多人或远程部署前需补充认证、HTTPS 和访问控制；系统热键与采音应运行在有桌面会话的环境。单独将静态前端放到 GitHub Pages 不能提供后端与本机音频能力。

## 7. 备份、升级和排错

- 备份 `backend/config/.env`、`backend/data/` 及需要保留的源资料；这些文件被 Git 忽略。
- 更新前停止服务，执行 `git pull --ff-only`，重新安装后端依赖和运行 `npm ci`、`npm run build`，再启动。
- 切换 embedding 提供商或模型后，先备份向量库，再运行 `.\.venv\Scripts\python.exe backend/scripts/reembed.py` 重建索引。
- 下载模型失败：检查模型站点网络访问；首次启动不要设置离线模式。
- 找不到 `sentence_transformers`：确认安装了 `audio` 额外依赖或单独安装该包，并确认启动使用同一个 Python 环境。
- 上传文件失败：确认 `backend/data/uploads` 存在且可写，并从 `backend` 启动。
- 音频为空：确认会议软件实际输出设备与页面选择一致；系统声音来自后端电脑。
- 401 或模型错误：检查密钥和账号支持的模型名称。
- 一键启动日志在 `%TEMP%/ia_srv.err.log` 与 `%TEMP%/ia_web.err.log`；应用日志默认在启动工作目录的 `data/logs/`。
