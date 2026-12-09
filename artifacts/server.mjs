// AQH Artifacts 根目录路由微服务 (纯 Node 内置模块, 零外部依赖)
// 职责:
//   1. 自动扫描 artifacts/<category>/<name>/<version>/artifact.json
//   2. 提供可视化索引门户 (/)、查询 API (/api/artifacts, /api/resolve)
//   3. 提供版本路由与 302 redirect (/go/<category>/<name>[/<version>], /go/<name>)
//   4. 托管静态产物 (/a/<category>/<name>/<version>/...), 对 service 型支持探活 redirect 与静态降级
import http from 'node:http';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ARTIFACTS_ROOT = path.dirname(fileURLToPath(import.meta.url));
const HOST = process.env.HOST || '127.0.0.1';
const PORT = Number(process.env.PORT || 8800);

const CATEGORY_META = {
  board: { label: '全局看板', order: 1, desc: '跨研究过程看板与全局监控视图' },
  factor: { label: '因子研究', order: 2, desc: '因子回测看板、诊断与审计报告' },
  strategy: { label: '策略研究', order: 3, desc: '策略看板、验证报告与框架跟踪页' },
  report: { label: '专题报告', order: 4, desc: '跨研究综述、周报与架构方案报告' },
};

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.htm': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.webp': 'image/webp',
  '.ico': 'image/x-icon',
  '.csv': 'text/csv; charset=utf-8',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
};

function compareVersionsDesc(a, b) {
  if (Boolean(a.latest) !== Boolean(b.latest)) return a.latest ? -1 : 1;
  const va = String(a.version || '');
  const vb = String(b.version || '');
  const pa = va.replace(/^[vr]/i, '').split(/[._-]/);
  const pb = vb.replace(/^[vr]/i, '').split(/[._-]/);
  const len = Math.max(pa.length, pb.length);
  for (let i = 0; i < len; i++) {
    const sa = pa[i] ?? '';
    const sb = pb[i] ?? '';
    const na = Number(sa);
    const nb = Number(sb);
    if (!Number.isNaN(na) && !Number.isNaN(nb) && sa !== '' && sb !== '') {
      if (na !== nb) return nb - na;
    } else if (sa !== sb) {
      return sb.localeCompare(sa, 'zh-CN');
    }
  }
  return vb.localeCompare(va, 'zh-CN');
}

