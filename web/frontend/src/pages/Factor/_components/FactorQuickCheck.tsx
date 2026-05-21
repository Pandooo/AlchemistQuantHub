import React, { useState, useEffect } from 'react';
import { Spin } from 'antd';
import { apiFetch } from '../../../api/client';
import FrameworkViewer from '../../../components/tree/FrameworkViewer';

interface Props {
  factor: { code: string; name: string; style: string };
}

const FactorQuickCheck: React.FC<Props> = ({ factor }) => {
  const [frameworkId, setFrameworkId] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<{ factor_test_framework_id: string }>('/factor/test-config')
      .then((cfg) => setFrameworkId(cfg.factor_test_framework_id))
      .catch(() => {
        fetch('/.data/web_cache/factor_test_config.json')
          .then((r) => r.json())
          .then((cfg) => setFrameworkId(cfg.factor_test_framework_id))
          .catch(() => {});
      });
  }, []);

  if (!frameworkId) {
    return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;
  }

  return (
    <FrameworkViewer
      frameworkId={frameworkId}
      overrides={{ ctrl_factor: factor.name }}
    />
  );
};

export default FactorQuickCheck;
