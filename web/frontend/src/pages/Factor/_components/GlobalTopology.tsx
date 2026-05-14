import React, { useMemo, useRef, useEffect, useCallback } from 'react';
import { Typography, Tag, Select } from 'antd';
import { useThemeStore } from '../../../stores/themeStore';

const { Text } = Typography;

interface FactorMeta {
  code: string;
  name: string;
  style: string;
  path: string;
}

interface Props {
  factors: FactorMeta[];
  selectedFactor: FactorMeta;
}

interface GNode {
  id: string;
  label: string;
  style: string;
  type: 'factor' | 'field';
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

const FACTOR_FIELDS: Record<string, string[]> = {
  ep_ttm: ['net_profit_ttm', 'total_market_cap'],
  bp_lf: ['book_value_lf', 'total_market_cap'],
  revs_20d: ['close'],
  vol_20d: ['close'],
  roe_ttm: ['net_profit_ttm', 'equity_lf'],
  np_ttm_yoy: ['net_profit_ttm'],
  alpha_101: ['close', 'volume', 'open'],
  hf_reversal: ['close', 'volume'],
};

const STYLE_COLORS: Record<string, string> = {
  VALUE: '#2563eb',
  MOMENTUM: '#d97706',
  VOLATILITY: '#dc2626',
  QUALITY: '#059669',
  GROWTH: '#7c3aed',
  LIQUIDITY: '#0891b2',
};

function buildGlobalTopology(factors: FactorMeta[], mode: string): { nodes: GNode[]; edges: GEdge[] } {
  const nodes: GNode[] = [];
  const edges: GEdge[] = [];

  // Factor nodes — arranged in a circle
  const n = factors.length;
  const cx = 400, cy = 320, radius = 200;
  factors.forEach((f, i) => {
    const angle = (2 * Math.PI * i) / n - Math.PI / 2;
    nodes.push({
      id: f.code, label: f.code, style: f.style, type: 'factor',
      x: cx + Math.cos(angle) * radius,
      y: cy + Math.sin(angle) * radius,
      vx: 0, vy: 0,
    });
  });

  if (mode === 'dependency') {
    // Shared field nodes + factor-field edges
    const allFields = new Set<string>();
    for (const f of factors) {
      const fields = FACTOR_FIELDS[f.code] || [];
      fields.forEach((fl) => allFields.add(fl));
    }

    allFields.forEach((field) => {
      nodes.push({
        id: `f_${field}`, label: field, style: '', type: 'field',
        x: cx + (Math.random() - 0.5) * 100,
        y: cy + (Math.random() - 0.5) * 100,
        vx: 0, vy: 0,
      });
    });

    for (const f of factors) {
      const fields = FACTOR_FIELDS[f.code] || [];
      for (const fl of fields) {
        edges.push({ source: `f_${fl}`, target: f.code, weight: 1 });
      }
    }
  } else {
    // Correlation mode: connect factors sharing data fields
    for (let i = 0; i < factors.length; i++) {
      for (let j = i + 1; j < factors.length; j++) {
        const fi = FACTOR_FIELDS[factors[i].code] || [];
        const fj = FACTOR_FIELDS[factors[j].code] || [];
        const shared = fi.filter((f) => fj.includes(f)).length;
        if (shared > 0) {
          edges.push({ source: factors[i].code, target: factors[j].code, weight: shared });
        }
      }
    }
  }

  // Simple force layout
  for (let iter = 0; iter < 60; iter++) {
    const alpha = 0.4 * (1 - iter / 60);
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = nodes[j].x - nodes[i].x;
        const dy = nodes[j].y - nodes[i].y;
        const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
        const force = 6000 / (dist * dist);
        const fx = (dx / dist) * force * alpha;
        const fy = (dy / dist) * force * alpha;
        nodes[i].vx -= fx; nodes[i].vy -= fy;
        nodes[j].vx += fx; nodes[j].vy += fy;
      }
    }
    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;
      const dx = tgt.x - src.x;
      const dy = tgt.y - src.y;
      const dist = Math.max(Math.sqrt(dx * dx + dy * dy), 1);
      const ideal = mode === 'dependency' ? 140 : 180;
      const force = (dist - ideal) * 0.008 * alpha;
      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      src.vx += fx; src.vy += fy;
      tgt.vx -= fx; tgt.vy -= fy;
    }
    for (const n of nodes) {
      n.x += n.vx; n.y += n.vy;
      n.vx *= 0.75; n.vy *= 0.75;
    }
  }

  // Center
  const xs = nodes.map((n) => n.x), ys = nodes.map((n) => n.y);
  const offX = 400 - (Math.min(...xs) + Math.max(...xs)) / 2;
  const offY = 320 - (Math.min(...ys) + Math.max(...ys)) / 2;
  for (const n of nodes) { n.x += offX; n.y += offY; }

  return { nodes, edges };
}

