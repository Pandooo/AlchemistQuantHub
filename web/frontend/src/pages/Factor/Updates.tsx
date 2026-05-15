import React from 'react';
import { Typography, Tag, Table } from 'antd';
import { CheckCircleOutlined, WarningOutlined, SyncOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';

const { Title } = Typography;

interface FactorUpdateRecord {
  key: string;
  name: string;
  style: string;
  cacheStatus: 'ok' | 'stale' | 'missing';
  lastUpdate: string;
  coverage: string;
  missingDays: number;
}

const DEMO_DATA: FactorUpdateRecord[] = [
  { key: '1', name: 'ep_ttm', style: 'value', cacheStatus: 'ok', lastUpdate: '2026-05-14', coverage: '2015-01 ~ 2026-05', missingDays: 0 },
  { key: '2', name: 'bp_lf', style: 'value', cacheStatus: 'ok', lastUpdate: '2026-05-14', coverage: '2015-01 ~ 2026-05', missingDays: 0 },
  { key: '3', name: 'revs_20d', style: 'momentum', cacheStatus: 'stale', lastUpdate: '2026-05-10', coverage: '2015-01 ~ 2026-05', missingDays: 4 },
  { key: '4', name: 'vol_20d', style: 'volatility', cacheStatus: 'ok', lastUpdate: '2026-05-14', coverage: '2016-01 ~ 2026-05', missingDays: 0 },
  { key: '5', name: 'turn_20d', style: 'liquidity', cacheStatus: 'missing', lastUpdate: '-', coverage: '-', missingDays: -1 },
  { key: '6', name: 'roe_ttm', style: 'quality', cacheStatus: 'ok', lastUpdate: '2026-05-13', coverage: '2015-01 ~ 2026-05', missingDays: 1 },
  { key: '7', name: 'np_ttm_yoy', style: 'growth', cacheStatus: 'stale', lastUpdate: '2026-05-08', coverage: '2015-01 ~ 2026-05', missingDays: 6 },
];

const statusTag = (status: string) => {
  if (status === 'ok') return <Tag icon={<CheckCircleOutlined />} color="success">正常</Tag>;
  if (status === 'stale') return <Tag icon={<WarningOutlined />} color="warning">滞后</Tag>;
  return <Tag icon={<SyncOutlined />} color="error">缺失</Tag>;
};

const columns: ColumnsType<FactorUpdateRecord> = [
  {
    title: '因子',
    dataIndex: 'name',
    key: 'name',
    render: (name: string) => <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 500 }}>{name}</span>,
  },
  { title: '风格', dataIndex: 'style', key: 'style', render: (s: string) => <Tag>{s}</Tag> },
  { title: 'Cache 状态', dataIndex: 'cacheStatus', key: 'cacheStatus', render: statusTag },
  { title: '最后更新', dataIndex: 'lastUpdate', key: 'lastUpdate' },
  { title: '覆盖范围', dataIndex: 'coverage', key: 'coverage' },
  {
    title: '缺失天数',
    dataIndex: 'missingDays',
    key: 'missingDays',
    render: (d: number) => d < 0 ? '-' : d === 0 ? <span style={{ color: 'var(--success)' }}>0</span> : <span style={{ color: '#d97706' }}>{d}</span>,
    sorter: (a, b) => a.missingDays - b.missingDays,
  },
];

const Updates: React.FC = () => (
  <div style={{ padding: '16px 24px', overflow: 'auto', flex: 1 }}>
    <Title level={5} style={{ color: 'var(--text)', marginBottom: 16 }}>因子数据更新状态</Title>
    <Table
      columns={columns}
      dataSource={DEMO_DATA}
      pagination={false}
      size="small"
      style={{ background: 'var(--bg-panel)', borderRadius: 8 }}
    />
  </div>
);

export default Updates;
