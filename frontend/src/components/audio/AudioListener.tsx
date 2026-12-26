import React, { useCallback, useEffect, useRef, useState } from 'react'
import { useAudioStore } from '../../stores/audioStore'
import type {
  AnswerDoneData,
  AudioLevelData,
  AudioMessage,
  AudioStatus,
  DeviceInfo,
  InfoData,
  QuestionData,
  TranscriptData,
} from '../../types'

const WS_PATH = '/api/audio/ws'

const STATUS_TEXT: Record<AudioStatus, string> = {
  idle: '待机',
  listening: '自动监听中',
  recording: '手动录制中',
  transcribing: '语音识别中…',
  thinking: '生成回答中…',
}

const STATUS_COLOR: Record<AudioStatus, string> = {
  idle: '#8a94a6',
  listening: '#2e7d32',
  recording: '#e53935',
  transcribing: '#ef6c00',
  thinking: '#1565c0',
}

function wsUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${proto}//${window.location.host}${WS_PATH}`
}

function devicePayload(value: string): number | string | null {
  if (!value) return null
  return /^\d+$/.test(value) ? Number(value) : value
}

async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

function latencyBadgeStyle(ms: number): React.CSSProperties {
  const color = ms <= 4000 ? '#2e7d32' : ms <= 8000 ? '#ef6c00' : '#c62828'
  return {
    fontSize: '12.5px',
    fontWeight: 700,
    padding: '3px 10px',
    borderRadius: '999px',
    color: '#fff',
    background: color,
    letterSpacing: '0.2px',
  }
}
const styles: Record<string, React.CSSProperties> = {
  container: { flex: 1, overflow: 'auto', padding: '18px 24px 40px', background: '#f5f6f8' },
  card: { background: '#fff', borderRadius: '10px', padding: '16px 18px', marginBottom: '14px', boxShadow: '0 1px 3px rgba(0,0,0,0.08)' },
  row: { display: 'flex', alignItems: 'center', gap: '12px', flexWrap: 'wrap' },
  badge: { fontSize: '12px', padding: '3px 10px', borderRadius: '999px', color: '#fff', fontWeight: 600 },
  button: { border: 'none', borderRadius: '8px', padding: '9px 16px', cursor: 'pointer', fontSize: '14px', fontWeight: 600 },
  bigButton: { width: '104px', height: '104px', borderRadius: '50%', border: 'none', cursor: 'pointer', fontSize: '38px', transition: 'all .2s' },
  select: { padding: '7px 10px', borderRadius: '6px', border: '1px solid #d5d9e0', fontSize: '13px', background: '#fff', maxWidth: '320px' },
  mono: { fontFamily: 'ui-monospace, SFMono-Regular, Consolas, monospace', fontSize: '13px' },
  question: { fontSize: '21px', fontWeight: 600, lineHeight: 1.5, color: '#10233f' },
  answer: { fontSize: '15px', lineHeight: 1.75, whiteSpace: 'pre-wrap', color: '#1f2d3d' },
  logBox: { background: '#0f1626', color: '#d7e0ee', borderRadius: '8px', padding: '12px', maxHeight: '220px', overflow: 'auto', fontSize: '12.5px', fontFamily: 'ui-monospace, Consolas, monospace' },
  qaItem: { borderLeft: '3px solid #1565c0', paddingLeft: '10px', marginBottom: '12px' },
  muted: { color: '#7a879b', fontSize: '12.5px' },
}

