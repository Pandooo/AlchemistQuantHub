// 研究试验看板 — 前端 (原生 JS + SVG, 无外部依赖)。读 assets/data/board.json, 不触发任何计算。
'use strict';

const SVGNS = 'http://www.w3.org/2000/svg';
const VERDICT_ORDER = ['adopted', 'rejected', 'neutral', 'inconclusive', 'info'];
let LABELS = { kind: {}, status: {}, verdict: {} };

// ── 工具 ────────────────────────────────────────────────────────────────
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') e.className = v;
    else if (k === 'text') e.textContent = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}
function sv(tag, attrs = {}, text) {
  const e = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) if (v != null) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  return e;
}
const vclass = (n) => `v-${n.verdict || ((n.status === 'planned' || n.status === 'running') ? 'open' : 'none')}`;
const vlabel = (n) => n.verdict ? (LABELS.verdict[n.verdict] || n.verdict) : (LABELS.status[n.status] || n.status || '未判定');
const klabel = (k) => LABELS.kind[k] || k || '';
function fmtTime(ts) {
  if (!ts) return '-';
  const d = new Date(ts);
  if (isNaN(d)) return ts;
  const p = (x) => String(x).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function metricDefs(proj) {
  const defs = (proj.origin && proj.origin.metrics) || [];
  return Object.fromEntries(defs.filter((d) => d && d.key).map((d) => [d.key, d]));
}
function primaryKey(proj) {
  const o = proj.origin || {};
  if (o.primary_metric) return o.primary_metric;
  const defs = o.metrics || [];
  return defs.length ? defs[0].key : null;
}
function fmtVal(v, def) {
  if (v == null || v === '') return '-';
  if (typeof v !== 'number') return String(v);
  const unit = (def && def.unit) || '';
  const a = Math.abs(v);
  const s = unit === '%' ? v.toFixed(1) : (a !== 0 && a < 1 ? v.toFixed(3) : (a < 100 ? v.toFixed(2) : v.toFixed(0)));
  return s + unit;
}
const mname = (key, defs) => (defs[key] && defs[key].name) || key;

let _ctx;
function textWidth(s, font = '11.5px -apple-system, "PingFang SC", sans-serif') {
  _ctx = _ctx || document.createElement('canvas').getContext('2d');
  _ctx.font = font;
  return _ctx.measureText(s).width;
}
function clip(s, maxW, font) {
  s = String(s || '');
  if (textWidth(s, font) <= maxW) return s;
  let lo = 0, hi = s.length;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (textWidth(s.slice(0, mid) + '…', font) <= maxW) lo = mid; else hi = mid - 1; }
  return s.slice(0, lo) + '…';
}

// ── 主题 ────────────────────────────────────────────────────────────────
function initTheme(btn) {
  const order = ['auto', 'light', 'dark'];
  const names = { auto: '主题: 跟随系统', light: '主题: 亮', dark: '主题: 暗' };
  let cur = 'auto';
  try { cur = localStorage.getItem('aqh-frame-theme') || 'auto'; } catch { /* 隐私模式 */ }
  const apply = () => {
    if (cur === 'auto') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', cur);
    btn.textContent = names[cur];
  };
  btn.addEventListener('click', () => {
    cur = order[(order.indexOf(cur) + 1) % order.length];
    try { localStorage.setItem('aqh-frame-theme', cur); } catch { /* ignore */ }
    apply();
    document.dispatchEvent(new Event('themechange'));
  });
  apply();
}

async function loadBoard() {
  const r = await fetch('assets/data/board.json', { cache: 'no-store' });
  if (!r.ok) throw new Error('nodata');
  const b = await r.json();
  LABELS = b.labels || LABELS;
  return b;
}

function emptyState(root, msg) {
  root.append(el('div', { class: 'empty-state' },
    el('p', { text: msg }),
    el('p', {}, '在项目根目录运行 ', el('code', { text: 'cd artifacts/board/research_evolution/v1.0.0 && npm run update' }),
      ' 生成页面数据; 研究还没有试验记录时, 先用 ', el('code', { text: 'python -m quant_core.evolution init' }), ' 写初心。')));
}

function verdictBar(proj) {
  const s = proj.summary || {};
  const vc = s.verdict_counts || {};
  const total = s.node_count || 0;
  const open = s.open_count || 0;
  const segs = VERDICT_ORDER.map((v) => [v, vc[v] || 0]);
  const judged = segs.reduce((a, [, n]) => a + n, 0);
  segs.push(['open', open]);
  segs.push(['none', Math.max(total - judged - open, 0)]);
  const bar = el('div', { class: 'vbar', role: 'img', 'aria-label': '判定分布' });
  const leg = el('div', { class: 'vlegend' });
  for (const [v, n] of segs) {
    if (!n) continue;
    const name = v === 'open' ? '进行中/已登记' : v === 'none' ? '未判定' : (LABELS.verdict[v] || v);
    bar.append(el('span', { class: `v-${v} bg-vc`, style: `width:${(100 * n) / Math.max(total, 1)}%`, title: `${name} ${n}` }));
    leg.append(el('span', {}, el('span', { class: `dot v-${v} bg-vc` }), `${name} ${n}`));
  }
  return [bar, leg];
}

