import React from 'react';
import { useParams } from 'react-router-dom';
import { Empty } from 'antd';
import FrameworkViewer from '../../components/tree/FrameworkViewer';

const FrameworkViewPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();

  if (!id) return <Empty description="缺少框架 ID" style={{ marginTop: 100 }} />;

  return (
    <div style={{ flex: 1, display: 'flex', overflow: 'hidden', background: 'var(--bg)' }}>
      <FrameworkViewer frameworkId={id} />
    </div>
  );
};

export default FrameworkViewPage;
