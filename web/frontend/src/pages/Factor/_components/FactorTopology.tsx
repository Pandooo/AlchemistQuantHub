import React, { useMemo, useRef, useEffect, useCallback } from 'react';
import { Typography, Tag } from 'antd';
import { useThemeStore } from '../../../stores/themeStore';

const { Text } = Typography;

interface Props {
  factor: { code: string; name: string; style: string; path: string };
}

interface TopoNode {
  id: string;
  label: string;
  type: 'factor' | 'field' | 'operator' | 'strategy' | 'matrix';
  x: number;
  y: number;
  vx: number;
  vy: number;
}

interface TopoEdge {
  source: string;
  target: string;
  label?: string;
}

const FACTOR_DEPS: Record<string, { fields: string[]; operators: string[]; upstreams: string[]; downstreams: string[]; strategies: string[]; matrices: string[] }> = {
  ep_ttm: {
    fields: ['net_profit_ttm', 'total_market_cap'],
    operators: ['safe_divide'],
    upstreams: [],
    downstreams: ['composite_value'],
    strategies: ['multifactor_enhanced'],
    matrices: ['rq_cn_stock_fin_q_d_asset'],
  },
  bp_lf: {
    fields: ['book_value_lf', 'total_market_cap'],
    operators: ['safe_divide'],
    upstreams: [],
    downstreams: ['composite_value'],
    strategies: ['multifactor_enhanced'],
    matrices: ['rq_cn_stock_fin_q_d_asset'],
  },
  revs_20d: {
    fields: ['close'],
    operators: ['ts_pct_change'],
    upstreams: [],
    downstreams: ['momentum_composite', 'reversal_timing'],
    strategies: ['momentum_strategy'],
    matrices: ['rq_cn_stock_bar_d_price'],
  },
  vol_20d: {
    fields: ['close'],
    operators: ['rolling_std', 'ts_pct_change'],
    upstreams: [],
    downstreams: ['risk_composite'],
    strategies: [],
    matrices: ['rq_cn_stock_bar_d_price'],
  },
  roe_ttm: {
    fields: ['net_profit_ttm', 'equity_lf'],
    operators: ['safe_divide'],
    upstreams: [],
    downstreams: ['composite_quality'],
    strategies: ['quality_strategy'],
    matrices: ['rq_cn_stock_fin_q_d_asset'],
  },
  np_ttm_yoy: {
    fields: ['net_profit_ttm'],
    operators: ['ts_pct_change'],
    upstreams: [],
    downstreams: ['growth_composite'],
    strategies: [],
    matrices: ['rq_cn_stock_fin_q_d_asset'],
  },
};

const NODE_COLORS: Record<string, string> = {
  factor: '#2563eb',
  field: '#059669',
  operator: '#d97706',
  strategy: '#7c3aed',
  matrix: '#0891b2',
};

const NODE_RADII: Record<string, number> = {
  factor: 28,
  field: 18,
  operator: 16,
  strategy: 22,
  matrix: 20,
};

function buildTopology(factorCode: string): { nodes: TopoNode[]; edges: TopoEdge[] } {
  const deps = FACTOR_DEPS[factorCode] || { fields: ['close'], operators: [], upstreams: [], downstreams: [], strategies: [], matrices: ['rq_cn_stock_bar_d_price'] };
  const nodes: TopoNode[] = [];
  const edges: TopoEdge[] = [];
  const cx = 400, cy = 300;

  nodes.push({ id: factorCode, label: factorCode, type: 'factor', x: cx, y: cy, vx: 0, vy: 0 });

  // Fields — 左上
  deps.fields.forEach((f, i) => {
    const angle = Math.PI + (i - (deps.fields.length - 1) / 2) * 0.5;
    nodes.push({ id: `field_${f}`, label: f, type: 'field', x: cx + Math.cos(angle) * 180, y: cy + Math.sin(angle) * 120, vx: 0, vy: 0 });
    edges.push({ source: `field_${f}`, target: factorCode, label: 'depends' });
  });

  // Operators — 上方
  deps.operators.forEach((op, i) => {
    const angle = -Math.PI / 2 + (i - (deps.operators.length - 1) / 2) * 0.6;
    nodes.push({ id: `op_${op}`, label: op, type: 'operator', x: cx + Math.cos(angle) * 160, y: cy + Math.sin(angle) * 130, vx: 0, vy: 0 });
    edges.push({ source: `op_${op}`, target: factorCode, label: 'uses' });
  });

  // Matrices — 左下
  deps.matrices.forEach((m, i) => {
    const angle = Math.PI + 0.4 + i * 0.5;
    nodes.push({ id: `mx_${m}`, label: m.replace('rq_cn_stock_', ''), type: 'matrix', x: cx + Math.cos(angle) * 200, y: cy + Math.sin(angle) * 140, vx: 0, vy: 0 });
    deps.fields.forEach((f) => {
      edges.push({ source: `mx_${m}`, target: `field_${f}`, label: 'provides' });
    });
  });

  // Downstream factors — 右侧
  deps.downstreams.forEach((d, i) => {
    const angle = (i - (deps.downstreams.length - 1) / 2) * 0.5;
    nodes.push({ id: `ds_${d}`, label: d, type: 'factor', x: cx + 200, y: cy + angle * 100, vx: 0, vy: 0 });
    edges.push({ source: factorCode, target: `ds_${d}`, label: 'feeds' });
  });

  // Strategies — 右下
  deps.strategies.forEach((s, i) => {
    nodes.push({ id: `str_${s}`, label: s, type: 'strategy', x: cx + 220, y: cy + 120 + i * 60, vx: 0, vy: 0 });
    edges.push({ source: factorCode, target: `str_${s}`, label: 'used by' });
  });

  return { nodes, edges };
}