function headMetricLine(proj) {
  const key = primaryKey(proj);
  if (!key) return null;
  const defs = metricDefs(proj);
  const head = (proj.nodes || []).find((n) => n._is_mainline_head);
  const goal = (proj.goals || [])[proj.goals.length - 1] || {};
  const tgt = (goal.targets || []).find((t) => t.metric === key);
  const v = head && head.metrics ? head.metrics[key] : null;
  if (v == null && !tgt) return null;
  return el('div', { class: 'row' }, `${mname(key, defs)}: `, el('b', { text: head ? `${fmtVal(v, defs[key])} (主线 ${head.id})` : '-' }),
    tgt ? ` · 目标 ${fmtVal(tgt.value, defs[key])}${tgt.label ? ' ' + tgt.label : ''}` : '');
}

// ── 总览页 ──────────────────────────────────────────────────────────────
function renderIndex(board) {
  const root = document.getElementById('app');
  const ps = board.projects || [];
  document.getElementById('built').textContent = `数据构建于 ${fmtTime(board.built_at)} · frame ${board.frame_version || ''}`;
  if (!ps.length) return emptyState(root, '还没有任何研究写入试验记录。');
  const nodes = ps.reduce((a, p) => a + (p.summary.node_count || 0), 0);
  const open = ps.reduce((a, p) => a + (p.summary.open_count || 0), 0);
  const hinted = ps.filter((p) => (p.summary.hint_count || 0) > 0).length;
  const changed = ps.filter((p) => (p.summary.goal_changes || 0) > 0).length;
  root.append(el('div', { class: 'stats' },
    el('div', { class: 'stat' }, el('b', { text: ps.length }), el('span', { text: '个研究' })),
    el('div', { class: 'stat' }, el('b', { text: nodes }), el('span', { text: '个试验' })),
    el('div', { class: 'stat' }, el('b', { text: open }), el('span', { text: '进行中 / 已登记' })),
    el('div', { class: 'stat' }, el('b', { text: changed }), el('span', { text: '个研究目标已变更' })),
    el('div', { class: 'stat' }, el('b', { text: hinted }), el('span', { text: '个研究有防偏离提示' }))));
  const grid = el('div', { class: 'cards' });
  for (const p of ps) {
    const s = p.summary;
    const o = p.origin || {};
    const goal = (p.goals || [])[p.goals.length - 1] || {};
    const head = (p.nodes || []).find((n) => n._is_mainline_head);
    grid.append(el('a', { class: 'card', href: `project.html?p=${encodeURIComponent(s.project)}` },
      el('div', {}, el('span', { class: 'pname', text: s.display_name || s.name })),
      el('span', { class: 'ppath', text: s.project }),
      el('div', { class: 'row clamp2' }, '初心: ', el('b', { text: o.question || '-' })),
      el('div', { class: 'row clamp2' },
        s.goal_changes ? el('span', { class: 'badge warn', text: `目标已变更 ${s.goal_changes} 次` }) : null,
        s.goal_changes ? ' 现目标: ' : '目标: ', goal.goal || '-'),
      el('div', { class: 'row' }, '主线末端: ', el('b', { text: head ? `${head.id} · ${head.title}` : '未设定' })),
      headMetricLine(p),
      ...verdictBar(p),
      el('div', { class: 'foot' }, `试验 ${s.node_count} · 进行中 ${s.open_count} · `,
        s.hint_count ? el('span', { class: 'badge warn', text: `提示 ${s.hint_count}` }) : '无提示',
        ` · 最近 ${fmtTime(s.last_event_at)}`)));
  }
  root.append(grid);
}

// ── 单项目页 ────────────────────────────────────────────────────────────
const TREE = { COL: 206, W: 184, H: 40, ROW: 50, PAD: 18 };

function buildChildren(proj) {
  const children = new Map([['origin', []]]);
  for (const n of proj.nodes) children.set(n.id, []);
  for (const n of proj.nodes) {
    const p = n._primary_parent || 'origin';
    (children.get(p) || children.get('origin')).push(n.id);
  }
  return children;
}
function countDesc(children, id) {
  let c = 0;
  for (const k of children.get(id) || []) c += 1 + countDesc(children, k);
  return c;
}

