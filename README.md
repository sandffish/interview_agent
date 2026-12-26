# Interview Agent · 面试练习与知识问答助手

结合本地资料检索、流式问答和 Windows 系统音频转写的辅助工作台。后端使用 FastAPI，前端使用 React + Vite，知识库使用 ChromaDB。

## 功能

- 导入 Markdown、TXT、DOCX 或直接粘贴文本，解析知识文档与对话内容。
- 基于向量检索的 RAG 问答，支持知识条目查询、检索和删除。
- 对话会话管理和流式回答，支持多个兼容 OpenAI 的 LLM 提供商。
- Windows WASAPI loopback 捕获系统输出声音；手动截取或 VAD 自动分段。
- faster-whisper 本地语音识别，也可配置在线 STT。
- 实时界面先展示识别出的问题，再流式展示回答；支持 F2 全局录制热键和手动输入问题。
- 默认使用本地中文向量模型，支持切换在线 embedding，并提供重建向量脚本。

## 首次部署

完整功能建议使用 Windows、Python 3.11+、Node.js 20+；需要网络安装依赖和首次下载模型。

```powershell
git clone https://github.com/sandffish/interview_agent.git
cd interview_agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\backend[audio,dev]" silero-vad
Copy-Item backend/config/.env.example backend/config/.env
New-Item -ItemType Directory -Force backend/data/uploads | Out-Null
cd frontend
npm ci
cd ..
```

填写 `backend/config/.env`，并在 `backend/config/config.yaml` 中确认 LLM 模型名称、embedding 与语音设置。配置默认模型不保证对所有账号可用。然后执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

前端：http://127.0.0.1:5173/audio ，后端 API 文档：http://127.0.0.1:8000/docs 。停止服务可运行 `stop.cmd`。

详细的手动启动、首次模型下载、部署方式和故障排查见 [DEPLOY.md](DEPLOY.md)；录制操作见 [start.md](start.md)。

## 目录与数据

| 路径 | 内容 |
| --- | --- |
| `backend/src/interview_agent/` | API、RAG、导入、对话、音频处理 |
| `backend/config/config.yaml` | 提供商、模型、检索和音频配置 |
| `backend/config/.env.example` | 无真实密钥的环境变量模板 |
| `backend/tests/` | 解析、接口与音频相关测试 |
| `backend/scripts/reembed.py` | 切换向量模型后重建索引 |
| `frontend/src/` | 对话、导入与音频页面 |
| `start.ps1` / `stop.ps1` | Windows 本地启停脚本 |

密钥、历史录音、个人面试资料、数据库、日志和模型缓存不随仓库上传。知识库默认保存在 `backend/data/chromadb/`；空白安装需自行导入资料。

## 部署边界

系统音频由后端所在的 Windows 电脑采集。将后端放到云服务器不会采集访问者电脑的音频。当前项目没有用户登录与权限控制，默认按个人本机工具部署。仅在获得相关人员许可并符合场景规则时采集音频和使用辅助功能。
