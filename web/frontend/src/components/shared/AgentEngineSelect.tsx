import React, { useMemo, useState } from 'react';
import { Select } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../api/client';

export type AgentEngine = 'claude' | 'codex';

interface AgentRuntimeEngine {
  value: AgentEngine;
  label: string;
  command: string;
}

interface AgentRuntimeConfig {
  default_engine: AgentEngine;
  engines: AgentRuntimeEngine[];
}

export function useAgentEngine() {
  const { data } = useQuery({
    queryKey: ['system-agent-runtime'],
    queryFn: () => apiFetch<AgentRuntimeConfig>('/system/agent-runtime'),
  });
  const [selected, setSelected] = useState<AgentEngine | undefined>(undefined);
  const engine = selected ?? data?.default_engine ?? 'codex';
  const options = useMemo(
    () => (data?.engines || [
      { value: 'codex' as const, label: 'Codex', command: 'codex exec' },
      { value: 'claude' as const, label: 'Claude', command: 'claude -p' },
    ]).map((item) => ({
      value: item.value,
      label: `${item.label} (${item.command})`,
    })),
    [data],
  );
  return { engine, setEngine: setSelected, options };
}

const AgentEngineSelect: React.FC<{
  value: AgentEngine;
  onChange: (value: AgentEngine) => void;
  options?: Array<{ value: AgentEngine; label: string }>;
  disabled?: boolean;
  width?: number;
}> = ({ value, onChange, options, disabled = false, width = 168 }) => (
  <Select
    size="middle"
    value={value}
    options={options ?? [
      { value: 'codex', label: 'Codex (codex exec)' },
      { value: 'claude', label: 'Claude (claude -p)' },
    ]}
    style={{ width }}
    disabled={disabled}
    onChange={onChange}
  />
);

export default AgentEngineSelect;