function renderProject(board) {
  const root = document.getElementById('app');
  const key = new URLSearchParams(location.search).get('p');
  const proj = (board.projects || []).find((p) => p.summary.project === key) ||
    (board.projects || []).find((p) => p.summary.name === key);
  document.getElementById('built').textContent = `数据构建于 ${fmtTime(board.built_at)} · frame ${board.frame_version || ''}`;
  if (!proj) return emptyState(root, `找不到研究 ${key || ''} 的试验记录。`);
  const s = proj.summary;
  const defs = metricDefs(proj);
  const pk = primaryKey(proj);
  const byId = new Map(proj.nodes.map((n) => [n.id, n]));
  const children = buildChildren(proj);
  const head = proj.nodes.find((n) => n._is_mainline_head);
  document.title = `${s.display_name || s.name} · 研究试验看板`;
  document.getElementById('pname').textContent = s.display_name || s.name;
  document.getElementById('ppath').textContent = s.project;

  // 一句话现状
  const nodeHints = proj.nodes.filter((n) => (n._hints || []).length);
  const status = el('div', { class: 'status' + (proj.project_hints.length || nodeHints.length ? ' warn' : '') },
    `主线末端 ${head ? `${head.id}「${head.title}」` : '未设定'}; 共 ${s.node_count} 个试验, 进行中 ${s.open_count}`,
    s.goal_changes ? `; 目标已变更 ${s.goal_changes} 次` : '',
    `; 防偏离提示 ${proj.project_hints.length + nodeHints.length} 条。`);
  root.append(status);

  // 初心与目标
  const o = proj.origin || {};
  const goals = proj.goals || [];
  const kv = el('dl', { class: 'kv' });
  const add = (k, v) => { if (v != null && v !== '' && !(Array.isArray(v) && !v.length)) kv.append(el('dt', { text: k }), el('dd', {}, v)); };
  add('研究问题', o.question);
  add('初始目标', goals[0] ? goals[0].goal : o.goal);
  if (goals.length > 1) {
    add('目标变化', el('ol', { class: 'goals' }, goals.slice(1).map((g) => el('li', {},
      el('b', { text: g.goal }), ` — ${g.reason || ''}`, g.at_node ? ` (在 ${g.at_node})` : '',
      ` · ${g.by === 'user' ? '用户拍板' : 'agent'} · ${fmtTime(g.ts).slice(0, 10)}`))));
  }
  const tg = (goals[goals.length - 1] || {}).targets || [];
  add('目标指标', tg.length ? tg.map((t) => `${mname(t.metric, defs)} ${fmtVal(t.value, defs[t.metric])}${t.label ? ` (${t.label})` : ''}`).join('; ') : null);
  add('标杆', (o.benchmarks || []).length ? el('ul', { class: 'goals' }, o.benchmarks.map((b) => el('li', {},
    el('b', { text: b.label }), b.caliber ? ` [${b.caliber}]` : '', ': ',
    Object.entries(b.metrics || {}).map(([k, v]) => `${mname(k, defs)} ${fmtVal(v, defs[k])}`).join(', ')))) : null);
  add('不变约束', (o.constraints || []).length ? el('ul', { class: 'goals' }, o.constraints.map((c) => el('li', { text: c }))) : null);
  add('来源', o.source);
  root.append(el('section', { class: 'panel' }, el('h2', { text: '初心与目标' }), kv));

  // 提示
  if (proj.project_hints.length || nodeHints.length) {
    const ul = el('ul', { class: 'hints' });
    for (const h of proj.project_hints) ul.append(el('li', { text: h }));
    if (proj.dirs_without_nodes && proj.dirs_without_nodes.length) {
      ul.append(el('li', { text: `无节点的轮次目录: ${proj.dirs_without_nodes.join(', ')}` }));
    }
    const LIMIT = 8;
    nodeHints.forEach((n, i) => {
      ul.append(el('li', { hidden: i >= LIMIT, 'data-more': i >= LIMIT ? '1' : null },
        el('span', { class: 'nid', text: n.id, onclick: () => select(n.id, true) }), `: ${n._hints.join('; ')}`));
    });
    let more = null;
    if (nodeHints.length > LIMIT) {
      more = el('button', { class: 'btn', type: 'button', text: `展开其余 ${nodeHints.length - LIMIT} 条`, onclick: () => {
        ul.querySelectorAll('li[data-more]').forEach((li) => { li.hidden = false; });
        more.remove();
      } });
    }
    root.append(el('section', { class: 'panel' }, el('h2', { text: '防偏离提示 (软提示, 不阻断)' }), ul,
      nodeHints.length > LIMIT ? more : null));
  }

  // 试验树 —— 画布模式: 拖动平移; 滚轮 / 双指滑动平移; ⌘/Ctrl + 滚轮、触控板捏合或两指触摸缩放
  const collapsed = new Set();
  let selected = null;
  let lastPos = null;
  let content = null;
  const view = { tx: 0, ty: 0, k: 1 };
  const K_MIN = 0.12, K_MAX = 2.5;
  const canvas = el('div', { class: 'treecanvas', tabindex: 0, 'aria-label': '试验树画布: 拖动平移, 方向键平移, 加减号缩放, 0 适配全图' });
  const detail = el('aside', { class: 'detail' }, el('div', { class: 'empty', text: '点树上的试验查看详情' }));
  const zoomLbl = el('span', { class: 'zoomlbl', text: '100%' });

  function applyView(anim = false) {
    if (!content) return;
    content.classList.toggle('anim', anim);
    content.style.transform = `translate(${view.tx}px, ${view.ty}px) scale(${view.k})`;
    const g = 18 * view.k;
    canvas.style.backgroundSize = `${g}px ${g}px`;
    canvas.style.backgroundPosition = `${view.tx}px ${view.ty}px`;
    zoomLbl.textContent = `${Math.round(view.k * 100)}%`;
  }
  function zoomAt(k, cx, cy, anim = false) {  // cx, cy: 画布内坐标, 该点在缩放前后不动
    k = Math.min(K_MAX, Math.max(K_MIN, k));
    view.tx = cx - (cx - view.tx) * (k / view.k);
    view.ty = cy - (cy - view.ty) * (k / view.k);
    view.k = k;
    applyView(anim);
  }
  const zoomBy = (f) => zoomAt(view.k * f, canvas.clientWidth / 2, canvas.clientHeight / 2, true);
  function fitAll() {
    if (!lastPos) return;
    const { width, height } = lastPos;
    view.k = Math.min(K_MAX, Math.max(K_MIN, Math.min(canvas.clientWidth / width, canvas.clientHeight / height, 1)));
    view.tx = (canvas.clientWidth - width * view.k) / 2;
    view.ty = Math.max((canvas.clientHeight - height * view.k) / 2, 0);
    applyView(true);
  }
  function centerOn(id, anim = true) {
    if (!lastPos || !lastPos.pos.has(id)) return;
    view.tx = canvas.clientWidth / 2 - (lastPos.X(id) + TREE.W / 2) * view.k;
    view.ty = canvas.clientHeight / 2 - (lastPos.Y(id) + TREE.H / 2) * view.k;
    applyView(anim);
  }
  function keepAnchor(id, fn) {  // 折叠 / 展开后让该节点留在原来的屏幕位置
    const before = lastPos && lastPos.pos.has(id) ? [lastPos.X(id), lastPos.Y(id)] : null;
    fn();
    if (before && lastPos && lastPos.pos.has(id)) {
      view.tx += (before[0] - lastPos.X(id)) * view.k;
      view.ty += (before[1] - lastPos.Y(id)) * view.k;
      applyView(false);
    }
  }

  // 指针: 单指 / 鼠标拖动平移 (移动超过 4px 才算拖, 之后吞掉这次点击); 两指触摸捏合缩放
  const pointers = new Map();
  let drag = null, pinch = null, suppressClick = false;
  const local = (e) => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  canvas.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    suppressClick = false;
    pointers.set(e.pointerId, local(e));
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d0: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, k0: view.k };
      drag = null;
      suppressClick = true;
    } else if (pointers.size === 1) {
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, tx: view.tx, ty: view.ty, moved: false };
    }
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, local(e));
    if (pinch && pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a[0] - b[0], a[1] - b[1]);
      zoomAt(pinch.k0 * d / pinch.d0, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
      return;
    }
    if (!drag || e.pointerId !== drag.id) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 4) return;
    if (!drag.moved) { drag.moved = true; canvas.setPointerCapture(e.pointerId); canvas.classList.add('dragging'); }
    view.tx = drag.tx + dx;
    view.ty = drag.ty + dy;
    applyView(false);
  });
  const endPointer = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (drag && e.pointerId === drag.id) {
      if (drag.moved) { suppressClick = true; canvas.classList.remove('dragging'); }
      drag = null;
    }
  };
  canvas.addEventListener('pointerup', endPointer);
  canvas.addEventListener('pointercancel', endPointer);
  canvas.addEventListener('click', (e) => {
    if (suppressClick) { e.stopPropagation(); e.preventDefault(); suppressClick = false; }
  }, true);
  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) {  // 触控板捏合在浏览器里表现为 ctrl + 滚轮
      const [cx, cy] = local(e);
      zoomAt(view.k * Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0025) * (e.ctrlKey && !e.metaKey ? 4 : 1)), cx, cy);
    } else {
      const f = e.deltaMode === 1 ? 16 : 1;
      view.tx -= (e.shiftKey && !e.deltaX ? e.deltaY : e.deltaX) * f;
      view.ty -= (e.shiftKey && !e.deltaX ? 0 : e.deltaY) * f;
      applyView(false);
    }
  }, { passive: false });
  canvas.addEventListener('keydown', (e) => {
    if (e.target !== canvas) return;
    const step = 60;
    const map = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (map[e.key]) { view.tx += map[e.key][0]; view.ty += map[e.key][1]; applyView(true); }
    else if (e.key === '+' || e.key === '=') zoomBy(1.25);
    else if (e.key === '-' || e.key === '_') zoomBy(0.8);
    else if (e.key === '0') fitAll();
    else return;
    e.preventDefault();
  });

  const btnAll = el('button', { class: 'btn', text: '全部展开', onclick: () => { collapsed.clear(); draw(); } });
  const btnMain = el('button', { class: 'btn', text: '折叠非主线分支', disabled: !head, onclick: () => {
    collapsed.clear();
    for (const n of proj.nodes) {
      const pp = n._primary_parent || 'origin';
      const pOnMain = pp === 'origin' || (byId.get(pp) || {})._on_mainline;
      if (!n._on_mainline && pOnMain && (children.get(n.id) || []).length) collapsed.add(n.id);
    }
    draw();
    centerOn(head.id);
  } });
  const zoomTools = el('span', { class: 'tools' },
    el('button', { class: 'btn', type: 'button', text: '−', title: '缩小', onclick: () => zoomBy(0.8) }), zoomLbl,
    el('button', { class: 'btn', type: 'button', text: '+', title: '放大', onclick: () => zoomBy(1.25) }),
    el('button', { class: 'btn', type: 'button', text: '适配全图', onclick: fitAll }),
    el('button', { class: 'btn', type: 'button', text: '定位主线末端', disabled: !head, onclick: () => centerOn(head.id) }));
  const legend = el('div', { class: 'legend' },
    ...VERDICT_ORDER.map((v) => el('span', {}, el('span', { class: `dot v-${v} bg-vc` }), LABELS.verdict[v] || v)),
    el('span', {}, el('span', { class: 'dot v-open bg-vc' }), '进行中 (虚线) / 已登记 (点线)'),
    el('span', { text: '粗框粗线 = 主线 · ★ 主线末端 · ⚠ 有提示 · 虚线连接 = 另一出发节点' }));
  root.append(el('section', { class: 'panel' },
    el('h2', {}, '试验树', el('span', { class: 'tools' }, btnMain, btnAll)),
    legend,
    el('div', { class: 'treebar' }, zoomTools,
      el('span', { class: 'note', text: '拖动画布平移 · 滚轮 / 双指滑动平移 · ⌘/Ctrl + 滚轮或捏合缩放' })),
    el('div', { class: 'treebox' }, canvas, detail)));

  function draw() {
    const pos = new Map();
    let leaf = 0, maxDepth = 0;
    const visit = (id, depth) => {
      maxDepth = Math.max(maxDepth, depth);
      const ch = collapsed.has(id) ? [] : (children.get(id) || []);
      if (!ch.length) { pos.set(id, { x: depth, y: leaf++ }); return pos.get(id).y; }
      const ys = ch.map((c) => visit(c, depth + 1));
      const y = (ys[0] + ys[ys.length - 1]) / 2;
      pos.set(id, { x: depth, y });
      return y;
    };
    visit('origin', 0);
    const { COL, W, H, ROW, PAD } = TREE;
    const width = PAD * 2 + maxDepth * COL + W + 24;
    const height = PAD * 2 + Math.max(leaf - 1, 0) * ROW + H;
    const svg = sv('svg', { class: 'tree', role: 'img', 'aria-label': '试验树' });
    const vp = sv('g', { class: 'viewport' });
    const gE = sv('g'), gN = sv('g');
    vp.append(gE, gN);
    svg.append(vp);
    const X = (id) => PAD + pos.get(id).x * COL;
    const Y = (id) => PAD + pos.get(id).y * ROW;
    const selPath = new Set();
    if (selected) { let c = selected; while (c && c !== 'origin' && byId.has(c)) { selPath.add(c); c = byId.get(c)._primary_parent; } }
    const edge = (a, b, cls) => {
      const x1 = X(a) + W, y1 = Y(a) + H / 2, x2 = X(b), y2 = Y(b) + H / 2, mx = (x1 + x2) / 2;
      gE.append(sv('path', { class: `edge ${cls}`, d: `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}` }));
    };
    for (const n of proj.nodes) {
      if (!pos.has(n.id)) continue;
      const pp = n._primary_parent || 'origin';
      if (pos.has(pp)) {
        const ml = n._on_mainline && (pp === 'origin' || (byId.get(pp) || {})._on_mainline);
        edge(pp, n.id, selPath.has(n.id) ? 'sel' : (ml ? 'ml' : ''));
      }
      for (const xp of n._extra_parents || []) if (pos.has(xp)) edge(xp, n.id, 'extra');
    }
    // 初心
    const og = sv('g', { class: 'origin', transform: `translate(${X('origin')},${Y('origin')})` });
    og.append(sv('rect', { width: W, height: H, rx: 8 }), sv('text', { x: 10, y: H / 2 + 4 }, '初心'));
    og.append(sv('title', {}, (proj.origin || {}).question || ''));
    gN.append(og);
    const FONT_ID = '600 11.5px ui-monospace, Menlo, monospace';
    const FONT_T = '11.5px -apple-system, "PingFang SC", sans-serif';
    for (const n of proj.nodes) {
      if (!pos.has(n.id)) continue;
      const g = sv('g', { class: `node ${vclass(n)} s-${n.status || 'planned'}${n._on_mainline ? ' ml' : ''}${n.id === selected ? ' selected' : ''}`,
        transform: `translate(${X(n.id)},${Y(n.id)})`, tabindex: 0, 'data-id': n.id });
      g.append(sv('rect', { class: 'box', width: W, height: H, rx: 7 }));
      const marks = (n._is_mainline_head ? '★' : '') + ((n._hints || []).length ? '⚠' : '');
      const markW = marks ? 16 * marks.length : 0;
      g.append(sv('text', { class: 'nid', x: 8, y: 15 }, clip(n.id, W - 16 - markW, FONT_ID)));
      g.append(sv('text', { class: 'ntitle', x: 8, y: 31 }, clip(n.title, W - 16, FONT_T)));
      if (marks) {
        let mx = W - 8;
        if ((n._hints || []).length) { g.append(sv('text', { class: 'warnmark', x: mx, y: 15, 'text-anchor': 'end' }, '⚠')); mx -= 15; }
        if (n._is_mainline_head) g.append(sv('text', { class: 'star', x: mx, y: 15, 'text-anchor': 'end' }, '★'));
      }
      g.append(sv('title', {}, `${n.id} · ${n.title}\n${klabel(n.kind)} · ${vlabel(n)}${n.conclusion ? '\n' + n.conclusion : ''}`));
      g.addEventListener('click', () => select(n.id));
      g.addEventListener('keydown', (e) => { if (e.key === 'Enter') select(n.id); });
      gN.append(g);
      const nch = (children.get(n.id) || []).length;
      if (nch) {
        const isC = collapsed.has(n.id);
        const t = sv('g', { class: 'toggle', transform: `translate(${X(n.id) + W + 9},${Y(n.id) + H / 2})` });
        t.append(sv('circle', { r: 8 }), sv('text', {}, isC ? `+${countDesc(children, n.id)}` : '−'));
        t.append(sv('title', {}, isC ? '展开' : '折叠'));
        t.addEventListener('click', (e) => {
          e.stopPropagation();
          keepAnchor(n.id, () => { if (isC) collapsed.delete(n.id); else collapsed.add(n.id); draw(); });
        });
        gN.append(t);
      }
    }
    canvas.replaceChildren(svg);
    content = vp;
    lastPos = { pos, X, Y, width, height };
    applyView(false);
  }

  function select(id, focus = false) {
    selected = id;
    // 被折叠的祖先展开
    let c = byId.get(id) && byId.get(id)._primary_parent;
    while (c && c !== 'origin') { collapsed.delete(c); c = (byId.get(c) || {})._primary_parent; }
    keepAnchor(id, draw);
    renderDetail(id);
    if (focus) {
      centerOn(id);
      canvas.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }

  function nodeLinks(ids) {
    return el('span', { class: 'links' }, ids.map((x) => x === 'origin' ? el('span', { text: '初心' }) :
      el('span', { text: x, onclick: () => select(x, true) })));
  }

  function renderDetail(id) {
    const n = byId.get(id);
    const kv2 = el('dl', { class: 'kv' });
    const add = (k, v) => { if (v != null && v !== '' && !(Array.isArray(v) && !v.length)) kv2.append(el('dt', { text: k }), el('dd', {}, v)); };
    add('类型', `${klabel(n.kind)} · ${vlabel(n)}${n.verdict ? ` · ${LABELS.status[n.status] || n.status}` : ''}`);
    add('出发节点', nodeLinks(n.parents || []));
    add('动机来源', (n.motive_from || []).length ? nodeLinks(n.motive_from) : null);
    add('动机', n.motive);
    add('改动', n.change);
    add('口径', n.caliber);
    add('批次', n.batch);
    const mt = Object.entries(n.metrics || {});
    if (mt.length) {
      add('指标', el('table', { class: 'mtable' }, mt.map(([k, v]) => el('tr', {}, el('td', { text: mname(k, defs), title: (defs[k] || {}).desc || null }), el('td', { text: fmtVal(v, defs[k]) })))));
    }
    const dt = Object.entries(n.delta || {});
    if (dt.length) {
      add(`相对 ${n.delta_ref || n._primary_parent}`, el('table', { class: 'mtable' }, dt.map(([k, v]) => el('tr', {},
        el('td', { text: mname(k, defs) }),
        el('td', { class: v.diff > 0 ? 'pos' : v.diff < 0 ? 'neg' : '', text: `${v.diff > 0 ? '+' : ''}${fmtVal(v.diff, defs[k])}` }),
        el('td', { text: v.t != null ? `t=${v.t}` : '' })))));
    }
    add('结论', n.conclusion ? el('b', { text: n.conclusion }) : null);
    add('SPEC', (n.spec || []).join(', '));
    add('目录', (n.dirs || []).join(', '));
    add('产物', (n.artifacts || []).length ? el('div', {}, n.artifacts.map((a) => el('div', { text: a }))) : null);
    add('拍板', n.decided_by === 'user' ? '用户' : 'agent');
    add('日期', n.date || fmtTime(n.created_ts).slice(0, 10));
    add('层级', `第 ${n._depth} 层`);
    add('提示', (n._hints || []).length ? el('ul', { class: 'hints' }, n._hints.map((h) => el('li', { text: h }))) : null);
    add('后续试验', (children.get(id) || []).length ? nodeLinks(children.get(id)) : null);
    detail.replaceChildren(el('div', { class: 'idl', text: id + (n._is_mainline_head ? ' ★ 主线末端' : n._on_mainline ? ' · 主线' : '') }),
      el('h3', { text: n.title }), kv2);
  }

  draw();
  requestAnimationFrame(() => {
    if (head) { renderDetail(head.id); centerOn(head.id, false); } else centerOn((children.get('origin') || [])[0], false);
  });

  // 主线主指标走势
  if (pk) {
    const pts = (proj.mainline_path || []).map((id) => byId.get(id)).filter(Boolean);
    const sec = el('section', { class: 'panel' }, el('h2', { text: `主线上的${mname(pk, defs)}` }));
    const withV = pts.filter((n) => typeof (n.metrics || {})[pk] === 'number');
    if (withV.length < 2) sec.append(el('div', { class: 'note', text: '主线上记有该指标的试验不足 2 个, 暂不画走势。' }));
    else sec.append(lineChart(pts, pk, defs, proj, select));
    root.append(sec);

    // 同口径比较
    const groups = new Map();
    for (const n of proj.nodes) {
      const v = (n.metrics || {})[pk];
      if (typeof v !== 'number') continue;
      const c = n.caliber || '(未写口径)';
      if (!groups.has(c)) groups.set(c, []);
      groups.get(c).push(n);
    }
    const cals = [...groups.entries()].filter(([, a]) => a.length >= 2).sort((a, b) => b[1].length - a[1].length);
    if (cals.length) {
      const holder = el('div');
      const sel = el('select', { onchange: () => holder.replaceChildren(barChart(groups.get(sel.value), pk, defs, proj, select)) },
        cals.map(([c, a]) => el('option', { value: c, text: `${c} (${a.length} 个)` })));
      holder.append(barChart(cals[0][1], pk, defs, proj, select));
      root.append(el('section', { class: 'panel' }, el('h2', {}, `同口径下各试验的${mname(pk, defs)}`, sel), holder,
        el('div', { class: 'note', text: '只在同一口径内比较; 按登记顺序排列, 颜色为判定。' })));
    }
  }

  // 全部试验表
  const tsec = el('section', { class: 'panel' }, el('h2', { text: '全部试验' }));
  let filt = 'all';
  const chips = el('div', { class: 'chips' });
  const tbody = el('tbody');
  const opts = [['all', '全部'], ...VERDICT_ORDER.map((v) => [v, LABELS.verdict[v] || v]), ['open', '进行中/已登记'], ['none', '未判定']];
  const drawChips = () => chips.replaceChildren(...opts.map(([v, name]) => el('button', { class: 'chip' + (filt === v ? ' on' : ''), text: name, onclick: () => { filt = v; drawChips(); drawRows(); } })));
  const drawRows = () => {
    tbody.replaceChildren(...proj.nodes.filter((n) => filt === 'all' || vclass(n) === `v-${filt}`).map((n) => el('tr', { onclick: () => select(n.id, true) },
      el('td', { class: 'id', text: n.id + (n._is_mainline_head ? ' ★' : '') }),
      el('td', { text: klabel(n.kind) }),
      el('td', {}, el('span', { class: `dot ${vclass(n)} bg-vc` }), vlabel(n)),
      el('td', { text: n.title }),
      el('td', { text: n.caliber || '' }),
      el('td', { class: 'num', text: pk ? fmtVal((n.metrics || {})[pk], defs[pk]) : '' }),
      el('td', { text: n.conclusion || '' }),
      el('td', { class: 'num', text: n.date || fmtTime(n.created_ts).slice(0, 10) }))));
  };
  drawChips(); drawRows();
  tsec.append(chips, el('div', { class: 'tablewrap' }, el('table', { class: 'nodes' },
    el('thead', {}, el('tr', {}, ['编号', '类型', '判定', '标题', '口径', pk ? mname(pk, defs) : '主指标', '结论', '日期'].map((h) => el('th', { text: h })))), tbody)));
  root.append(tsec);
}

