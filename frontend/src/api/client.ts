const API_BASE = '/api'

export const api = {
  async chat(message: string, sessionId?: string, provider?: string): Promise<Response> {
    return fetch(`${API_BASE}/chat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, session_id: sessionId, provider }),
    })
  },

  async getSessions(): Promise<Response> {
    return fetch(`${API_BASE}/chat/sessions`)
  },

  async uploadFile(file: File): Promise<Response> {
    const formData = new FormData()
    formData.append('file', file)
    return fetch(`${API_BASE}/ingestion/upload`, {
      method: 'POST',
      body: formData,
    })
  },

  async importText(content: string, sourceName: string): Promise<Response> {
    return fetch(`${API_BASE}/ingestion/text`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content, source_name: sourceName }),
    })
  },

  async getRAGItems(page: number = 1, size: number = 20): Promise<Response> {
    return fetch(`${API_BASE}/rag/items?page=${page}&size=${size}`)
  },

  async searchRAG(keyword: string): Promise<Response> {
    return fetch(`${API_BASE}/rag/search?keyword=${encodeURIComponent(keyword)}`)
  },

  async deleteRAGItem(id: string): Promise<Response> {
    return fetch(`${API_BASE}/rag/items/${id}`, { method: 'DELETE' })
  },

  async getRAGStats(): Promise<Response> {
    return fetch(`${API_BASE}/rag/stats`)
  },

  async queryRAG(q: string, topK: number = 5): Promise<Response> {
    return fetch(`${API_BASE}/rag/query?q=${encodeURIComponent(q)}&top_k=${topK}`)
  },

  async getProviders(): Promise<Response> {
    return fetch(`${API_BASE}/rag/llm/providers`)
  },

  async getAudioDevices(): Promise<Response> {
    return fetch(`${API_BASE}/audio/devices`)
  },
}