function scanRegistry() {
  const versions = [];
  const entries = fs.readdirSync(ARTIFACTS_ROOT, { withFileTypes: true });
  for (const catDirent of entries) {
    if (!catDirent.isDirectory() || catDirent.name.startsWith('.') || catDirent.name.startsWith('_')) continue;
    const category = catDirent.name;
    const catDir = path.join(ARTIFACTS_ROOT, category);
    for (const nameDirent of fs.readdirSync(catDir, { withFileTypes: true })) {
      if (!nameDirent.isDirectory() || nameDirent.name.startsWith('.')) continue;
      const name = nameDirent.name;
      const nameDir = path.join(catDir, name);
      for (const verDirent of fs.readdirSync(nameDir, { withFileTypes: true })) {
        if (!verDirent.isDirectory() || verDirent.name.startsWith('.')) continue;
        const version = verDirent.name;
        const verDir = path.join(nameDir, version);
        const metaPath = path.join(verDir, 'artifact.json');
        if (!fs.existsSync(metaPath)) continue;
        try {
          const raw = JSON.parse(fs.readFileSync(metaPath, 'utf8'));
          const entry = raw.entry || 'index.html';
          const pages = Array.isArray(raw.pages) && raw.pages.length
            ? raw.pages
            : fs.readdirSync(verDir)
                .filter((f) => f.endsWith('.html') && !f.startsWith('_preview_') && !f.endsWith('_template.html'))
                .sort()
                .map((f) => ({ file: f, title: f.replace(/\.html$/i, '') }));
          versions.push({
            category: raw.category || category,
            name: raw.name || name,
            version: raw.version || version,
            title: raw.title || `${name} (${version})`,
            kind: raw.kind || 'static',
            entry,
            description: raw.description || '',
            source: raw.source || '',
            tags: Array.isArray(raw.tags) ? raw.tags : [],
            updated_at: raw.updated_at || '',
            latest: Boolean(raw.latest),
            service: raw.service || null,
            pages,
            static_url: `/a/${encodeURIComponent(category)}/${encodeURIComponent(name)}/${encodeURIComponent(version)}/${encodeURIComponent(entry)}`,
            go_url: `/go/${encodeURIComponent(category)}/${encodeURIComponent(name)}/${encodeURIComponent(version)}`,
            dir: verDir,
          });
        } catch (err) {
          console.error(`[artifacts] 解析失败 ${metaPath}: ${err.message}`);
        }
      }
    }
  }

  const groupMap = new Map();
  for (const item of versions) {
    const key = `${item.category}/${item.name}`;
    if (!groupMap.has(key)) {
      groupMap.set(key, {
        key,
        category: item.category,
        category_label: CATEGORY_META[item.category]?.label || item.category,
        name: item.name,
        versions: [],
      });
    }
    groupMap.get(key).versions.push(item);
  }

  const groups = Array.from(groupMap.values()).map((g) => {
    g.versions.sort(compareVersionsDesc);
    const primary = g.versions[0];
    return {
      ...g,
      latest_version: primary.version,
      title: primary.title,
      description: primary.description,
      kind: primary.kind,
      tags: Array.from(new Set(g.versions.flatMap((v) => v.tags))),
      updated_at: g.versions.map((v) => v.updated_at).filter(Boolean).sort().reverse()[0] || '',
      go_latest_url: `/go/${encodeURIComponent(g.category)}/${encodeURIComponent(g.name)}`,
      versions: g.versions.map(({ dir, ...pub }) => pub),
    };
  });

  groups.sort((a, b) => {
    const oa = CATEGORY_META[a.category]?.order ?? 99;
    const ob = CATEGORY_META[b.category]?.order ?? 99;
    if (oa !== ob) return oa - ob;
    return a.name.localeCompare(b.name);
  });

  const categories = Object.entries(CATEGORY_META)
    .map(([id, m]) => ({
      id,
      label: m.label,
      desc: m.desc,
      order: m.order,
      count: groups.filter((g) => g.category === id).length,
    }))
    .filter((c) => c.count > 0);

  for (const g of groups) {
    if (!categories.some((c) => c.id === g.category)) {
      categories.push({ id: g.category, label: g.category, desc: '', order: 99, count: groups.filter((x) => x.category === g.category).length });
    }
  }

  return {
    scanned_at: new Date().toISOString(),
    summary: {
      categories: categories.length,
      artifacts: groups.length,
      versions: versions.length,
    },
    categories,
    artifacts: groups,
    _versions: versions,
  };
}

function isPortOpen(host, port, timeoutMs = 150) {
  return new Promise((resolve) => {
    const sock = net.createConnection({ host, port });
    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      sock.destroy();
      resolve(ok);
    };
    sock.setTimeout(timeoutMs, () => done(false));
    sock.once('connect', () => done(true));
    sock.once('error', () => done(false));
  });
}

function sendJson(res, status, payload) {
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  });
  res.end(JSON.stringify(payload, null, 2));
}

function sendText(res, status, text, type = 'text/plain; charset=utf-8') {
  res.writeHead(status, { 'Content-Type': type, 'X-Content-Type-Options': 'nosniff' });
  res.end(text);
}

function redirect(res, location) {
  res.writeHead(302, { Location: location, 'Cache-Control': 'no-store' });
  res.end(`Redirecting to ${location}\n`);
}