// ── 图表 (原生 SVG) ──────────────────────────────────────────────────────
function targetsFor(proj, key) {
  const g = (proj.goals || [])[proj.goals.length - 1] || {};
  const t = (g.targets || []).filter((x) => x.metric === key && typeof x.value === 'number').map((x) => ({ v: x.value, label: `目标 ${x.label || ''}`.trim(), cls: 'target' }));
  const b = ((proj.origin || {}).benchmarks || []).filter((x) => x.metrics && typeof x.metrics[key] === 'number')
    .map((x) => ({ v: x.metrics[key], label: x.label, cls: 'bench' }));
  return [...t, ...b];
}
function niceTicks(lo, hi, n = 4) {
  const span = hi - lo || Math.abs(hi) || 1;
  const step0 = span / n;
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) || step0;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-12; v += step) out.push(+v.toFixed(10));
  return out;
}

function lineChart(pts, key, defs, proj, onPick) {
  const W = 960, L = 56, R = 200, T = 16, B = pts.length > 8 ? 84 : 46, H = 254 + B;
  const lines = targetsFor(proj, key);
  const vals = pts.map((n) => (n.metrics || {})[key]).filter((v) => typeof v === 'number');
  let lo = Math.min(...vals, ...lines.map((l) => l.v)), hi = Math.max(...vals, ...lines.map((l) => l.v));
  const pad = (hi - lo) * 0.12 || Math.abs(hi) * 0.1 || 1;
  lo -= pad; hi += pad;
  const x = (i) => L + (pts.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (pts.length - 1));
  const y = (v) => T + ((hi - v) * (H - T - B)) / (hi - lo);
  const svg = sv('svg', { class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '主线主指标走势' });
  for (const t of niceTicks(lo, hi)) {
    svg.append(sv('line', { class: 'grid', x1: L, x2: W - R, y1: y(t), y2: y(t) }));
    svg.append(sv('text', { class: 'lbl', x: L - 6, y: y(t) + 4, 'text-anchor': 'end' }, fmtVal(t, defs[key])));
  }
  // 右侧标签: 按高度排序后错开 (最小间距 13px), 过长截断, 悬停看全文
  const LBL_FONT = '11px -apple-system, "PingFang SC", sans-serif';
  let lastY = -Infinity;
  for (const l of [...lines].sort((p, q) => q.v - p.v)) {
    svg.append(sv('line', { class: l.cls, x1: L, x2: W - R, y1: y(l.v), y2: y(l.v) }));
    const ly = Math.max(y(l.v) + 4, lastY + 13);
    lastY = ly;
    const full = `${l.label} ${fmtVal(l.v, defs[key])}`;
    const t = sv('text', { class: l.cls === 'target' ? 'tlbl' : 'blbl', x: W - R + 6, y: ly }, clip(full, R - 10, LBL_FONT));
    t.append(sv('title', {}, full));
    svg.append(t);
  }
  // 同口径相邻点才连线
  let prev = null;
  pts.forEach((n, i) => {
    const v = (n.metrics || {})[key];
    if (typeof v !== 'number') { prev = null; return; }
    if (prev && prev.n.caliber === n.caliber) svg.append(sv('line', { class: 'line', x1: x(prev.i), y1: y(prev.v), x2: x(i), y2: y(v) }));
    prev = { n, i, v };
  });
  pts.forEach((n, i) => {
    const v = (n.metrics || {})[key];
    const lx = x(i);
    const lab = sv('text', { class: 'lbl', x: lx, y: H - B + 16, 'text-anchor': pts.length > 8 ? 'end' : 'middle',
      transform: pts.length > 8 ? `rotate(-30 ${lx} ${H - B + 16})` : null }, n.id);
    svg.append(lab);
    if (typeof v !== 'number') return;
    const c = sv('circle', { class: `pt ${vclass(n)}`, cx: lx, cy: y(v), r: 5.5, style: 'cursor:pointer' });
    c.append(sv('title', {}, `${n.id} ${n.title}\n${fmtVal(v, defs[key])} · ${n.caliber || ''}`));
    c.addEventListener('click', () => onPick(n.id, true));
    svg.append(c);
  });
  const cal = new Set(pts.map((n) => n.caliber).filter(Boolean));
  const wrap = el('div', {}, svg);
  if (cal.size > 1) wrap.append(el('div', { class: 'note', text: `主线跨了 ${cal.size} 个口径, 口径变化处断开不连线 (不同口径的数字不可直接比)。` }));
  return wrap;
}

