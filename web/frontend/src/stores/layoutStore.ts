import { create } from 'zustand';

interface LayoutState {
  leftCollapsed: boolean;
  rightCollapsed: boolean;
  chatOpen: boolean;
  toggleLeft: () => void;
  toggleRight: () => void;
  toggleChat: () => void;
  setChat: (open: boolean) => void;
}

export const useLayoutStore = create<LayoutState>((set) => ({
  leftCollapsed: false,
  rightCollapsed: true,
  chatOpen: false,
  toggleLeft: () => set((s) => ({ leftCollapsed: !s.leftCollapsed })),
  toggleRight: () => set((s) => ({ rightCollapsed: !s.rightCollapsed })),
  toggleChat: () => set((s) => ({ chatOpen: !s.chatOpen })),
  setChat: (open) => set({ chatOpen: open }),
}));
