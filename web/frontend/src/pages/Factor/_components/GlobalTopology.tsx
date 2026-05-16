import React, { useMemo, useRef, useEffect, useCallback, useState } from 'react';
import { Typography, Tag, Select } from 'antd';
import { useThemeStore } from '../../../stores/themeStore';
import type { FactorMeta } from '../FactorWorkbench';

const { Text } = Typography;

interface Props {
  factors: FactorMeta[];
  selectedCode: string;
}

interface GNode {
  id: string;
  label: string;
  style: string;
  type: 'factor' | 'matrix';
  x: number;
  y: number;
  vx: number;
  vy: number;
}

interface GEdge {
  source: string;
  target: string;
  weight: number;
}

const STYLE_COLORS: Record<string, string> = {
  value: '#2563eb', momentum: '#d97706', volatility: '#dc2626', quality: '#059669',
  growth: '#7c3aed', liquidity: '#0891b2', profit: '#059669', sentiment: '#e11d48',
  size: '#3b82f6', reversal: '#ea580c', other: '#6b7280',
};

function buildGlobalTopology(factors: FactorMeta[], mode: string): { nodes: GNode[]; edges: GEdge[] } {
  const nodes: GNode[] = [];
  const edges: GEdge[] = [];
  const n = factors.length;
  if (n === 0) return { nodes, edges };
  const cx = 400, cy = 350, radius = Math.min(250, 30 * Math.sqrt(n));

  factors.forEach((f, i) => {
    const angle = (2 * Math.PI * i) / n - Math.PI / 2;
    nodes.push({
      id: f.factor_code, label: f.name || f.factor_code, style: f.style || 'other', type: 'factor',
      x: cx + Math.cos(angle) * radius, y: cy + Math.sin(angle) * radius, vx: 0, vy: 0,
    });
  });

  if (mode === 'dependency') {
    const allMats = new Set<string>();
    for (const f of factors) (f.matrices || []).forEach((m) => allMats.add(m));
    allMats.forEach((m) => {
      const short = m.replace(/^(ricequant|gild)_cn_eq_stock_/, '');
      nodes.push({ id: m, label: short, style: '', type: 'matrix', x: cx + (Math.random() - 0.5) * 80, y: cy + (Math.random() - 0.5) * 80, vx: 0, vy: 0 });
    });
    for (const f of factors) {
      for (const m of f.matrices || []) {
        edges.push({ source: m, target: f.factor_code, weight: 1 });
      }
    }
  } else {
    for (let i = 0; i < factors.length; i++) {
      for (let j = i + 1; j < factors.length; j++) {
        const mi = factors[i].matrices || [], mj = factors[j].matrices || [];
        const shared = mi.filter((m) => mj.includes(m)).length;
        if (shared > 0) edges.push({ source: factors[i].factor_code, target: factors[j].factor_code, weight: shared });
      }
    }
  }

  // Force layout
  for (let iter = 0; iter < 80; iter++) {
    const alpha = 0.35 * (1 - iter / 80);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].x - nodes[i].x, dy = nodes[j].y - nodes[i].y;
        const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const force = 5000 / (dist * dist) * alpha;
        const fx = (dx / dist) * force, fy = (dy / dist) * force;
        nodes[i].vx -= fx; nodes[i].vy -= fy; nodes[j].vx += fx; nodes[j].vy += fy;
      }
    }
    for (const e of edges) {
      const src = nodes.find((nd) => nd.id === e.source);
      const tgt = nodes.find((nd) => nd.id === e.target);
      if (!src || !tgt) continue;
      const dx = tgt.x - src.x, dy = tgt.y - src.y;
      const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
      const ideal = mode === 'dependency' ? 120 : 160;
      const force = (dist - ideal) * 0.006 * alpha;
      const fx = (dx / dist) * force, fy = (dy / dist) * force;
      src.vx += fx; src.vy += fy; tgt.vx -= fx; tgt.vy -= fy;
    }
    for (const nd of nodes) { nd.x += nd.vx; nd.y += nd.vy; nd.vx *= 0.7; nd.vy *= 0.7; }
  }

  const xs = nodes.map((nd) => nd.x), ys = nodes.map((nd) => nd.y);
  const offX = 400 - (Math.min(...xs) + Math.max(...xs)) / 2;
  const offY = 350 - (Math.min(...ys) + Math.max(...ys)) / 2;
  for (const nd of nodes) { nd.x += offX; nd.y += offY; }

  return { nodes, edges };
}

