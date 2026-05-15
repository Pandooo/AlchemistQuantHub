import { create } from 'zustand';
import type { ThemeName } from '../types';

const STORAGE_KEY = 'aqh-theme';
const MANUAL_KEY = 'aqh-theme-manual';
const THEME_ORDER: ThemeName[] = ['light', 'dark', 'cyberpunk'];

function systemPrefersDark(): boolean {
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function loadTheme(): ThemeName {
  const manual = localStorage.getItem(MANUAL_KEY);
  if (manual === 'true') {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && THEME_ORDER.includes(saved as ThemeName)) return saved as ThemeName;
  }
  return systemPrefersDark() ? 'dark' : 'light';
}

function applyTheme(theme: ThemeName) {
  if (theme === 'light') {
    document.documentElement.removeAttribute('data-theme');
  } else {
    document.documentElement.setAttribute('data-theme', theme);
  }
  localStorage.setItem(STORAGE_KEY, theme);
}

interface ThemeState {
  theme: ThemeName;
  setTheme: (t: ThemeName) => void;
  cycleTheme: () => void;
}

export const useThemeStore = create<ThemeState>((set, get) => {
  const initial = loadTheme();
  applyTheme(initial);

  return {
    theme: initial,
    setTheme: (t) => {
      applyTheme(t);
      set({ theme: t });
    },
    cycleTheme: () => {
      const cur = get().theme;
      const idx = THEME_ORDER.indexOf(cur);
      const next = THEME_ORDER[(idx + 1) % THEME_ORDER.length];
      localStorage.setItem(MANUAL_KEY, 'true');
      applyTheme(next);
      set({ theme: next });
    },
  };
});
