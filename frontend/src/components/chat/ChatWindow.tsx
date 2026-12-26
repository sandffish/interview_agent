import React, { useState, useRef, useEffect } from 'react'
import { useChatStore } from '../../stores/chatStore'
import { api } from '../../api/client'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

const styles: Record<string, React.CSSProperties> = {
  container: { display: 'flex', flexDirection: 'column', height: '100%', flex: 1 },
  header: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
    padding: '12px 20px',
    borderBottom: '1px solid #e0e0e0',
    background: '#fff',
  },
  messages: { flex: 1, overflow: 'auto', padding: '20px', display: 'flex', flexDirection: 'column', gap: '12px' },
  userMsg: { alignSelf: 'flex-end', background: '#0f3460', color: '#fff', padding: '10px 16px', borderRadius: '12px 12px 4px 12px', maxWidth: '70%' },
  assistantMsg: { alignSelf: 'flex-start', background: '#f0f0f0', padding: '10px 16px', borderRadius: '12px 12px 12px 4px', maxWidth: '70%' },
  inputArea: { display: 'flex', gap: '8px', padding: '16px 20px', borderTop: '1px solid #e0e0e0', background: '#fff' },
  input: { flex: 1, padding: '10px 14px', border: '1px solid #ddd', borderRadius: '8px', fontSize: '14px', outline: 'none' },
  button: { padding: '10px 20px', background: '#0f3460', color: '#fff', border: 'none', borderRadius: '8px', cursor: 'pointer', fontSize: '14px' },
  select: { padding: '8px 12px', border: '1px solid #ddd', borderRadius: '6px', fontSize: '13px', cursor: 'pointer' },
  saveBtn: {
    padding: '6px 14px',
    background: '#4caf50',
    color: '#fff',
    border: 'none',
    borderRadius: '6px',
    cursor: 'pointer',
    fontSize: '13px',
    alignSelf: 'flex-start',
    marginTop: '4px',
  },
}

interface QAPair {
  question: string
  answer: string
  turn: number
}

export function ChatWindow() {
  const { messages, sessionId, isStreaming, streamingContent, providers, selectedProvider, addMessage, setSessionId, setIsStreaming, appendStreamingContent, setStreamingContent, setProviders, setSelectedProvider, reset } = useChatStore()
  const [input, setInput] = useState('')
  const [lastQA, setLastQA] = useState<QAPair | null>(null)
  const [savedTurns, setSavedTurns] = useState<Set<number>>(new Set())
  const [saving, setSaving] = useState(false)
  const messagesEndRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    api.getProviders().then(r => r.json()).then(d => setProviders(d.providers || []))
  }, [setProviders])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, streamingContent])

  const handleSave = async (qa: QAPair) => {
    if (savedTurns.has(qa.turn) || saving) return
    setSaving(true)
    try {
      const resp = await fetch('/api/chat/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: qa.question, answer: qa.answer }),
      })
      const data = await resp.json()
      if (data.saved) {
        setSavedTurns(prev => new Set(prev).add(qa.turn))
      }
    } catch (e) {
      console.error('Save failed:', e)
    } finally {
      setSaving(false)
    }
  }

  const handleSend = async () => {
    if (!input.trim() || isStreaming) return

    const currentQuestion = input
    const userMsg = { role: 'user' as const, content: currentQuestion }
    addMessage(userMsg)
    setInput('')
    setIsStreaming(true)
    setStreamingContent('')

    try {
      const resp = await api.chat(currentQuestion, sessionId || undefined, selectedProvider || undefined)
      const reader = resp.body?.getReader()
      const decoder = new TextDecoder()
      let fullContent = ''
      let lastTurn = 0

      if (reader) {
        while (true) {
          const { done, value } = await reader.read()
          if (done) break
          const text = decoder.decode(value, { stream: true })
          const lines = text.split('\n')
          for (const line of lines) {
            if (line.startsWith('data: ')) {
              try {
                const data = JSON.parse(line.slice(6))
                if (data.type === 'session') setSessionId(data.session_id)
                else if (data.type === 'chunk') { appendStreamingContent(data.content); fullContent += data.content }
                else if (data.type === 'done') {
                  lastTurn = data.turn
                  // Set the last QA pair for manual save
                  setLastQA({ question: data.question || currentQuestion, answer: data.answer || fullContent, turn: data.turn })
                }
                else if (data.type === 'error') { console.error(data.message) }
              } catch { /* skip */ }
            }
          }
        }
      }

      addMessage({ role: 'assistant', content: fullContent })
      setStreamingContent('')
    } catch (e) {
      addMessage({ role: 'assistant', content: `[Error] ${e}` })
    } finally {
      setIsStreaming(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div style={styles.container}>
      <div style={styles.header}>
        <div style={{ display: 'flex', gap: '12px', alignItems: 'center' }}>
          <select
            style={styles.select}
            value={selectedProvider || ''}
            onChange={(e) => setSelectedProvider(e.target.value || null)}
          >
            <option value="">默认 Provider</option>
            {providers.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
          {sessionId && <span style={{ fontSize: '12px', color: '#888' }}>Session: {sessionId.slice(0, 8)}...</span>}
        </div>
        <button style={{ ...styles.button, background: '#666' }} onClick={() => { reset(); setLastQA(null); }}>新会话</button>
      </div>

      <div style={styles.messages}>
        {messages.length === 0 && !streamingContent && (
          <div style={{ textAlign: 'center', color: '#999', marginTop: '40px' }}>
            发送消息开始对话，RAG 会自动检索相关历史上下文。
          </div>
        )}
        {messages.map((msg, i) => (
          <div key={i} style={msg.role === 'user' ? styles.userMsg : styles.assistantMsg}>
            {msg.role === 'assistant' ? (
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
            ) : (
              msg.content
            )}
          </div>
        ))}
        {isStreaming && streamingContent && (
          <div style={styles.assistantMsg}>
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{streamingContent}</ReactMarkdown>
          </div>
        )}
        {isStreaming && !streamingContent && (
          <div style={{ ...styles.assistantMsg, color: '#999' }}>思考中...</div>
        )}

        {/* Save button for last QA */}
        {!isStreaming && lastQA && !savedTurns.has(lastQA.turn) && (
          <button
            style={styles.saveBtn}
            onClick={() => handleSave(lastQA)}
            disabled={saving}
          >
            {saving ? '保存中...' : '💾 保存到知识库'}
          </button>
        )}
        {!isStreaming && lastQA && savedTurns.has(lastQA.turn) && (
          <span style={{ fontSize: '12px', color: '#4caf50', alignSelf: 'flex-start', marginTop: '4px' }}>
            ✅ 已保存
          </span>
        )}

        <div ref={messagesEndRef} />
      </div>

      <div style={styles.inputArea}>
        <input
          style={styles.input}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="输入消息... (Enter 发送, Shift+Enter 换行)"
          disabled={isStreaming}
        />
        <button style={styles.button} onClick={handleSend} disabled={isStreaming || !input.trim()}>
          发送
        </button>
      </div>
    </div>
  )
}
