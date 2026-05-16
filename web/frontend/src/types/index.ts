export type ThemeName = 'light' | 'dark' | 'cyberpunk';

export type ProductType = 'chart' | 'factor' | 'strategy' | 'ppt' | 'report' | 'framework';

export interface ProductItem {
  id: string;
  type: ProductType;
  title: string;
  description?: string;
  author?: string;
  date?: string;
  coverUrl?: string;
  tags?: string[];
  factorSeries?: {
    icDates: string[];
    icValues: number[];
    navDates: string[];
    navValues: number[];
  };
  strategySeries?: {
    navDates: string[];
    navValues: number[];
    ddDates: string[];
    ddValues: number[];
  };
}

export interface Notification {
  id: string;
  level: 'info' | 'warning';
  message: string;
  timestamp: string;
  context?: Record<string, unknown>;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timestamp: string;
}

export interface SidebarItem {
  key: string;
  label: string;
  icon?: React.ReactNode;
  path?: string;
  children?: SidebarItem[];
}
