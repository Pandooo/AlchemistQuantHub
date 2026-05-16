import React, { useState, useEffect, useMemo, useCallback, useRef } from "react";
import { Select, DatePicker, Input, TreeSelect, Spin } from "antd";
import type { DefaultOptionType } from "antd/es/select";
import dayjs from "dayjs";
import { apiSSE } from "../../api/client";

export interface Controller {
  id: string;
  label: string;
  form_type: string;
  options_code: string;
  default_value: unknown;
}

type Option = { label: string; value: string };
type TreeDataNode = { title: string; value: string; key?: string; selectable?: boolean; isLeaf?: boolean; children?: TreeDataNode[] };

export function detectDependencies(optionsCode: string, allCtrlIds: string[]): string[] {
  const pattern = /filters\[['"]([^'"]+)['"]\]|filters\.get\(\s*['"]([^'"]+)['"]/g;
  const deps = new Set<string>();
  let match;
  while ((match = pattern.exec(optionsCode)) !== null) {
    const dep = match[1] || match[2];
    if (allCtrlIds.includes(dep)) deps.add(dep);
  }
  return Array.from(deps);
}

function executeControllerSSE(code: string, filters: Record<string, unknown>, extra: Record<string, unknown> = {}): { promise: Promise<Record<string, unknown> | null>; abort: () => void } {
  let result: Record<string, unknown> | null = null;
  const ctrl = apiSSE("/execute/controller", { code, filters, extra }, (data) => {
    try {
      const parsed = JSON.parse(data);
      if (parsed.type === "result") result = parsed.data;
    } catch { /* ignore */ }
  });
  const promise = new Promise<Record<string, unknown> | null>((resolve) => {
    const check = setInterval(() => {
      if (result !== null) { clearInterval(check); resolve(result); }
    }, 50);
    setTimeout(() => { clearInterval(check); resolve(result); }, 30000);
  });
  return { promise, abort: () => ctrl.abort() };
}

interface Props {
  ctrl: Controller;
  value: unknown;
  onChange: (v: unknown) => void;
  filters?: Record<string, unknown>;
  deps?: string[];
  depsReady?: boolean;
  onReady?: () => void;
}

export function ControllerInput({ ctrl, value, onChange, filters = {}, deps = [], depsReady = true, onReady }: Props) {
  const val = String(value ?? ctrl.default_value ?? "");
  const [options, setOptions] = useState<Option[]>([]);
  const [treeData, setTreeData] = useState<TreeDataNode[]>([]);
  const [loading, setLoading] = useState(false);
  const [isLazy, setIsLazy] = useState(false);
  const [isTreeCheckable, setIsTreeCheckable] = useState(false);

  const isSelect = ctrl.form_type === "select" || ctrl.form_type === "multiSelect" || ctrl.form_type === "treeSelect";
  const needsExecution = ctrl.options_code.trim().length > 0 && isSelect;

  const depsKey = useMemo(
    () => JSON.stringify(deps.map((d) => filters[d] ?? null)),
    [deps, filters],
  );

  useEffect(() => {
    if (!needsExecution) { onReady?.(); return; }
    if (deps.length > 0 && !depsReady) return;

    setLoading(true);
    const { promise, abort } = executeControllerSSE(ctrl.options_code, filters);
    promise.then((r) => {
      if (!r) { setLoading(false); return; }
      if (ctrl.form_type === "treeSelect") {
        setTreeData((r.treeData ?? []) as TreeDataNode[]);
        setIsLazy(!!r.lazy);
        setIsTreeCheckable(!!r.treeCheckable);
      } else {
        setOptions((r.options ?? []) as Option[]);
      }
      if (r.default !== undefined && r.default !== null) {
        if (!value || (deps.length > 0 && depsReady)) onChange(r.default);
      }
      setLoading(false);
      onReady?.();
    });
    return () => abort();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ctrl.id, ctrl.options_code, depsKey, depsReady]);

  if (deps.length > 0 && !depsReady) {
    return (
      <div>
        <div style={{ fontSize: 11, fontWeight: 500, color: "var(--muted)", marginBottom: 4 }}>{ctrl.label}</div>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Spin size="small" /><span style={{ fontSize: 12, color: "var(--muted)" }}>等待依赖...</span>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div style={{ fontSize: 11, fontWeight: 500, color: "var(--muted)", marginBottom: 4 }}>{ctrl.label}</div>
      {ctrl.form_type === "treeSelect" ? (
        <TreeSelect
          style={{ width: "100%" }}
          size="small"
          value={isTreeCheckable ? (val ? val.split(",").filter(Boolean) : []) : (val || undefined)}
          onChange={(v) => onChange(isTreeCheckable && Array.isArray(v) ? v.join(",") : v)}
          treeData={treeData}
          treeCheckable={isTreeCheckable}
          showSearch
          placeholder={ctrl.label}
          loading={loading}
          allowClear
        />
      ) : ctrl.form_type === "select" ? (
        <Select
          style={{ width: "100%" }}
          size="small"
          value={val || undefined}
          onChange={(v) => onChange(v)}
          options={options}
          placeholder={ctrl.label}
          loading={loading}
        />
      ) : ctrl.form_type === "multiSelect" ? (
        <Select
          style={{ width: "100%" }}
          size="small"
          mode="multiple"
          value={val ? val.split(",") : []}
          onChange={(v: string[]) => onChange(v.join(","))}
          options={options}
          placeholder={ctrl.label}
          loading={loading}
        />
      ) : ctrl.form_type === "datePicker" ? (
        <DatePicker
          style={{ width: "100%" }}
          size="small"
          value={val ? dayjs(val) : null}
          onChange={(_date, dateString) => onChange(Array.isArray(dateString) ? dateString[0] : (dateString ?? ""))}
        />
      ) : ctrl.form_type === "dateRange" ? (
        <DatePicker.RangePicker
          style={{ width: "100%" }}
          size="small"
          value={Array.isArray(value) ? [value[0] ? dayjs(String(value[0])) : null, value[1] ? dayjs(String(value[1])) : null] : [null, null]}
          onChange={(_: unknown, dateStrings: [string, string]) => onChange(dateStrings)}
        />
      ) : (
        <Input size="small" value={val} onChange={(e) => onChange(e.target.value)} placeholder={ctrl.label} />
      )}
    </div>
  );
}

function insertChildren(nodes: TreeDataNode[], parentValue: string, children: TreeDataNode[]): TreeDataNode[] {
  return nodes.map((node) => {
    if (node.value === parentValue) return { ...node, children, isLeaf: children.length === 0 };
    if (node.children) return { ...node, children: insertChildren(node.children, parentValue, children) };
    return node;
  });
}
