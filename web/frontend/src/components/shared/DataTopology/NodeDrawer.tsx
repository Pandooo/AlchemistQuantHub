import React from 'react';
import { Drawer, Typography, Tag, Descriptions, Spin, Empty, Button, Space } from 'antd';
import {
  HddOutlined, TableOutlined, ExperimentOutlined,
  CheckCircleOutlined, WarningOutlined, CloseCircleOutlined,
  ExportOutlined, LineChartOutlined, SyncOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../../../api/client';
import DocPreview from '../DocPreview';
import type { Node } from '@xyflow/react';
import type { RawNodeData, MatrixNodeData, CacheNodeData } from './buildGraph';
import { SOURCE_LABELS, STYLE_COLORS, MATRIX_CLASS_LABELS, MATRIX_CLASS_COLORS } from './types';

const { Title, Text } = Typography;

interface Props {
  node: Node | null;
  onClose: () => void;
  onOpenPreview?: (node: Node) => void;
  previewActive?: boolean;
}

const PREVIEWABLE_KINDS = new Set(['raw_dataset', 'matrix', 'cache']);

const STATUS_TAG: Record<string, React.ReactNode> = {
  ok: <Tag icon={<CheckCircleOutlined />} color="success">正常</Tag>,
  stale: <Tag icon={<WarningOutlined />} color="warning">滞后</Tag>,
  missing: <Tag icon={<CloseCircleOutlined />} color="error">缺失</Tag>,
};

const RawSourcePanel: React.FC<{ data: RawNodeData }> = ({ data }) => {
  const raw = data.raw;
  return (
    <>
      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label="源标识">{data.source}</Descriptions.Item>
        <Descriptions.Item label="中文名">{SOURCE_LABELS[data.source] || '-'}</Descriptions.Item>
        <Descriptions.Item label="数据集数">{raw?.dataset_count}</Descriptions.Item>
        <Descriptions.Item label="最后更新">{raw?.mtime}</Descriptions.Item>
        <Descriptions.Item label="README">{raw?.has_readme ? '✓' : '-'}</Descriptions.Item>
        <Descriptions.Item label="FIELD_INDEX">{raw?.has_field_index ? '✓' : '-'}</Descriptions.Item>
      </Descriptions>
      {raw && raw.datasets.length > 0 && (
        <>
          <Title level={5} style={{ marginTop: 16 }}>数据集 ({raw.datasets.length})</Title>
          <div style={{ maxHeight: 320, overflow: 'auto', border: '1px solid var(--line)', borderRadius: 4, padding: 8 }}>
            {raw.datasets.map((ds) => (
              <div key={ds.name} style={{ padding: '4px 0', borderBottom: '1px dashed var(--line)' }}>
                <Text style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{ds.name}</Text>
                {ds.title && <Text type="secondary" style={{ fontSize: 11, marginLeft: 8 }}>{ds.title}</Text>}
                <div style={{ fontSize: 10, color: 'var(--muted)' }}>
                  {ds.file_count} 文件 · {ds.size_mb}M · {ds.mtime}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
};

const RawDatasetPanel: React.FC<{ data: RawNodeData }> = ({ data }) => {
  const ds = data.rawDataset;
  return (
    <Descriptions size="small" column={1} bordered>
      <Descriptions.Item label="数据集">{data.label}</Descriptions.Item>
      <Descriptions.Item label="所属源">{data.source}</Descriptions.Item>
      <Descriptions.Item label="标题">{ds?.title || '-'}</Descriptions.Item>
      <Descriptions.Item label="文件数">{ds?.file_count}</Descriptions.Item>
      <Descriptions.Item label="大小">{ds?.size_mb}M</Descriptions.Item>
      <Descriptions.Item label="最后更新">{ds?.mtime}</Descriptions.Item>
      <Descriptions.Item label="README">{ds?.has_readme ? '✓' : '-'}</Descriptions.Item>
    </Descriptions>
  );
};

interface MatrixDetail {
  name: string;
  rows: number;
  cols: number;
  size_mb: number;
  mtime: string;
  source: string;
  time_range: string;
  frequency: string;
  scope: string;
  raw_path: string;
  md_content: string;
  consumers: { factor_code: string; name: string; style: string }[];
}

const MatrixPanel: React.FC<{ data: MatrixNodeData }> = ({ data }) => {
  const navigate = useNavigate();
  const { data: detail, isLoading } = useQuery({
    queryKey: ['data-matrix-detail', data.label],
    queryFn: () => apiFetch<MatrixDetail>(`/data/matrix/${encodeURIComponent(data.label)}`),
  });

  const classColor = MATRIX_CLASS_COLORS[data.matrixClass] || '#0d9488';
  const classLabel = MATRIX_CLASS_LABELS[data.matrixClass] || data.matrixClass;

  return (
    <>
      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label="名称"><Text style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{data.label}</Text></Descriptions.Item>
        <Descriptions.Item label="类型">
          <Tag style={{ color: classColor, borderColor: classColor, background: 'transparent', margin: 0 }}>{classLabel}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="源"><Tag color="blue">{data.source}</Tag></Descriptions.Item>
        <Descriptions.Item label="行×列">{data.matrix.rows.toLocaleString()} × {data.matrix.cols.toLocaleString()}</Descriptions.Item>
        <Descriptions.Item label="频率">{data.frequency || '-'}</Descriptions.Item>
        <Descriptions.Item label="大小">{data.size_mb}M</Descriptions.Item>
        <Descriptions.Item label="时间范围">{data.matrix.time_range || '-'}</Descriptions.Item>
        <Descriptions.Item label="适用范围">{data.matrix.scope || '-'}</Descriptions.Item>
        <Descriptions.Item label="Raw 来源">
          {data.matrix.raw_path ? <Text style={{ fontSize: 11, fontFamily: 'var(--font-mono)' }}>{data.matrix.raw_path}</Text> : '-'}
        </Descriptions.Item>
        <Descriptions.Item label="最后更新">{data.mtime}</Descriptions.Item>
      </Descriptions>

      {isLoading ? <div style={{ textAlign: 'center', padding: 16 }}><Spin /></div> : (
        <>
          {detail?.consumers && detail.consumers.length > 0 && (
            <>
              <Title level={5} style={{ marginTop: 16 }}>下游因子 ({detail.consumers.length})</Title>
              <Space size={4} wrap>
                {detail.consumers.map((c) => (
                  <Tag key={c.factor_code} style={{ fontSize: 11, cursor: 'pointer' }}
                       onClick={() => navigate(`/factor/workbench?factor=${c.factor_code}`)}>
                    {c.factor_code} <ExportOutlined style={{ fontSize: 9 }} />
                  </Tag>
                ))}
              </Space>
            </>
          )}
          {detail?.md_content && (
            <>
              <Title level={5} style={{ marginTop: 16 }}>matrix.md</Title>
              <div style={{ maxHeight: 360, overflow: 'auto', border: '1px solid var(--line)', borderRadius: 4, padding: 8 }}>
                <DocPreview content={detail.md_content} kind="markdown" />
              </div>
            </>
          )}
        </>
      )}
    </>
  );
};

const CachePanel: React.FC<{ data: CacheNodeData }> = ({ data }) => {
  const navigate = useNavigate();
  const c = data.cache;
  return (
    <>
      <Descriptions size="small" column={1} bordered>
        <Descriptions.Item label="因子名">{c.factor_name}</Descriptions.Item>
        <Descriptions.Item label="因子代码">{c.factor_code}</Descriptions.Item>
        {c.display_name && <Descriptions.Item label="中文名">{c.display_name}</Descriptions.Item>}
        <Descriptions.Item label="风格">
          <Tag style={{ background: STYLE_COLORS[c.style], color: '#fff', border: 'none' }}>{c.style}</Tag>
        </Descriptions.Item>
        <Descriptions.Item label="状态">{STATUS_TAG[c.status]}</Descriptions.Item>
        <Descriptions.Item label="数据起止">{c.first_date} ~ {c.last_date}</Descriptions.Item>
        <Descriptions.Item label="滞后天数">{c.gap_days < 0 ? '-' : `${c.gap_days}d`}</Descriptions.Item>
        <Descriptions.Item label="形状">{c.shape}</Descriptions.Item>
        <Descriptions.Item label="文件数">{c.parquet_count}</Descriptions.Item>
        <Descriptions.Item label="总大小">{c.size_mb}M</Descriptions.Item>
        <Descriptions.Item label="来源">{c.origin || '-'}</Descriptions.Item>
      </Descriptions>

      {c.deps.length > 0 && (
        <>
          <Title level={5} style={{ marginTop: 16 }}>依赖 Matrix ({c.deps.length})</Title>
          <Space size={4} wrap>
            {c.deps.map((d) => (
              <Tag key={d} style={{ fontSize: 11 }}>{d}</Tag>
            ))}
          </Space>
        </>
      )}

      <div style={{ marginTop: 16 }}>
        <Button type="primary" size="small" icon={<ExportOutlined />}
                onClick={() => navigate(`/factor/workbench?factor=${c.factor_code}`)}>
          打开因子工作台
        </Button>
      </div>
    </>
  );
};

const TITLE_ICON: Record<string, React.ReactNode> = {
  raw_source: <HddOutlined />,
  raw_dataset: <HddOutlined />,
  matrix: <TableOutlined />,
  cache: <ExperimentOutlined />,
};

const NodeDrawer: React.FC<Props> = ({ node, onClose, onOpenPreview, previewActive }) => {
  const [updating, setUpdating] = React.useState(false);

  if (!node) {
    return <Drawer open={false} onClose={onClose} width={480} />;
  }

  const data = node.data as RawNodeData | MatrixNodeData | CacheNodeData;
  const kind = data.kind;
  const canPreview = PREVIEWABLE_KINDS.has(kind);
  const isMatrix = kind === 'matrix';

  const handleUpdate = async () => {
    setUpdating(true);
    try {
      await apiFetch('/data/matrix-update', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ matrix_name: data.label }),
      });
    } finally {
      setUpdating(false);
    }
  };

  const showActionBar = (canPreview && onOpenPreview) || isMatrix;

  return (
    <Drawer
      open
      onClose={onClose}
      width={480}
      title={
        <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {TITLE_ICON[kind]}
          <span>{data.label}</span>
        </span>
      }
      mask={false}
    >
      {/* 操作区 */}
      {showActionBar && (
        <div style={{
          marginBottom: 12, padding: '8px 10px',
          background: 'var(--bg-sidebar)', border: '1px solid var(--line)',
          borderRadius: 4, display: 'flex', alignItems: 'center', gap: 8,
        }}>
          <Text type="secondary" style={{ fontSize: 12 }}>操作:</Text>
          {canPreview && onOpenPreview && (
            <Button
              type={previewActive ? 'default' : 'primary'}
              size="small"
              icon={<LineChartOutlined />}
              onClick={() => onOpenPreview(node)}
            >
              {previewActive ? '刷新预览' : '数据预览'}
            </Button>
          )}
          {isMatrix && (
            <Button
              size="small"
              icon={<SyncOutlined spin={updating} />}
              loading={updating}
              onClick={handleUpdate}
            >
              数据更新
            </Button>
          )}
          {previewActive && (
            <Tag color="processing" style={{ fontSize: 10 }}>预览面板已展开</Tag>
          )}
        </div>
      )}

      {kind === 'raw_source' && <RawSourcePanel data={data as RawNodeData} />}
      {kind === 'raw_dataset' && <RawDatasetPanel data={data as RawNodeData} />}
      {kind === 'matrix' && <MatrixPanel data={data as MatrixNodeData} />}
      {kind === 'cache' && <CachePanel data={data as CacheNodeData} />}
      {!['raw_source', 'raw_dataset', 'matrix', 'cache'].includes(kind) && (
        <Empty description="未知节点类型" />
      )}
    </Drawer>
  );
};

export default NodeDrawer;
