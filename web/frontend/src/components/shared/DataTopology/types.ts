export type MatrixClass = 'raw_direct' | 'raw_state' | 'source_normalized' | 'factor' | 'temp_matrix';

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
  matrix_class: MatrixClass;
}

export interface CacheFactorItem {
  factor_name: string;
  style: string;
  factor_code: string;
  display_name: string;
  origin: string;
  research_project: string;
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

export const RESEARCH_PROJECT_LABELS: Record<string, string> = {
  fundamental_factor_recon: '基本面重构',
  rnn_multifreq_factor: 'RNN 多频因子',
  composite_csp: '复合截面动量',
  kuramoto_sync: 'Kuramoto 同步',
  abcm_alpha_beta_comining: 'ABCM Alpha-Beta',
  bf_behavioral_finance: '行为金融',
  legacy_single_factors_daily: '传统单因子',
  legacy_whf_factors_daily: '传统 WHF 因子',
  rq_factor_calmar_composite: 'Calmar 复合因子',
  _standalone: '独立因子',
};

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

export const MATRIX_CLASS_LABELS: Record<MatrixClass, string> = {
  raw_direct: '原始直转',
  raw_state: '状态还原',
  source_normalized: '源内规范化',
  factor: '因子衍生',
  temp_matrix: '临时 Matrix',
};

export const MATRIX_CLASS_COLORS: Record<MatrixClass, string> = {
  raw_direct: '#0d9488',
  raw_state: '#1f8f86',
  source_normalized: '#358a83',
  factor: '#4d8580',
  temp_matrix: '#66807d',
};

export const MATRIX_CLASS_ORDER: MatrixClass[] = [
  'raw_direct', 'raw_state', 'source_normalized', 'factor', 'temp_matrix',
];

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
