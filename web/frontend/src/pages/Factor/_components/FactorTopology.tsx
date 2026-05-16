import React, { useMemo, useRef, useEffect, useCallback, useState } from 'react';
import { Typography, Tag, Spin } from 'antd';
import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '../../../api/client';
import { useThemeStore } from '../../../stores/themeStore';

const { Text } = Typography;

interface Props {
  factorCode: string;
  factorName: string;
}

interface TopoNode {
  id: string;
  label: string;
  type: 'factor' | 'matrix';
  x: number;
  y: number;
  vx: number;
  vy: number;
}

interface TopoEdge {
  source: string;
  target: string;
}

const NODE_COLORS: Record<string, string> = {
  factor: '#2563eb',
  matrix: '#059669',
};

function buildTopology(
  factorCode: string,
  matrices: string[],
  allFactors: { factor_code: string; matrices: string[] }[],
): { nodes: TopoNode[]; edges: TopoEdge[] } {
  const nodes: TopoNode[] = [];
  const edges: TopoEdge[] = [];
  const cx = 400, cy = 300;

  nodes.push({ id: factorCode, label: factorCode, type: 'factor', x: cx, y: cy, vx: 0, vy: 0 });

  // Matrix nodes
  matrices.forEach((m, i) => {
    const short = m.replace(/^(ricequant|gild)_cn_eq_stock_/, '');
    const angle = Math.PI + (i - (matrices.length - 1) / 2) * 0.6;
    nodes.push({ id: m, label: short, type: 'matrix', x: cx + Math.cos(angle) * 200, y: cy + Math.sin(angle) * 140, vx: 0, vy: 0 });
    edges.push({ source: m, target: factorCode });
  });

  // Sibling factors sharing matrices
  const siblings = allFactors.filter(
    (f) => f.factor_code !== factorCode && f.matrices.some((m) => matrices.includes(m)),
  );
  siblings.forEach((s, i) => {
    const angle = (i - (siblings.length - 1) / 2) * 0.45;
    nodes.push({ id: s.factor_code, label: s.factor_code, type: 'factor', x: cx + 220, y: cy + angle * 100, vx: 0, vy: 0 });
    s.matrices.filter((m) => matrices.includes(m)).forEach((m) => {
      edges.push({ source: m, target: s.factor_code });
    });
  });

  simpleForce(nodes, edges, 60);
  return { nodes, edges };
}

function simpleForce(nodes: TopoNode[], edges: TopoEdge[], iterations: number) {
  for (let iter = 0; iter < iterations; iter++) {
    const alpha = 0.3 * (1 - iter / iterations);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].x - nodes[i].x;
        const dy = nodes[j].y - nodes[i].y;
        const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const force = 6000 / (dist * dist) * alpha;
        const fx = (dx / dist) * force, fy = (dy / dist) * force;
        nodes[i].vx -= fx; nodes[i].vy -= fy;
        nodes[j].vx += fx; nodes[j].vy += fy;
      }
    }
    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;
      const dx = tgt.x - src.x, dy = tgt.y - src.y;
      const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
      const force = (dist - 150) * 0.006 * alpha;
      const fx = (dx / dist) * force, fy = (dy / dist) * force;
      src.vx += fx; src.vy += fy; tgt.vx -= fx; tgt.vy -= fy;
    }
    for (const n of nodes) {
      n.x += n.vx; n.y += n.vy; n.vx *= 0.75; n.vy *= 0.75;
    }
  }
  const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y);
  const offX = 400 - (Math.min(...xs) + Math.max(...xs)) / 2;
  const offY = 300 - (Math.min(...ys) + Math.max(...ys)) / 2;
  for (const n of nodes) { n.x += offX; n.y += offY; }
}