function barChart(nodes, key, defs, proj, onPick) {
  const ROWH = 24, L = 150, R = 70, B = 26, W = 960;
  const lines = targetsFor(proj, key).sort((a, b) => a.v - b.v);
  const T = 14 + 16 * Math.max(lines.length, 1);
  const H = T + B + nodes.length * ROWH;
  const vals = nodes.map((n) => n.metrics[key]);
  let lo = Math.min(0, ...vals, ...lines.map((l) => l.v)), hi = Math.max(0, ...vals, ...lines.map((l) => l.v));
  const pad = (hi - lo) * 0.05 || 1;
  hi += pad; if (lo < 0) lo -= pad;
  const x = (v) => L + ((v - lo) * (W - L - R)) / (hi - lo);
  const svg = sv('svg', { class: 'chart', viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': '同口径主指标' });
  for (const t of niceTicks(lo, hi, 5)) {
    svg.append(sv('line', { class: 'grid', x1: x(t), x2: x(t), y1: T, y2: H - B }));
    svg.append(sv('text', { class: 'lbl', x: x(t), y: H - 8, 'text-anchor': 'middle' }, fmtVal(t, defs[key])));
  }
  svg.append(sv('line', { class: 'zero', x1: x(0), x2: x(0), y1: T, y2: H - B }));
  nodes.forEach((n, i) => {
    const v = n.metrics[key];
    const yy = T + i * ROWH;
    const g = sv('g', { style: 'cursor:pointer' });
    g.append(sv('text', { class: 'lbl', x: L - 8, y: yy + ROWH / 2 + 4, 'text-anchor': 'end' }, clip(n.id, L - 14, '11px ui-monospace, Menlo, monospace')));
    g.append(sv('rect', { class: `bar ${vclass(n)}`, x: Math.min(x(0), x(v)), y: yy + 4, width: Math.max(Math.abs(x(v) - x(0)), 1.5), height: ROWH - 8, rx: 3 }));
    g.append(sv('text', { class: 'lbl', x: (v >= 0 ? x(v) + 5 : x(v) - 5), y: yy + ROWH / 2 + 4, 'text-anchor': v >= 0 ? 'start' : 'end' }, fmtVal(v, defs[key])));
    g.append(sv('title', {}, `${n.id} ${n.title}\n${vlabel(n)}${n.conclusion ? '\n' + n.conclusion : ''}`));
    g.addEventListener('click', () => onPick(n.id, true));
    svg.append(g);
  });
  const LBL_FONT = '11px -apple-system, "PingFang SC", sans-serif';
  lines.forEach((l, i) => {
    const ly = 14 + 16 * i;
    svg.append(sv('line', { class: l.cls, x1: x(l.v), x2: x(l.v), y1: ly + 3, y2: H - B }));
    const full = `${l.label} ${fmtVal(l.v, defs[key])}`;
    const room = W - x(l.v) - 8;
    const right = room >= 160;  // 右侧放不下就放到线的左侧
    const txt = clip(full, Math.min(right ? room : x(l.v) - L, 380), LBL_FONT);
    const t = sv('text', { class: l.cls === 'target' ? 'tlbl' : 'blbl', x: right ? x(l.v) + 4 : x(l.v) - 4, y: ly,
      'text-anchor': right ? 'start' : 'end' }, txt);
    t.append(sv('title', {}, full));
    svg.append(t);
  });
  return svg;
}

// ── 入口 ────────────────────────────────────────────────────────────────
(async () => {
  initTheme(document.getElementById('theme'));
  const page = document.body.dataset.page;
  let board;
  try { board = await loadBoard(); } catch {
    emptyState(document.getElementById('app'), '还没有页面数据。');
    return;
  }
  if (page === 'project') renderProject(board); else renderIndex(board);
})();
