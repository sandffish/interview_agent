import { create } from 'zustand'
import type { ChatMessage } from '../types'

interface ChatStore {
  messages: ChatMessage[]
  sessionId: string | null
  isStreaming: boolean
  streamingContent: string
  providers: string[]
  selectedProvider: string | null
  setMessages: (messages: ChatMessage[]) => void
  addMessage: (msg: ChatMessage) => void
  setSessionId: (id: string | null) => void
  setIsStreaming: (v: boolean) => void
  setStreamingContent: (c: string) => void
  appendStreamingContent: (c: string) => void
  setProviders: (p: string[]) => void
  setSelectedProvider: (p: string | null) => void
  reset: () => void
}

export const useChatStore = create<ChatStore>((set) => ({
  messages: [],
  sessionId: null,
  isStreaming: false,
  streamingContent: '',
  providers: [],
  selectedProvider: null,
  setMessages: (messages) => set({ messages }),
  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  setSessionId: (sessionId) => set({ sessionId }),
  setIsStreaming: (isStreaming) => set({ isStreaming }),
  setStreamingContent: (streamingContent) => set({ streamingContent }),
  appendStreamingContent: (c) => set((s) => ({ streamingContent: s.streamingContent + c })),
  setProviders: (providers) => set({ providers }),
  setSelectedProvider: (selectedProvider) => set({ selectedProvider }),
  reset: () => set({ messages: [], sessionId: null, isStreaming: false, streamingContent: '' }),
}))
