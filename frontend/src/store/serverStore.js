// src/store/serverStore.js: is the backend awake? Shown by components/layout/ServerStatus.jsx
import { create } from 'zustand';

export const useServerStore = create((set) => ({
  status: 'ok', // 'ok' | 'waking' | 'down'
  attempt: 0,   // goes up when the visitor presses Retry; failed requests then run again
  setStatus: (status) => set({ status }),
  retry: () => set((s) => ({ attempt: s.attempt + 1, status: 'waking' })),
}));
