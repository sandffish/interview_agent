export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
}

export interface ChatSession {
  id: string
  turn_count: number
  provider: string
}

export interface RAGItem {
  id: string
  content: string
  metadata: Record<string, unknown>
}

export interface RAGListResponse {
  items: RAGItem[]
  total: number
  page: number
  size: number
  pages: number
}

export interface RAGStats {
  total_chunks: number
  by_source: Record<string, number>
  by_type: Record<string, number>
}

export interface ImportResult {
  file_path: string
  conversations_found: number
  summaries_stored: number
  errors: string[]
  success: boolean
}

/* ------------------------------------------------------------------ */
/* Audio / live interview                                              */
/* ------------------------------------------------------------------ */

export type AudioMode = 'auto' | 'manual'

export type AudioStatus =
  | 'idle'
  | 'listening'
  | 'recording'
  | 'transcribing'
  | 'thinking'

export type AudioEventType =
  | 'status'
  | 'audio_level'
  | 'transcript'
  | 'question_detected'
  | 'answer_chunk'
  | 'answer_done'
  | 'info'
  | 'error'
  | 'pong'

export interface AudioMessage {
  type: AudioEventType
  data: unknown
}

export interface DeviceInfo {
  index: number
  name: string
  channels?: number
  sample_rate?: number
  is_default?: boolean
}

export interface AudioLevelData {
  rms: number
  speech: boolean
  probability?: number
  buffered_ms?: number
  mode?: AudioMode
}

export interface TranscriptData {
  text: string
  duration?: number
  source?: string
}

export interface QuestionData {
  question: string
  skipped?: boolean
  fallback?: boolean
  latency_ms?: number
}

export interface AnswerDoneData {
  question: string
  answer: string
  skipped?: boolean
  total_ms?: number
}

export interface InfoData {
  message?: string
  device?: DeviceInfo | number | string | null
}

export interface TranscriptEntry {
  text: string
  timestamp: string
  duration?: number
  source?: string
}

export interface QARecord {
  id: string
  question: string
  answer: string
  timestamp: string
  latencyMs?: number
  totalMs?: number
}
