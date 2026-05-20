import React from 'react';
import { Typography, Statistic, Card, Row, Col } from 'antd';
import {
  DatabaseOutlined, HddOutlined, CloudServerOutlined, SyncOutlined,
} from '@ant-design/icons';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';

const { Text } = Typography;

export interface DataOverview {
  matrix_count: number;
  raw_source_count: number;
  raw_total_datasets: number;
  cache_factor_count: number;
  cache_styles: Record<string, number>;
  pipeline_sources: string[];
}

interface Props {
  data?: DataOverview;
}

export const useOverviewQuery = () =>
  useQuery({
    queryKey: ['data-overview'],
    queryFn: () => apiFetch<DataOverview>('/data/overview'),
  });

const OverviewCards: React.FC<Props> = ({ data }) => {
  if (!data) return null;
  return (
    <Row gutter={16} style={{ marginBottom: 16 }}>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><DatabaseOutlined /> Matrix</span>}
            value={data.matrix_count}
            suffix="个"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><HddOutlined /> Raw 数据源</span>}
            value={data.raw_source_count}
            suffix={<Text type="secondary" style={{ fontSize: 12 }}> / {data.raw_total_datasets} 数据集</Text>}
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><SyncOutlined /> Cache 因子</span>}
            value={data.cache_factor_count}
            suffix="个"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
      <Col span={6}>
        <Card size="small" styles={{ body: { padding: '12px 16px' } }}>
          <Statistic
            title={<span><CloudServerOutlined /> Pipeline</span>}
            value={data.pipeline_sources?.length || 0}
            suffix="个源"
            valueStyle={{ fontSize: 24 }}
          />
        </Card>
      </Col>
    </Row>
  );
};

export default OverviewCards;