const FactorTopology: React.FC<Props> = ({ factorCode, factorName }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const theme = useThemeStore((s) => s.theme);
  const [viewport, setViewport] = useState({ scale: 1, ox: 0, oy: 0 });
  const dragRef = useRef<{ dragging: boolean; lastX: number; lastY: number }>({ dragging: false, lastX: 0, lastY: 0 });

  const { data: detailData, isLoading: detailLoading } = useQuery({
    queryKey: ['factor-detail', factorCode],
    queryFn: () => apiFetch<{ factor_code: string; matrices: { var: string; matrix: string }[] }>(`/factor/detail/${factorCode}`),
  });

  const { data: topoData } = useQuery({
    queryKey: ['factor-topology'],
    queryFn: () => apiFetch<{ factors: { factor_code: string; matrices: string[] }[] }>('/factor/topology'),
  });

  const matrices = useMemo(() => (detailData?.matrices || []).map((m) => m.matrix), [detailData]);
  const allFactors = topoData?.factors || [];

  const { nodes, edges } = useMemo(
    () => buildTopology(factorCode, matrices, allFactors),
    [factorCode, matrices, allFactors],
  );

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 10 || rect.height < 10) return;
    canvas.width = rect.width * dpr;
    canvas.height = rect.height * dpr;
    ctx.scale(dpr, dpr);

    const isDark = theme === 'dark' || theme === 'cyberpunk';
    const textColor = isDark ? '#e6e9ef' : '#122033';
    const lineColor = isDark ? 'rgba(148,163,184,0.25)' : 'rgba(148,163,184,0.4)';
    ctx.fillStyle = isDark ? (theme === 'cyberpunk' ? '#0a0810' : '#151b23') : '#ffffff';
    ctx.fillRect(0, 0, rect.width, rect.height);

    ctx.save();
    ctx.translate(viewport.ox + rect.width / 2, viewport.oy + rect.height / 2);
    ctx.scale(viewport.scale, viewport.scale);
    ctx.translate(-400, -300);

    // Edges
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 1.5 / viewport.scale;
    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;
      ctx.beginPath(); ctx.moveTo(src.x, src.y); ctx.lineTo(tgt.x, tgt.y); ctx.stroke();
    }

    // Nodes
    for (const n of nodes) {
      const r = n.type === 'factor' ? (n.id === factorCode ? 26 : 18) : 14;
      ctx.shadowColor = NODE_COLORS[n.type]; ctx.shadowBlur = n.id === factorCode ? 12 : 3;
      ctx.beginPath(); ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = NODE_COLORS[n.type]; ctx.fill();
      ctx.shadowBlur = 0;
      ctx.fillStyle = textColor;
      ctx.font = `${n.id === factorCode ? 'bold 12' : '10'}px -apple-system, sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      ctx.fillText(n.label, n.x, n.y + r + 4);
    }

    ctx.restore();

    // Legend
    ctx.font = '11px -apple-system, sans-serif';
    ctx.fillStyle = textColor;
    [{ color: '#2563eb', label: '因子', x: 16 }, { color: '#059669', label: 'Matrix', x: 72 }].forEach(({ color, label, x }) => {
      ctx.beginPath(); ctx.arc(x, rect.height - 20, 5, 0, Math.PI * 2); ctx.fillStyle = color; ctx.fill();
      ctx.fillStyle = textColor; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillText(label, x + 9, rect.height - 20);
    });

    ctx.fillStyle = isDark ? '#666' : '#999';
    ctx.textAlign = 'right';
    ctx.fillText(`${Math.round(viewport.scale * 100)}% · 滚轮缩放 · 拖拽平移`, rect.width - 12, rect.height - 20);
  }, [nodes, edges, theme, factorCode, viewport]);

  useEffect(() => { draw(); }, [draw]);
  useEffect(() => {
    const handleResize = () => draw();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [draw]);

  const handleWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    setViewport((v) => ({ ...v, scale: Math.max(0.3, Math.min(3, v.scale * (e.deltaY < 0 ? 1.1 : 0.9))) }));
  }, []);

  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    dragRef.current = { dragging: true, lastX: e.clientX, lastY: e.clientY };
  }, []);
  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!dragRef.current.dragging) return;
    const dx = e.clientX - dragRef.current.lastX, dy = e.clientY - dragRef.current.lastY;
    dragRef.current.lastX = e.clientX; dragRef.current.lastY = e.clientY;
    setViewport((v) => ({ ...v, ox: v.ox + dx, oy: v.oy + dy }));
  }, []);
  const handleMouseUp = useCallback(() => { dragRef.current.dragging = false; }, []);

  if (detailLoading) return <div style={{ display: 'flex', justifyContent: 'center', paddingTop: 80 }}><Spin /></div>;

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12, flexShrink: 0 }}>
        <Text strong style={{ fontSize: 14 }}>因子拓扑: {factorCode}</Text>
        <Tag color="blue">单因子</Tag>
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {matrices.length} matrix 依赖 · {nodes.filter((n) => n.type === 'factor').length - 1} 关联因子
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

export default FactorTopology;
