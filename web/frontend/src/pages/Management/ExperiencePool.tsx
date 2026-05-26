import React, { useMemo, useState } from 'react';
import {
  Drawer, Empty, Input, Pagination, Select, Space, Spin, Tag, Typography,
} from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';
import DocPreview from '../../components/shared/DocPreview';

const { Title, Text } = Typography;

interface ExperienceEntry {
  rel: string;
  title: string;
  type: string;
  phase: string;
  tags: string[];
  factor: string;
  strategy: string;
  source: string;
  date: string;
  pipeline: string;
  domain: string;
  user: string;
}

interface EntriesResponse {
  items: ExperienceEntry[];
  total: number;
  warning?: string;
}

interface FiltersResponse {
  pipelines: string[];
  domains: string[];
  users: string[];
  types: string[];
  tags: string[];
}

interface EntryDetail {
  rel: string;
  content: string;
}

const PAGE_SIZE = 30;

const TYPE_COLOR: Record<string, string> = {
  失败经验: 'red',
  成功经验: 'green',
  理论经验: 'blue',
  方法经验: 'purple',
  方法论: 'cyan',
};

const PIPELINE_COLOR: Record<string, string> = {
  'auto-factor-replicate': 'blue',
  'auto-strategy-replicate': 'purple',
  'auto-quant-core': 'gold',
  shared: 'cyan',
};

const ExperiencePool: React.FC = () => {
  const [q, setQ] = useState('');
  const [pipeline, setPipeline] = useState<string>('');
  const [user, setUser] = useState<string>('');
  const [type, setType] = useState<string>('');
  const [page, setPage] = useState(1);
  const [selectedRel, setSelectedRel] = useState<string>('');

  const { data: filters } = useQuery({
    queryKey: ['exp-filters'],
    queryFn: () => apiFetch<FiltersResponse>('/experience/filters'),
  });

  const { data, isLoading } = useQuery({
    queryKey: ['exp-entries', q, pipeline, user, type],
    queryFn: () => {
      const p = new URLSearchParams();
      if (q) p.set('q', q);
      if (pipeline) p.set('pipeline', pipeline);
      if (user) p.set('user', user);
      if (type) p.set('type', type);
      const qs = p.toString();
      return apiFetch<EntriesResponse>(`/experience/entries${qs ? `?${qs}` : ''}`);
    },
  });

  const items = data?.items || [];
  const total = data?.total || 0;
  const pagedItems = useMemo(
    () => items.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE),
    [items, page],
  );

  const { data: detail, isFetching: detailLoading } = useQuery({
    queryKey: ['exp-entry', selectedRel],
    queryFn: () => apiFetch<EntryDetail>(`/experience/entry?rel=${encodeURIComponent(selectedRel)}`),
    enabled: !!selectedRel,
  });

  return (
    <div>
      <Title level={4} style={{ color: 'var(--text)', marginBottom: 16 }}>
        经验池 <Text type="secondary" style={{ fontSize: 13, fontWeight: 'normal' }}>· {total} 条</Text>
      </Title>

      <Space wrap style={{ marginBottom: 12 }}>
        <Input
          prefix={<SearchOutlined />}
          placeholder="搜索标题/标签/factor/strategy/正文..."
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }}
          style={{ width: 360 }}
          allowClear
        />
        <Select
          placeholder="pipeline"
          value={pipeline || undefined}
          onChange={(v) => { setPipeline(v || ''); setPage(1); }}
          allowClear
          style={{ width: 190 }}
          options={(filters?.pipelines || filters?.domains || []).map((p) => ({ value: p, label: p }))}
        />
        <Select
          placeholder="user"
          value={user || undefined}
          onChange={(v) => { setUser(v || ''); setPage(1); }}
          allowClear
          style={{ width: 120 }}
          options={(filters?.users || []).map((u) => ({ value: u, label: u }))}
        />
        <Select
          placeholder="type"
          value={type || undefined}
          onChange={(v) => { setType(v || ''); setPage(1); }}
          allowClear
          style={{ width: 140 }}
          options={(filters?.types || []).map((t) => ({ value: t, label: t }))}
        />
      </Space>

      {data?.warning && (
        <div style={{ marginBottom: 12, fontSize: 12, color: 'var(--muted)' }}>{data.warning}</div>
      )}

      {isLoading ? (
        <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}>
          <Spin />
        </div>
      ) : pagedItems.length === 0 ? (
        <Empty description="无匹配经验" />
      ) : (
        <>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
            {pagedItems.map((item) => {
              const active = selectedRel === item.rel;
              return (
                <div
                  key={item.rel}
                  onClick={() => setSelectedRel(item.rel)}
                  style={{
                    padding: '10px 12px',
                    borderBottom: '1px solid var(--line)',
                    cursor: 'pointer',
                    background: active ? 'var(--accent-soft)' : 'transparent',
                    borderRadius: 4,
                    transition: 'background 0.15s',
                  }}
                  onMouseEnter={(e) => {
                    if (!active) e.currentTarget.style.background = 'var(--surface-hover)';
                  }}
                  onMouseLeave={(e) => {
                    if (!active) e.currentTarget.style.background = 'transparent';
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                    <Text strong style={{ fontSize: 14 }}>{item.title}</Text>
                    {item.type && (
                      <Tag color={TYPE_COLOR[item.type] || 'default'} style={{ fontSize: 11, margin: 0 }}>
                        {item.type}
                      </Tag>
                    )}
                    {item.phase && (
                      <Tag style={{ fontSize: 10, margin: 0 }}>phase: {item.phase}</Tag>
                    )}
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                    {item.pipeline && (
                      <Tag color={PIPELINE_COLOR[item.pipeline] || 'default'} style={{ fontSize: 10, margin: 0 }}>
                        {item.pipeline}{item.user ? `/${item.user}` : ''}
                      </Tag>
                    )}
                    {(item.factor || item.strategy) && (
                      <Text code style={{ fontSize: 11 }}>
                        {item.factor || item.strategy}
                      </Text>
                    )}
                    {item.tags.slice(0, 6).map((t) => (
                      <Tag key={t} style={{ fontSize: 10, margin: 0 }}>{t}</Tag>
                    ))}
                    {item.tags.length > 6 && (
                      <Text type="secondary" style={{ fontSize: 10 }}>+{item.tags.length - 6}</Text>
                    )}
                    {item.date && (
                      <Text type="secondary" style={{ fontSize: 11, marginLeft: 'auto' }}>
                        {item.date}
                      </Text>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          {total > PAGE_SIZE && (
            <div style={{ display: 'flex', justifyContent: 'center', padding: '16px 0' }}>
              <Pagination
                current={page}
                total={total}
                pageSize={PAGE_SIZE}
                onChange={setPage}
                showSizeChanger={false}
                size="small"
              />
            </div>
          )}
        </>
      )}

      <Drawer
        title={
          <Space>
            <span>经验条目</span>
            <Text code style={{ fontSize: 11 }}>{selectedRel}</Text>
          </Space>
        }
        placement="right"
        width={780}
        open={!!selectedRel}
        onClose={() => setSelectedRel('')}
        styles={{ body: { padding: 16 } }}
      >
        {detailLoading ? (
          <div style={{ display: 'flex', justifyContent: 'center', padding: 60 }}>
            <Spin />
          </div>
        ) : detail ? (
          <DocPreview content={detail.content} kind="markdown" />
        ) : (
          <Empty description="无内容" />
        )}
      </Drawer>
    </div>
  );
};

export default ExperiencePool;