const GlobalTopology: React.FC<Props> = ({ factors, selectedFactor }) => {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const theme = useThemeStore((s) => s.theme);
  const [mode, setMode] = React.useState<string>('correlation');

  const { nodes, edges } = useMemo(
    () => buildGlobalTopology(factors, mode),
    [factors, mode],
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
    const lineColor = isDark ? 'rgba(148,163,184,0.2)' : 'rgba(148,163,184,0.35)';
    const bgColor = isDark ? (theme === 'cyberpunk' ? '#0a0810' : '#151b23') : '#ffffff';

    ctx.fillStyle = bgColor;
    ctx.fillRect(0, 0, rect.width, rect.height);

    const scaleX = rect.width / 800;
    const scaleY = rect.height / 640;
    const scale = Math.min(scaleX, scaleY, 1.3);
    const ox = (rect.width - 800 * scale) / 2;
    const oy = (rect.height - 640 * scale) / 2;
    const tx = (x: number) => ox + x * scale;
    const ty = (y: number) => oy + y * scale;

    // Edges
    for (const e of edges) {
      const src = nodes.find((n) => n.id === e.source);
      const tgt = nodes.find((n) => n.id === e.target);
      if (!src || !tgt) continue;

      ctx.strokeStyle = lineColor;
      ctx.lineWidth = Math.min(e.weight * 1.5, 4);
      ctx.beginPath();
      ctx.moveTo(tx(src.x), ty(src.y));
      ctx.lineTo(tx(tgt.x), ty(tgt.y));
      ctx.stroke();
    }

    // Nodes
    for (const n of nodes) {
      const x = tx(n.x), y = ty(n.y);
      const isSelected = n.id === selectedFactor.code;
      const isFactor = n.type === 'factor';
      const r = (isFactor ? (isSelected ? 26 : 20) : 12) * scale;
      const color = isFactor ? (STYLE_COLORS[n.style] || '#666') : '#0891b2';

      if (isSelected) {
        ctx.shadowColor = color;
        ctx.shadowBlur = 16;
      }

      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();

      if (isSelected) {
        ctx.strokeStyle = '#fff';
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      ctx.shadowBlur = 0;

      // Label
      ctx.fillStyle = textColor;
      ctx.font = `${isFactor ? 'bold ' : ''}${Math.max(9, (isFactor ? 11 : 9) * scale)}px -apple-system, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(n.label, x, y + r + 3);
    }

    // Legend
    const legendY = rect.height - 28;
    let lx = 16;
    ctx.font = '11px -apple-system, sans-serif';
    for (const [style, color] of Object.entries(STYLE_COLORS)) {
      ctx.beginPath();
      ctx.arc(lx + 6, legendY, 5, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.fillStyle = textColor;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(style, lx + 14, legendY);
      lx += ctx.measureText(style).width + 26;
    }
    if (mode === 'dependency') {
      ctx.beginPath();
      ctx.arc(lx + 6, legendY, 5, 0, Math.PI * 2);
      ctx.fillStyle = '#0891b2';
      ctx.fill();
      ctx.fillStyle = textColor;
      ctx.fillText('数据字段', lx + 14, legendY);
    }
  }, [nodes, edges, theme, selectedFactor.code, mode]);

  useEffect(() => {
    draw();
    const handleResize = () => draw();
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, [draw]);

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ padding: '8px 16px', borderBottom: '1px solid var(--line)', display: 'flex', alignItems: 'center', gap: 12 }}>
        <Text strong style={{ fontSize: 14 }}>全局因子拓扑</Text>
        <Tag color="purple">全局视图</Tag>
        <Select
          value={mode}
          onChange={setMode}
          size="small"
          style={{ width: 140 }}
          options={[
            { value: 'correlation', label: '关联视图' },
            { value: 'dependency', label: '依赖视图' },
          ]}
        />
        <Text type="secondary" style={{ fontSize: 12, marginLeft: 'auto' }}>
          {mode === 'correlation' ? '连线 = 共享数据字段' : '因子 ← 数据字段依赖'}
          {' · '}{factors.length} 因子
        </Text>
      </div>
      <canvas
        ref={canvasRef}
        style={{ flex: 1, width: '100%', cursor: 'default' }}
      />
    </div>
  );
};

export default GlobalTopology;