function filterArtifacts(reg, params) {
  const cat = (params.get('category') || '').trim().toLowerCase();
  const name = (params.get('name') || '').trim().toLowerCase();
  const tag = (params.get('tag') || '').trim().toLowerCase();
  const q = (params.get('q') || '').trim().toLowerCase();

  return reg.artifacts.filter((a) => {
    if (cat && a.category.toLowerCase() !== cat) return false;
    if (name && a.name.toLowerCase() !== name) return false;
    if (tag && !a.tags.some((t) => t.toLowerCase() === tag)) return false;
    if (q) {
      const hay = [
        a.category, a.category_label, a.name, a.title, a.description,
        ...a.tags,
        ...a.versions.flatMap((v) => [v.version, v.title, v.description, ...(v.pages || []).map((p) => `${p.file} ${p.title}`)]),
      ].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

async function resolveTargetUrl(item, opts = {}) {
  const prefer = opts.prefer || 'auto';
  const file = opts.file || '';
  if (file) {
    const clean = path.basename(file);
    return `/a/${encodeURIComponent(item.category)}/${encodeURIComponent(item.name)}/${encodeURIComponent(item.version)}/${encodeURIComponent(clean)}`;
  }
  if (item.kind === 'service' && item.service?.port && prefer !== 'static') {
    const svcHost = item.service.host || '127.0.0.1';
    const svcPort = Number(item.service.port);
    if (prefer === 'service' || (await isPortOpen(svcHost, svcPort))) {
      return `http://${svcHost}:${svcPort}/`;
    }
  }
  return item.static_url;
}

function renderIndexHtml() {
  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>AQH Artifacts 路由中心</title>
<style>
  :root {
    --bg: #f6f8fa; --surface: #ffffff; --border: #e2e8f0; --text: #0f172a;
    --muted: #64748b; --accent: #0f766e; --accent-soft: #ccfbf1; --accent-text: #115e59;
    --chip: #f1f5f9; --shadow: 0 1px 3px rgba(15,23,42,.06);
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0b1220; --surface: #111a2c; --border: #23304a; --text: #e2e8f0;
      --muted: #94a3b8; --accent: #14b8a6; --accent-soft: #134e4a; --accent-text: #99f6e4;
      --chip: #1e293b; --shadow: 0 1px 4px rgba(0,0,0,.35);
    }
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Segoe UI", sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
  header { background: var(--surface); border-bottom: 1px solid var(--border); padding: 20px 24px; position: sticky; top: 0; z-index: 10; }
  .wrap { max-width: 1240px; margin: 0 auto; }
  .head-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; }
  h1 { margin: 0; font-size: 20px; font-weight: 700; letter-spacing: -.01em; }
  .subtitle { color: var(--muted); font-size: 13px; margin-top: 2px; }
  .stats { display: flex; gap: 10px; flex-wrap: wrap; }
  .stat { background: var(--chip); border: 1px solid var(--border); border-radius: 8px; padding: 6px 12px; font-size: 12px; color: var(--muted); }
  .stat strong { color: var(--text); font-size: 14px; margin-right: 4px; }
  .toolbar { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 16px; align-items: center; }
  .search { flex: 1 1 280px; padding: 9px 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg); color: var(--text); font-size: 14px; }
  .tabs { display: flex; gap: 6px; flex-wrap: wrap; }
  .tab { border: 1px solid var(--border); background: var(--surface); color: var(--muted); padding: 7px 12px; border-radius: 999px; font-size: 13px; cursor: pointer; transition: .15s; }
  .tab.active, .tab:hover { border-color: var(--accent); color: var(--accent-text); background: var(--accent-soft); }
  main { padding: 22px 24px 48px; }
  .section { margin-bottom: 28px; }
  .section-title { font-size: 15px; font-weight: 700; margin: 0 0 12px; display: flex; align-items: center; gap: 8px; }
  .section-title span { color: var(--muted); font-weight: 400; font-size: 12px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 14px; }
  .card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 10px; }
  .card-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 8px; }
  .card-title { font-size: 15px; font-weight: 600; margin: 0; }
  .badge { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-text); white-space: nowrap; font-weight: 600; }
  .badge.svc { background: #dbeafe; color: #1d4ed8; }
  .desc { font-size: 13px; color: var(--muted); margin: 0; }
  .meta { font-size: 12px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 10px; }
  .tags { display: flex; flex-wrap: wrap; gap: 5px; }
  .tag { font-size: 11px; padding: 2px 7px; border-radius: 6px; background: var(--chip); color: var(--muted); }
  .actions { display: flex; gap: 8px; align-items: center; margin-top: auto; padding-top: 6px; border-top: 1px solid var(--border); }
  select { flex: 1; padding: 6px 8px; border: 1px solid var(--border); border-radius: 7px; background: var(--bg); color: var(--text); font-size: 12px; }
  .btn { text-decoration: none; background: var(--accent); color: #fff; padding: 7px 14px; border-radius: 7px; font-size: 13px; font-weight: 600; white-space: nowrap; }
  .btn:hover { opacity: .9; }
  .pages { font-size: 12px; background: var(--chip); border-radius: 8px; padding: 8px 10px; }
  .pages summary { cursor: pointer; color: var(--muted); font-weight: 500; }
  .pages ul { margin: 6px 0 0; padding-left: 16px; max-height: 160px; overflow: auto; }
  .pages li { margin: 3px 0; }
  .pages a { color: var(--accent); text-decoration: none; }
  .pages a:hover { text-decoration: underline; }
  .empty { text-align: center; padding: 48px 16px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="head-row">
      <div>
        <h1>AQH Artifacts 路由中心</h1>
        <div class="subtitle">按门类与版本集中管理可视化产物 · 统一查询与 redirect 微服务</div>
      </div>
      <div class="stats" id="stats"></div>
    </div>
    <div class="toolbar">
      <input class="search" id="q" type="search" placeholder="搜索名称、标题、描述、标签或子页面..." />
      <div class="tabs" id="tabs"></div>
    </div>
  </div>
</header>
<main class="wrap" id="app"></main>
<script>
const state = { data: null, category: 'all', q: '' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;' }[c]));

async function load() {
  const res = await fetch('/api/artifacts');
  state.data = await res.json();
  renderStats();
  renderTabs();
  renderList();
}

function renderStats() {
  const s = state.data.summary;
  document.getElementById('stats').innerHTML =
    '<div class="stat"><strong>' + s.categories + '</strong>门类</div>' +
    '<div class="stat"><strong>' + s.artifacts + '</strong>产物</div>' +
    '<div class="stat"><strong>' + s.versions + '</strong>版本</div>';
}

function renderTabs() {
  const tabs = [{ id: 'all', label: '全部', count: state.data.summary.artifacts }, ...state.data.categories];
  document.getElementById('tabs').innerHTML = tabs.map((t) =>
    '<button class="tab ' + (state.category === t.id ? 'active' : '') + '" data-cat="' + esc(t.id) + '">' +
    esc(t.label) + ' (' + t.count + ')</button>'
  ).join('');
  document.querySelectorAll('.tab').forEach((btn) => {
    btn.onclick = () => { state.category = btn.dataset.cat; renderTabs(); renderList(); };
  });
}

function renderList() {
  const q = state.q.trim().toLowerCase();
  const items = state.data.artifacts.filter((a) => {
    if (state.category !== 'all' && a.category !== state.category) return false;
    if (!q) return true;
    const hay = [a.category, a.category_label, a.name, a.title, a.description, ...a.tags,
      ...a.versions.flatMap((v) => [v.version, v.title, ...(v.pages || []).map((p) => p.file + ' ' + p.title)])
    ].join(' ').toLowerCase();
    return hay.includes(q);
  });

  const app = document.getElementById('app');
  if (!items.length) {
    app.innerHTML = '<div class="empty">未找到匹配的 artifact</div>';
    return;
  }

  const byCat = new Map();
  for (const item of items) {
    if (!byCat.has(item.category)) byCat.set(item.category, { label: item.category_label, items: [] });
    byCat.get(item.category).items.push(item);
  }

  app.innerHTML = Array.from(byCat.entries()).map(([catId, group]) => {
    const cards = group.items.map((a) => {
      const cardId = 'c_' + catId + '_' + a.name;
      const v0 = a.versions[0];
      const opts = a.versions.map((v, i) =>
        '<option value="' + esc(v.version) + '" ' + (i === 0 ? 'selected' : '') + '>' +
        esc(v.version) + (v.latest ? ' (最新)' : '') + (v.pages && v.pages.length > 1 ? ' · ' + v.pages.length + '页' : '') +
        '</option>'
      ).join('');
      const badgeClass = a.kind === 'service' ? 'badge svc' : 'badge';
      const badgeText = a.kind === 'service' ? '微服务 / 看板' : esc(a.category_label);
      const pagesHtml = renderPagesBlock(a.category, a.name, v0);
      return '<article class="card" id="' + esc(cardId) + '">' +
        '<div class="card-top"><h3 class="card-title">' + esc(a.title) + '</h3><span class="' + badgeClass + '">' + badgeText + '</span></div>' +
        '<p class="desc">' + esc(a.description || a.name) + '</p>' +
        '<div class="meta"><span>路径: ' + esc(a.category + '/' + a.name) + '</span>' +
        (a.updated_at ? '<span>更新: ' + esc(a.updated_at) + '</span>' : '') + '</div>' +
        '<div class="tags">' + a.tags.map((t) => '<span class="tag">' + esc(t) + '</span>').join('') + '</div>' +
        '<div class="pages-slot">' + pagesHtml + '</div>' +
        '<div class="actions">' +
          '<select class="ver-sel" data-cat="' + esc(a.category) + '" data-name="' + esc(a.name) + '">' + opts + '</select>' +
          '<a class="btn open-btn" target="_blank" rel="noopener" href="' + esc(v0.go_url) + '">打开</a>' +
        '</div>' +
      '</article>';
    }).join('');
    return '<section class="section"><h2 class="section-title">' + esc(group.label) + ' <span>(' + group.items.length + ')</span></h2><div class="grid">' + cards + '</div></section>';
  }).join('');

  document.querySelectorAll('.ver-sel').forEach((sel) => {
    sel.onchange = () => {
      const a = state.data.artifacts.find((x) => x.category === sel.dataset.cat && x.name === sel.dataset.name);
      const v = a?.versions.find((x) => x.version === sel.value);
      if (!v) return;
      const card = sel.closest('.card');
      card.querySelector('.open-btn').href = v.go_url;
      card.querySelector('.pages-slot').innerHTML = renderPagesBlock(a.category, a.name, v);
    };
  });
}

function renderPagesBlock(cat, name, v) {
  if (!v.pages || v.pages.length <= 1) return '';
  const lis = v.pages.map((p) =>
    '<li><a target="_blank" rel="noopener" href="/go/' + encodeURIComponent(cat) + '/' + encodeURIComponent(name) + '/' + encodeURIComponent(v.version) + '?file=' + encodeURIComponent(p.file) + '">' +
    esc(p.title || p.file) + '</a> <span style="opacity:.65">(' + esc(p.file) + ')</span></li>'
  ).join('');
  return '<details class="pages"><summary>包含 ' + v.pages.length + ' 个页面（展开直达）</summary><ul>' + lis + '</ul></details>';
}

document.getElementById('q').oninput = (e) => { state.q = e.target.value; renderList(); };
load();
</script>
</body>
</html>`;
}

if (process.argv.includes('--check')) {
  const reg = scanRegistry();
  console.log(`✓ Artifacts 注册表扫描完成: ${reg.summary.categories} 门类 / ${reg.summary.artifacts} 产物 / ${reg.summary.versions} 版本`);
  for (const a of reg.artifacts) {
    console.log(`  - [${a.category}] ${a.name}: ${a.versions.map((v) => v.version).join(', ')} (默认: ${a.latest_version})`);
  }
  process.exit(0);
}

const server = http.createServer(async (req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    return sendText(res, 405, '只读路由服务');
  }

  let parsedUrl;
  try {
    parsedUrl = new URL(req.url, `http://${HOST}:${PORT}`);
  } catch {
    return sendText(res, 400, 'Bad URL');
  }

  const pathname = decodeURIComponent(parsedUrl.pathname);

  if (pathname === '/' || pathname === '/index.html') {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-cache' });
    return res.end(req.method === 'HEAD' ? '' : renderIndexHtml());
  }

  if (pathname === '/health') {
    const reg = scanRegistry();
    return sendJson(res, 200, { status: 'ok', host: HOST, port: PORT, ...reg.summary, scanned_at: reg.scanned_at });
  }

  if (pathname === '/api/artifacts') {
    const reg = scanRegistry();
    const filtered = filterArtifacts(reg, parsedUrl.searchParams);
    return sendJson(res, 200, {
      scanned_at: reg.scanned_at,
      summary: {
        categories: reg.summary.categories,
        artifacts: filtered.length,
        versions: filtered.reduce((acc, a) => acc + a.versions.length, 0),
      },
      categories: reg.categories,
      artifacts: filtered,
    });
  }

  if (pathname === '/api/resolve') {
    const reg = scanRegistry();
    const cat = parsedUrl.searchParams.get('category');
    const name = parsedUrl.searchParams.get('name');
    const ver = parsedUrl.searchParams.get('version');
    const file = parsedUrl.searchParams.get('file') || '';
    const prefer = parsedUrl.searchParams.get('prefer') || 'auto';

    let match = null;
    if (cat && name) {
      const grp = reg.artifacts.find((a) => a.category === cat && a.name === name);
      if (grp) {
        const chosenVer = ver || grp.latest_version;
        match = reg._versions.find((v) => v.category === cat && v.name === name && v.version === chosenVer) || null;
      }
    } else if (name) {
      const grps = reg.artifacts.filter((a) => a.name === name);
      if (grps.length === 1) {
        const grp = grps[0];
        const chosenVer = ver || grp.latest_version;
        match = reg._versions.find((v) => v.category === grp.category && v.name === grp.name && v.version === chosenVer) || null;
      }
    }
    if (!match) return sendJson(res, 404, { error: 'artifact not found' });
    const target = await resolveTargetUrl(match, { prefer, file });
    const { dir, ...pub } = match;
    return sendJson(res, 200, { target, artifact: pub });
  }

  // /go/<category>/<name>[/<version>] 或 /go/<name>
  if (pathname.startsWith('/go/')) {
    const parts = pathname.slice(4).split('/').filter(Boolean);
    const reg = scanRegistry();
    const file = parsedUrl.searchParams.get('file') || '';
    const prefer = parsedUrl.searchParams.get('prefer') || 'auto';

    let match = null;
    if (parts.length === 1) {
      const grps = reg.artifacts.filter((a) => a.name === parts[0]);
      if (grps.length === 1) {
        const grp = grps[0];
        match = reg._versions.find((v) => v.category === grp.category && v.name === grp.name && v.version === grp.latest_version);
      }
    } else if (parts.length >= 2) {
      const [cat, name, ver] = parts;
      const grp = reg.artifacts.find((a) => a.category === cat && a.name === name);
      if (grp) {
        const chosenVer = ver || grp.latest_version;
        match = reg._versions.find((v) => v.category === cat && v.name === name && v.version === chosenVer);
      }
    }

    if (!match) {
      return sendJson(res, 404, { error: 'artifact not found', path: pathname });
    }
    const target = await resolveTargetUrl(match, { prefer, file });
    return redirect(res, target);
  }

  // /a/<category>/<name>/<version>/[subpath...]
  if (pathname.startsWith('/a/')) {
    const rest = pathname.slice(3);
    const parts = rest.split('/');
    if (parts.length < 3 || !parts[0] || !parts[1] || !parts[2]) {
      return sendText(res, 404, 'Not found');
    }
    const [cat, name, ver, ...subParts] = parts;
    const baseDir = path.resolve(ARTIFACTS_ROOT, cat, name, ver);
    if (!baseDir.startsWith(ARTIFACTS_ROOT + path.sep) || !fs.existsSync(baseDir)) {
      return sendText(res, 404, 'Not found');
    }
    if (subParts.length === 0 || (subParts.length === 1 && subParts[0] === '')) {
      let entry = 'index.html';
      try {
        const meta = JSON.parse(fs.readFileSync(path.join(baseDir, 'artifact.json'), 'utf8'));
        if (meta.entry) entry = meta.entry;
      } catch { /* fallback */ }
      return redirect(res, `/a/${encodeURIComponent(cat)}/${encodeURIComponent(name)}/${encodeURIComponent(ver)}/${encodeURIComponent(entry)}`);
    }

    const rel = path.normalize(subParts.join('/')).replace(/^([/\\])+/, '');
    if (rel.includes('..')) return sendText(res, 403, 'Forbidden');
    const filePath = path.resolve(baseDir, rel);
    if (!filePath.startsWith(baseDir + path.sep)) return sendText(res, 403, 'Forbidden');

    fs.stat(filePath, (err, st) => {
      if (err || !st.isFile()) return sendText(res, 404, 'File not found');
      const ext = path.extname(filePath).toLowerCase();
      const mime = MIME_TYPES[ext] || 'application/octet-stream';
      res.writeHead(200, {
        'Content-Type': mime,
        'Cache-Control': ext === '.json' ? 'no-store' : 'no-cache',
        'X-Content-Type-Options': 'nosniff',
      });
      if (req.method === 'HEAD') return res.end();
      fs.createReadStream(filePath).pipe(res);
    });
    return;
  }

  return sendText(res, 404, 'Not found');
});

server.on('error', (err) => {
  console.error(err.code === 'EADDRINUSE' ? `端口 ${PORT} 已被占用` : err.message);
  process.exit(1);
});

server.listen(PORT, HOST, () => {
  const reg = scanRegistry();
  console.log(`AQH Artifacts 路由微服务已启动: http://${HOST}:${PORT}/`);
  console.log(`已索引: ${reg.summary.categories} 门类 / ${reg.summary.artifacts} 产物 / ${reg.summary.versions} 版本`);
});