const GlobalTopology: React.FC<Props> = ({ factors, selectedCode }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const theme = useThemeStore((s) => s.theme);
  const [mode, setMode] = useState<string>('correlation');
  const [viewport, setViewport] = useState({ scale: 1, ox: 0, oy: 0 });
  const dragRef = useRef({ dragging: false, lastX: 0, lastY: 0 });

  const { nodes, edges } = useMemo(() => buildGlobalTopology(factors, mode), [factors, mode]);

  // Auto-fit on data change
  useEffect(() => {
    if (nodes.length === 0) return;
    const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y);
    const spanX = Math.max(...xs) - Math.min(...xs) + 100;
    const spanY = Math.max(...ys) - Math.min(...ys) + 100;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    const fitScale = Math.min(rect.width / spanX, rect.height / spanY, 1.5);
    setViewport({ scale: fitScale, ox: 0, oy: 0 });
  }, [nodes]);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    canvas.width = rect.width * dpr; canvas.height = rect.height * dpr;
    ctx.scale(dpr, dpr);

    const isDark = theme === 'dark' || theme === 'cyberpunk';
    const textColor = isDark ? '#e6e9ef' : '#122033';
    const lineColor = isDark ? 'rgba(148,163,184,0.2)' : 'rgba(148,163,184,0.35)';
    ctx.fillStyle = isDark ? (theme === 'cyberpunk' ? '#0a0810' : '#151b23') : '#ffffff';
    ctx.fillRect(0, 0, rect.width, rect.height);

    ctx.save();
    ctx.translate(viewport.ox + rect.width / 2, viewport.oy + rect.height / 2);
    ctx.scale(viewport.scale, viewport.scale);
    ctx.translate(-400, -350);

    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;
      ctx.strokeStyle = lineColor;
      ctx.lineWidth = Math.min(e.weight * 1.2, 3) / viewport.scale;
      ctx.beginPath(); ctx.moveTo(src.x, src.y); ctx.lineTo(tgt.x, tgt.y); ctx.stroke();
    }

    for (const n of nodes) {
      const isFactor = n.type === 'factor';
      const isSelected = n.id === selectedCode;
      const r = isFactor ? (isSelected ? 22 : 16) : 10;
      const color = isFactor ? (STYLE_COLORS[n.style] || '#666') : '#0891b2';

      if (isSelected) { ctx.shadowColor = color; ctx.shadowBlur = 14; }
      ctx.beginPath(); ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = color; ctx.fill();
      if (isSelected) { ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke(); }
      ctx.shadowBlur = 0;

      ctx.fillStyle = textColor;
      ctx.font = `${isFactor ? 'bold ' : ''}${isFactor ? 10 : 8}px -apple-system, sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.fillText(n.label, n.x, n.y + r + 2);
    }

    ctx.restore();

    // Legend
    ctx.font = '11px -apple-system, sans-serif';
    let lx = 12;
    const ly = rect.height - 18;
    for (const [style, color] of Object.entries(STYLE_COLORS)) {
      if (!factors.some((f) => f.style === style)) continue;
      ctx.beginPath(); ctx.arc(lx + 5, ly, 4, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
      ctx.fillStyle = textColor; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillText(style, lx + 12, ly);
      lx += ctx.measureText(style).width + 22;
    }

    ctx.fillStyle = isDark ? '#666' : '#999';
    ctx.textAlign = 'right';
    ctx.fillText(`${Math.round(viewport.scale * 100)}% · 滚轮缩放 · 拖拽平移`, rect.width - 12, ly);
  }, [nodes, edges, theme, selectedCode, viewport, factors]);

  useEffect(() => { draw(); }, [draw]);
  useEffect(() => {
    const h = () => draw();
    window.addEventListener('resize', h);
    return () => window.removeEventListener('resize', h);
  }, [draw]);

  const handleWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    setViewport((v) => ({ ...v, scale: Math.max(0.2, Math.min(4, v.scale * (e.deltaY < 0 ? 1.1 : 0.9))) }));
  }, []);
  const handleMouseDown = useCallback((e: React.MouseEvent) => { dragRef.current = { dragging: true, lastX: e.clientX, lastY: e.clientY }; }, []);
  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!dragRef.current.dragging) return;
    const dx = e.clientX - dragRef.current.lastX, dy = e.clientY - dragRef.current.lastY;
    dragRef.current.lastX = e.clientX; dragRef.current.lastY = e.clientY;
    setViewport((v) => ({ ...v, ox: v.ox + dx, oy: v.oy + dy }));
  }, []);
  const handleMouseUp = useCallback(() => { dragRef.current.dragging = false; }, []);

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
        <Text strong style={{ fontSize: 14 }}>全局因子拓扑</Text>
        <Tag color="purple">全局</Tag>
        <Select value={mode} onChange={setMode} size="small" style={{ width: 120 }} options={[
          { value: 'correlation', label: '关联视图' },
          { value: 'dependency', label: '依赖视图' },
        ]} />
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {factors.length} 因子 · {mode === 'correlation' ? '连线=共享 matrix' : '因子←matrix 依赖'}
        </Text>
      </div>
      <canvas
        ref={canvasRef}
        style={{ flex: 1, width: '100%', cursor: dragRef.current.dragging ? 'grabbing' : 'grab' }}
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
      />
    </div>
  );
};

export default GlobalTopology;