function simpleForce(nodes: TopoNode[], edges: TopoEdge[], iterations: number = 50) {
  const edgeMap = edges.map((e) => ({
    source: nodes.find((n) => n.id === e.source)!,
    target: nodes.find((n) => n.id === e.target)!,
  })).filter((e) => e.source && e.target);

  for (let iter = 0; iter < iterations; iter++) {
    const alpha = 0.3 * (1 - iter / iterations);

    // Repulsion
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].x - nodes[i].x;
        const dy = nodes[j].y - nodes[i].y;
        const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const force = 8000 / (dist * dist);
        const fx = (dx / dist) * force * alpha;
        const fy = (dy / dist) * force * alpha;
        nodes[i].vx -= fx;
        nodes[i].vy -= fy;
        nodes[j].vx += fx;
        nodes[j].vy += fy;
      }
    }

    // Attraction
    for (const e of edgeMap) {
      const dx = e.target.x - e.source.x;
      const dy = e.target.y - e.source.y;
      const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
      const force = (dist - 160) * 0.005 * alpha;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      e.source.vx += fx;
      e.source.vy += fy;
      e.target.vx -= fx;
      e.target.vy -= fy;
    }

    // Apply velocity
    for (const n of nodes) {
      n.x += n.vx;
      n.y += n.vy;
      n.vx *= 0.8;
      n.vy *= 0.8;
    }
  }

  // Center
  const minX = Math.min(...nodes.map((n) => n.x));
  const minY = Math.min(...nodes.map((n) => n.y));
  const maxX = Math.max(...nodes.map((n) => n.x));
  const maxY = Math.max(...nodes.map((n) => n.y));
  const offX = 400 - (minX + maxX) / 2;
  const offY = 300 - (minY + maxY) / 2;
  for (const n of nodes) { n.x += offX; n.y += offY; }
}

const FactorTopology: React.FC<Props> = ({ factor }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const theme = useThemeStore((s) => s.theme);

  const { nodes, edges } = useMemo(() => {
    const topo = buildTopology(factor.code);
    simpleForce(topo.nodes, topo.edges);
    return topo;
  }, [factor.code]);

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
    const bgColor = isDark ? (theme === 'cyberpunk' ? '#0a0810' : '#151b23') : '#ffffff';

    ctx.fillStyle = bgColor;
    ctx.fillRect(0, 0, rect.width, rect.height);

    const scaleX = rect.width / 800;
    const scaleY = rect.height / 600;
    const scale = Math.min(scaleX, scaleY, 1.2);
    const ox = (rect.width - 800 * scale) / 2;
    const oy = (rect.height - 600 * scale) / 2;

    const tx = (x: number) => ox + x * scale;
    const ty = (y: number) => oy + y * scale;

    // Edges
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 1.5;
    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;

      ctx.beginPath();
      ctx.moveTo(tx(src.x), ty(src.y));
      ctx.lineTo(tx(tgt.x), ty(tgt.y));
      ctx.stroke();

      // Arrow
      const angle = Math.atan2(ty(tgt.y) - ty(src.y), tx(tgt.x) - tx(src.x));
      const r = NODE_RADII[tgt.type] * scale;
      const ax = tx(tgt.x) - Math.cos(angle) * r;
      const ay = ty(tgt.y) - Math.sin(angle) * r;
      ctx.fillStyle = lineColor;
      ctx.beginPath();
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - Math.cos(angle - 0.3) * 8, ay - Math.sin(angle - 0.3) * 8);
      ctx.lineTo(ax - Math.cos(angle + 0.3) * 8, ay - Math.sin(angle + 0.3) * 8);
      ctx.closePath();
      ctx.fill();
    }

    // Nodes
    for (const n of nodes) {
      const r = NODE_RADII[n.type] * scale;
      const color = NODE_COLORS[n.type] || '#666';
      const x = tx(n.x);
      const y = ty(n.y);

      // Shadow
      ctx.shadowColor = color;
      ctx.shadowBlur = n.id === factor.code ? 12 : 4;

      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();

      ctx.shadowBlur = 0;

      // Label
      ctx.fillStyle = textColor;
      ctx.font = `${Math.max(9, 11 * scale)}px -apple-system, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(n.label, x, y + r + 4);
    }

    // Legend
    const legendY = rect.height - 30;
    const types = [
      { type: 'factor', label: '因子' },
      { type: 'field', label: '字段' },
      { type: 'operator', label: '算子' },
      { type: 'matrix', label: 'Matrix' },
      { type: 'strategy', label: '策略' },
    ];
    let lx = 16;
    ctx.font = '11px -apple-system, sans-serif';
    for (const t of types) {
      ctx.beginPath();
      ctx.arc(lx + 6, legendY, 5, 0, Math.PI * 2);
      ctx.fillStyle = NODE_COLORS[t.type];
      ctx.fill();
      ctx.fillStyle = textColor;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(t.label, lx + 14, legendY);
      lx += ctx.measureText(t.label).width + 28;
    }
  }, [nodes, edges, theme, factor.code]);

  useEffect(() => {
    draw();
    const handleResize = () => draw();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [draw]);

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12 }}>
        <Text strong style={{ fontSize: 14 }}>因子拓扑: {factor.code}</Text>
        <Tag color="blue">单因子视图</Tag>
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          数据依赖 → 因子 → 下游因子/策略
        </Text>
      </div>
      <canvas
        ref={canvasRef}
        style={{ flex: 1, width: '100%', cursor: 'default' }}
      />
    </div>
  );
};

export default FactorTopology;
