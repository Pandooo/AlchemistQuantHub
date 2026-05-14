import { create } from 'zustand';
import type { ChatMessage } from '../types';

interface ChatState {
  messages: ChatMessage[];
  sending: boolean;
  addMessage: (msg: ChatMessage) => void;
  setSending: (v: boolean) => void;
  clearMessages: () => void;
}

export const useChatStore = create<ChatState>((set) => ({
  messages: [],
  sending: false,
  addMessage: (msg) => set((s) => ({ messages: [...s.messages, msg] })),
  setSending: (v) => set({ sending: v }),
  clearMessages: () => set({ messages: [] }),
}));
