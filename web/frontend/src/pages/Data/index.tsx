import React from 'react';
import { Routes, Route, useLocation, useNavigate, Navigate } from 'react-router-dom';
import { Menu } from 'antd';
import {
  ExperimentOutlined, FileTextOutlined, PartitionOutlined, TableOutlined,
  TagsOutlined,
} from '@ant-design/icons';
import DataView from './DataView';
import DataPanel from './DataPanel';
import DataReports from './DataReports';
import DataTrainingFeatures from './DataTrainingFeatures';
import DataProfessionalPhrases from './DataProfessionalPhrases';

const SIDEBAR_ITEMS = [
  { key: '/data/view', label: '视图', icon: <PartitionOutlined /> },
  { key: '/data/panel', label: '面板', icon: <TableOutlined /> },
  { key: '/data/reports', label: '报告回放', icon: <FileTextOutlined /> },
  { key: '/data/training-features', label: '训练特征', icon: <ExperimentOutlined /> },
  { key: '/data/professional-phrases', label: '专业短语', icon: <TagsOutlined /> },
];

const DataPage: React.FC = () => {
  const location = useLocation();
  const navigate = useNavigate();

  const selectedKey =
    SIDEBAR_ITEMS.find((it) => location.pathname.startsWith(it.key))?.key ?? '/data/view';

  return (
    <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
      <div
        style={{
          background: 'var(--bg-sidebar)',
          borderRight: '1px solid var(--line)',
        }}
      >
        <Menu
          mode="inline"
          inlineCollapsed
          selectedKeys={[selectedKey]}
          onClick={({ key }) => navigate(key as string)}
          items={SIDEBAR_ITEMS}
          style={{ height: '100%', borderRight: 0, background: 'transparent' }}
        />
      </div>

      <div style={{ flex: 1, overflow: 'hidden', display: 'flex', flexDirection: 'column', minHeight: 0 }}>
        <Routes>
          <Route index element={<Navigate to="view" replace />} />
          <Route path="view" element={<DataView />} />
          <Route path="panel" element={<DataPanel />} />
          <Route path="reports" element={<DataReports />} />
          <Route path="training-features" element={<DataTrainingFeatures />} />
          <Route path="professional-phrases" element={<DataProfessionalPhrases />} />
        </Routes>
      </div>
    </div>
  );
};

export default DataPage;