export function AudioListener() {
  const {
    status, mode, isActive, isCapturing, audioLevel, speech, bufferedMs,
    deviceInfo, currentQuestion, currentQuestionSkipped, currentQuestionFallback,
    latencyMs, currentAnswer, transcripts, qaRecords, error, info,
    setStatus, setMode, setLevel, setDeviceInfo, addTranscript, setQuestion,
    appendAnswer, finishAnswer, setError, setInfo, clear,
  } = useAudioStore()

  const wsRef = useRef<WebSocket | null>(null)
  const pendingRef = useRef<Record<string, unknown> | null>(null)
  const toggleRef = useRef<() => void>(() => {})
  const answerRef = useRef<HTMLDivElement | null>(null)

  const [connected, setConnected] = useState(false)
  const [devices, setDevices] = useState<DeviceInfo[]>([])
  const [selectedDevice, setSelectedDevice] = useState('')
  const [notice, setNotice] = useState('')
  const [manualText, setManualText] = useState('')

  /* ----------------------------- websocket ----------------------------- */

  const handleMessage = useCallback((raw: string) => {
    let msg: AudioMessage
    try {
      msg = JSON.parse(raw)
    } catch {
      return
    }
    const store = useAudioStore.getState()
    switch (msg.type) {
      case 'status': {
        const value = String(msg.data)
        if (value === 'connected') {
          setConnected(true)
          store.setStatus('idle')
        } else {
          store.setStatus(value as AudioStatus)
        }
        break
      }
      case 'audio_level':
        store.setLevel(msg.data as AudioLevelData)
        break
      case 'transcript':
        store.addTranscript(msg.data as TranscriptData)
        break
      case 'question_detected':
        store.setQuestion(msg.data as QuestionData)
        break
      case 'answer_chunk':
        store.appendAnswer(String(msg.data ?? ''))
        break
      case 'answer_done':
        store.finishAnswer(msg.data as AnswerDoneData)
        break
      case 'info': {
        const data = (msg.data ?? {}) as InfoData
        if (data.device && typeof data.device === 'object') store.setDeviceInfo(data.device as DeviceInfo)
        if (data.message) store.setInfo(data.message)
        break
      }
      case 'error':
        store.setError(String(msg.data))
        store.setStatus('idle')
        break
      default:
        break
    }
  }, [])

  const send = useCallback((payload: Record<string, unknown>) => {
    const ws = wsRef.current
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload))
      return true
    }
    pendingRef.current = payload
    return false
  }, [])

  const connect = useCallback(() => {
    const existing = wsRef.current
    if (existing && (existing.readyState === WebSocket.OPEN || existing.readyState === WebSocket.CONNECTING)) return
    const ws = new WebSocket(wsUrl())
    wsRef.current = ws
    ws.onopen = () => {
      setConnected(true)
      setError(null)
      // Keep the backend's idea of manual/auto in sync with the selected tab
      // (the global F2 hotkey uses the backend-side mode).
      ws.send(JSON.stringify({ action: 'set_mode', mode: useAudioStore.getState().mode }))
      const pending = pendingRef.current
      pendingRef.current = null
      if (pending) ws.send(JSON.stringify(pending))
    }
    ws.onmessage = (ev) => handleMessage(ev.data)
    ws.onerror = () => setError('WebSocket 连接失败，请确认后端已启动（127.0.0.1:8000）')
    ws.onclose = () => {
      setConnected(false)
      useAudioStore.getState().setStatus('idle')
    }
  }, [handleMessage, setError])

  /* ------------------------------- actions ------------------------------ */

  const toggle = useCallback(() => {
    const store = useAudioStore.getState()
    const active = ['listening', 'recording', 'transcribing', 'thinking'].includes(store.status)
    const payload = active
      ? { action: 'stop' }
      : store.mode === 'manual'
        ? { action: 'record_start', device: devicePayload(selectedDevice) }
        : { action: 'start', mode: 'auto', device: devicePayload(selectedDevice) }
    setNotice('')
    if (active) store.setStatus('idle')
    if (!send(payload)) connect()
  }, [selectedDevice, send, connect])

  toggleRef.current = toggle

  useEffect(() => {
    connect()
    fetch('/api/audio/devices')
      .then((r) => r.json())
      .then((d) => setDevices(d.devices || []))
      .catch(() => undefined)

    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null
      const typing = target && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
      if (e.key === 'F2' && !typing) {
        e.preventDefault()
        toggleRef.current()
      } else if (e.key === 'Escape' && !typing) {
        send({ action: 'stop' })
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
      wsRef.current?.close()
      wsRef.current = null
    }
  }, [connect, send])

  useEffect(() => {
    answerRef.current?.scrollTo({ top: answerRef.current.scrollHeight })
  }, [currentAnswer])

  const onDeviceChange = (value: string) => {
    setSelectedDevice(value)
    send({ action: 'set_device', device: devicePayload(value) })
  }

  const handleCopy = async (text: string) => {
    if (!text) return
    setNotice((await copyText(text)) ? '已复制到剪贴板' : '复制失败，请手动选择文本')
  }

  const submitManual = () => {
    const text = manualText.trim()
    if (!text) return
    if (!send({ action: 'process_text', text })) connect()
    setManualText('')
  }

  const activeColor = STATUS_COLOR[status]
  const bigActive = isCapturing

  return (
    <div style={styles.container}>
      {/* ---------------- control ---------------- */}
      <div style={styles.card}>
        <div style={{ display: 'flex', gap: '26px', alignItems: 'center', flexWrap: 'wrap' }}>
          <button
            style={{ ...styles.bigButton, background: bigActive ? activeColor : '#10233f', color: '#fff' }}
            onClick={toggle}
            title="F2 开始/停止 · Esc 停止"
          >
            {bigActive ? '⏹' : '🎙'}
          </button>

          <div style={{ flex: 1, minWidth: '280px' }}>
            <div style={{ ...styles.row, marginBottom: '10px' }}>
              <span style={{ ...styles.badge, background: activeColor }}>{STATUS_TEXT[status]}</span>
              <span style={styles.muted}>
                {connected ? '后端已连接' : '后端未连接'}
                {deviceInfo ? ` · 正在捕获「${deviceInfo.name}」` : ''}
              </span>
            </div>

            <div style={{ ...styles.row, marginBottom: '10px' }}>
              <div style={{ display: 'flex', border: '1px solid #d5d9e0', borderRadius: '8px', overflow: 'hidden' }}>
                {(['manual', 'auto'] as const).map((m) => (
                  <button
                    key={m}
                    style={{
                      ...styles.button,
                      borderRadius: 0,
                      background: mode === m ? '#10233f' : '#fff',
                      color: mode === m ? '#fff' : '#44506a',
                      padding: '8px 14px',
                    }}
                    disabled={isCapturing}
                    onClick={() => {
                      setMode(m)
                      send({ action: 'set_mode', mode: m })
                    }}
                  >
                    {m === 'manual' ? '手动录制（推荐）' : '自动监听'}
                  </button>
                ))}
              </div>

              <select
                style={styles.select}
                value={selectedDevice}
                disabled={isCapturing}
                onChange={(e) => onDeviceChange(e.target.value)}
              >
                <option value="">系统默认扬声器</option>
                {devices.map((d) => (
                  <option key={d.index} value={String(d.index)}>
                    {d.is_default ? '★ ' : ''}
                    {d.name}
                  </option>
                ))}
              </select>
            </div>

            <div style={{ ...styles.row, gap: '10px' }}>
              <div style={{ flex: 1, minWidth: '160px', height: '10px', background: '#e6eaf0', borderRadius: '6px', overflow: 'hidden' }}>
                <div
                  style={{
                    width: `${Math.round(Math.min(Math.max(audioLevel, 0), 1) * 100)}%`,
                    height: '100%',
                    background: speech ? '#43a047' : '#9aa7bb',
                    transition: 'width .12s linear',
                  }}
                />
              </div>
              <span style={styles.muted}>
                {isCapturing ? `已录 ${(bufferedMs / 1000).toFixed(1)}s${speech ? ' · 检测到人声' : ''}` : '空闲'}
              </span>
            </div>

            <div style={{ ...styles.muted, marginTop: '8px' }}>
              {mode === 'manual'
                ? '点击圆形按钮开始录制面试官的问题，再点一次停止并立即分析。F2 是全局快捷键，焦点在会议软件里也能用。'
                : '持续监听系统声音，自动判断一句话结束并分析。'}
            </div>
          </div>
        </div>
      </div>

      {/* ---------------- current question ---------------- */}
      <div style={{ ...styles.card, borderLeft: `4px solid ${currentQuestionSkipped ? '#b0bec5' : '#1565c0'}` }}>
        <div style={{ ...styles.row, justifyContent: 'space-between', marginBottom: '6px' }}>
          <div style={{ ...styles.row, gap: '8px' }}>
            <strong style={{ fontSize: '15px' }}>面试官的问题</strong>
            {latencyMs !== null && <span style={latencyBadgeStyle(latencyMs)}>⚡ 出题 {(latencyMs / 1000).toFixed(1)}s</span>}
            {currentQuestionFallback && <span style={{ ...styles.muted, color: '#ef6c00' }}>（直接使用转录原文）</span>}
          </div>
          <button
            style={{ ...styles.button, background: '#eef2f7', color: '#33415c', padding: '5px 12px', fontSize: '12.5px' }}
            onClick={() => handleCopy(currentQuestion)}
            disabled={!currentQuestion}
          >
            复制问题
          </button>
        </div>
        {currentQuestion ? (
          <div style={styles.question}>{currentQuestion}</div>
        ) : (
          <div style={styles.muted}>
            {status === 'transcribing' ? '正在识别录音…' : status === 'thinking' ? '正在理解问题…' : '开始监听/录制后，面试官的问题会显示在这里。'}
          </div>
        )}
        {currentQuestionSkipped && (
          <div style={{ ...styles.muted, marginTop: '6px' }}>这段内容不像是需要回答的问题，已跳过。</div>
        )}
      </div>

      {/* ---------------- answer ---------------- */}
      <div style={styles.card}>
        <div style={{ ...styles.row, justifyContent: 'space-between', marginBottom: '6px' }}>
          <strong style={{ fontSize: '15px' }}>回答</strong>
          <button
            style={{ ...styles.button, background: '#eef2f7', color: '#33415c', padding: '5px 12px', fontSize: '12.5px' }}
            onClick={() => handleCopy(currentAnswer)}
            disabled={!currentAnswer}
          >
            复制回答
          </button>
        </div>
        <div ref={answerRef} style={{ ...styles.answer, maxHeight: '280px', overflow: 'auto' }}>
          {currentAnswer || <span style={styles.muted}>{status === 'thinking' ? '生成中…' : '暂无回答'}</span>}
        </div>
      </div>

      {/* ---------------- manual input ---------------- */}
      <div style={styles.card}>
        <strong style={{ fontSize: '15px' }}>手动输入问题（可选）</strong>
        <div style={{ ...styles.row, marginTop: '8px' }}>
          <input
            style={{ ...styles.select, flex: 1, minWidth: '240px' }}
            value={manualText}
            placeholder="听不清时可以直接把面试官的问题打在这里"
            onChange={(e) => setManualText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') submitManual()
            }}
          />
          <button style={{ ...styles.button, background: '#10233f', color: '#fff' }} onClick={submitManual}>
            提问
          </button>
        </div>
      </div>

      {(error || info || notice) && (
        <div style={{ ...styles.card, borderLeft: `4px solid ${error ? '#e53935' : '#43a047'}` }}>
          {error && <div style={{ color: '#c62828' }}>⚠ {error}</div>}
          {info && <div style={{ color: '#2e7d32' }}>{info}</div>}
          {notice && <div style={styles.muted}>{notice}</div>}
        </div>
      )}

      {/* ---------------- transcript + history ---------------- */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '14px' }}>
        <div style={styles.card}>
          <div style={{ ...styles.row, justifyContent: 'space-between', marginBottom: '8px' }}>
            <strong style={{ fontSize: '15px' }}>转录记录（{transcripts.length}）</strong>
            <button style={{ ...styles.button, background: 'none', border: '1px solid #d5d9e0', color: '#44506a', padding: '4px 10px', fontSize: '12px' }} onClick={clear}>
              清空
            </button>
          </div>
          <div style={styles.logBox}>
            {transcripts.length === 0 && <div style={{ color: '#5c6b83' }}>转录内容会显示在这里…</div>}
            {transcripts.map((t, i) => (
              <div key={i} style={{ marginBottom: '5px' }}>
                <span style={{ color: '#6b7c96' }}>[{t.timestamp}]</span>
                {t.duration ? <span style={{ color: '#6b7c96' }}> {t.duration.toFixed(1)}s</span> : null} {t.text}
              </div>
            ))}
          </div>
        </div>

        <div style={styles.card}>
          <div style={{ ...styles.row, justifyContent: 'space-between', marginBottom: '8px' }}>
            <strong style={{ fontSize: '15px' }}>问答记录（{qaRecords.length}）</strong>
            {qaRecords.length > 0 && (
              <button
                style={{ ...styles.button, background: '#eef2f7', color: '#33415c', padding: '4px 10px', fontSize: '12px' }}
                onClick={() => handleCopy(qaRecords.map((q) => `Q: ${q.question}\nA: ${q.answer}`).join('\n\n'))}
              >
                复制全部
              </button>
            )}
          </div>
          {qaRecords.length === 0 && <div style={styles.muted}>识别到的问答会自动记录在这里。</div>}
          {[...qaRecords].reverse().map((qa) => (
            <div key={qa.id} style={styles.qaItem}>
              <div style={{ fontSize: '12px', color: '#7a879b', marginBottom: '2px' }}>
                {qa.timestamp}
                {qa.latencyMs ? ` · 问题识别 ${(qa.latencyMs / 1000).toFixed(1)}s` : ''}
                {qa.totalMs ? ` · 总耗时 ${(qa.totalMs / 1000).toFixed(1)}s` : ''}
              </div>
              <div style={{ fontWeight: 600, marginBottom: '4px' }}>❓ {qa.question}</div>
              <div style={{ fontSize: '13.5px', lineHeight: 1.6, whiteSpace: 'pre-wrap', color: '#33415c' }}>{qa.answer}</div>
            </div>
          ))}
        </div>
      </div>

      {!connected && (
        <div style={{ ...styles.muted, textAlign: 'center', marginTop: '6px' }}>
          未连接到后端 · 请先启动 uvicorn（127.0.0.1:8000）
        </div>
      )}
    </div>
  )
}
