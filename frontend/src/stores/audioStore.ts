import { create } from 'zustand'
import type {
  AnswerDoneData,
  AudioLevelData,
  AudioMode,
  AudioStatus,
  DeviceInfo,
  QARecord,
  QuestionData,
  TranscriptData,
  TranscriptEntry,
} from '../types'

const ACTIVE_STATUSES: AudioStatus[] = ['listening', 'recording', 'transcribing', 'thinking']

interface AudioStore {
  status: AudioStatus
  mode: AudioMode
  isActive: boolean
  isCapturing: boolean
  audioLevel: number
  speech: boolean
  bufferedMs: number
  deviceInfo: DeviceInfo | null
  currentQuestion: string
  currentQuestionSkipped: boolean
  currentQuestionFallback: boolean
  latencyMs: number | null
  currentAnswer: string
  transcripts: TranscriptEntry[]
  qaRecords: QARecord[]
  error: string | null
  info: string | null

  setStatus: (status: AudioStatus) => void
  setMode: (mode: AudioMode) => void
  setLevel: (level: AudioLevelData) => void
  setDeviceInfo: (device: DeviceInfo) => void
  addTranscript: (entry: TranscriptData) => void
  setQuestion: (data: QuestionData) => void
  appendAnswer: (chunk: string) => void
  finishAnswer: (data: AnswerDoneData) => void
  setError: (error: string | null) => void
  setInfo: (info: string | null) => void
  clear: () => void
}

export const useAudioStore = create<AudioStore>((set) => ({
  status: 'idle',
  mode: 'manual',
  isActive: false,
  isCapturing: false,
  audioLevel: 0,
  speech: false,
  bufferedMs: 0,
  deviceInfo: null,
  currentQuestion: '',
  currentQuestionSkipped: false,
  currentQuestionFallback: false,
  latencyMs: null,
  currentAnswer: '',
  transcripts: [],
  qaRecords: [],
  error: null,
  info: null,

  setStatus: (status) =>
    set({
      status,
      isActive: ACTIVE_STATUSES.includes(status),
      isCapturing: status === 'listening' || status === 'recording',
      ...(status === 'idle' ? { audioLevel: 0, speech: false, bufferedMs: 0 } : {}),
    }),

  setMode: (mode) => set({ mode }),

  setLevel: (level) =>
    set({
      audioLevel: typeof level?.rms === 'number' ? level.rms : 0,
      speech: Boolean(level?.speech),
      bufferedMs: level?.buffered_ms ?? 0,
    }),

  setDeviceInfo: (deviceInfo) => set({ deviceInfo }),

  addTranscript: (entry) =>
    set((s) => ({
      transcripts: [
        ...s.transcripts,
        {
          text: entry.text,
          duration: entry.duration,
          source: entry.source,
          timestamp: new Date().toLocaleTimeString(),
        },
      ].slice(-200),
    })),

  setQuestion: (data) =>
    set({
      currentQuestion: data.question || '',
      currentQuestionSkipped: Boolean(data.skipped),
      currentQuestionFallback: Boolean(data.fallback),
      latencyMs: typeof data.latency_ms === 'number' ? data.latency_ms : null,
      currentAnswer: '',
    }),

  appendAnswer: (chunk) => set((s) => ({ currentAnswer: s.currentAnswer + chunk })),

  finishAnswer: (data) =>
    set((s) => {
      const question = data.question || s.currentQuestion
      const answer = data.answer ?? s.currentAnswer
      const skipped = Boolean(data.skipped)
      const record: QARecord = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        question,
        answer,
        timestamp: new Date().toLocaleTimeString(),
        latencyMs: s.latencyMs ?? undefined,
        totalMs: data.total_ms,
      }
      return {
        currentQuestion: question,
        currentQuestionSkipped: skipped,
        currentAnswer: skipped ? '' : answer,
        qaRecords: skipped || !answer ? s.qaRecords : [...s.qaRecords, record],
      }
    }),

  setError: (error) => set({ error, ...(error ? { info: null } : {}) }),
  setInfo: (info) => set({ info, ...(info ? { error: null } : {}) }),

  clear: () =>
    set({
      transcripts: [],
      qaRecords: [],
      currentQuestion: '',
      currentQuestionSkipped: false,
      currentQuestionFallback: false,
      currentAnswer: '',
      latencyMs: null,
      error: null,
      info: null,
    }),
}))
