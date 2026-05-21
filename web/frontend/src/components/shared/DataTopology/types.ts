export interface MatrixItem {
  name: string;
  source: string;
  rows: number;
  cols: number;
  size_mb: number;
  mtime: string;
  time_range: string;
  frequency: string;
  scope: string;
  raw_path: string;
  matrix_upstream: string[];
  has_md: boolean;
  update_time: string;
}

export interface CacheFactorItem {
  factor_name: string;
  style: string;
  factor_code: string;
  display_name: string;
  origin: string;
  status: 'ok' | 'stale' | 'missing';
  last_update: string;
  last_date: string;
  first_date: string;
  shape: string;
  gap_days: number;
  deps: string[];
  parquet_count: number;
  size_mb: number;
  /** 调用方虚拟注入的研究因子节点 (非真实 cache); 渲染走研究专用样式 */
  is_research?: boolean;
}

export interface RawDataset {
  name: string;
  file_count: number;
  size_mb: number;
  mtime: string;
  has_readme: boolean;
  title: string;
}

export interface RawSourceItem {
  source: string;
  dataset_count: number;
  has_readme: boolean;
  has_field_index: boolean;
  mtime: string;
  datasets: RawDataset[];
}

export const SOURCE_LABELS: Record<string, string> = {
  gild: '聚源 JYDB', ricequant: '米筐 RQData', ifind: '同花顺 iFinD',
  wind: 'Wind', mysteel: '钢联 Mysteel', gogoal: '朝阳永续',
  manual: '手动导入', internal: '自建计算', mkt: '市场数据', dq_reports: 'DQ 报告',
};

export const STYLE_COLORS: Record<string, string> = {
  value: '#2563eb',
  momentum: '#d97706',
  volatility: '#dc2626',
  quality: '#059669',
  growth: '#7c3aed',
  liquidity: '#0891b2',
  profit: '#10b981',
  sentiment: '#e11d48',
  size: '#3b82f6',
  reversal: '#ea580c',
  other: '#6b7280',
};
