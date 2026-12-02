// 研究试验看板 — 只读微服务: 提供页面与 assets/, 以及 /api/meta。页面上不触发计算。
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { FRAME_DIR, RUNTIME_DIR, DATA_DIR, readConfig, ensureRuntime } from './_common.mjs';

const cfg = readConfig();
const port = Number(process.env.PORT || cfg.service.port);
const host = cfg.service.host || '127.0.0.1';
const TYPES = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png',
  '.ico': 'image/x-icon',
};
const PAGES = new Set(['index.html', 'project.html']);
const PUBLIC_DIRS = new Set(['dist', 'assets']);

function send(res, code, body, type = 'text/plain; charset=utf-8', extra = {}) {
  res.writeHead(code, { 'Content-Type': type, 'X-Content-Type-Options': 'nosniff', ...extra });
  res.end(body);
}

const server = http.createServer((req, res) => {
  if (req.method !== 'GET' && req.method !== 'HEAD') return send(res, 405, '只读服务');
  let pathname;
  try { pathname = decodeURIComponent(new URL(req.url, 'http://x').pathname); } catch { return send(res, 400, 'bad url'); }
  if (pathname === '/' || pathname === '') pathname = '/index.html';
  if (pathname === '/api/meta') {
    let built = null;
    try { built = JSON.parse(fs.readFileSync(path.join(DATA_DIR, '_built.json'), 'utf8')); } catch { /* 尚未 update */ }
    return send(res, 200, JSON.stringify({ frame: cfg, built }), TYPES['.json'], { 'Cache-Control': 'no-store' });
  }
  const rel = path.normalize(pathname).replace(/^([/\\])+/, '');
  const first = rel.split(path.sep)[0];
  if (!(PAGES.has(rel) || PUBLIC_DIRS.has(first)) || rel.includes('..')) return send(res, 404, 'not found');
  const file = path.join(FRAME_DIR, rel);
  if (!file.startsWith(FRAME_DIR + path.sep)) return send(res, 404, 'not found');
  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) return send(res, 404, 'not found');
    const type = TYPES[path.extname(file)] || 'application/octet-stream';
    const cache = file.startsWith(DATA_DIR) ? 'no-store' : 'no-cache';
    res.writeHead(200, { 'Content-Type': type, 'Cache-Control': cache, 'X-Content-Type-Options': 'nosniff' });
    if (req.method === 'HEAD') return res.end();
    fs.createReadStream(file).pipe(res);
  });
});

server.on('error', (e) => {
  console.error(e.code === 'EADDRINUSE' ? `端口 ${port} 已被占用 (npm run check 可查)` : e.message);
  process.exit(1);
});
server.listen(port, host, () => {
  ensureRuntime();
  fs.writeFileSync(path.join(RUNTIME_DIR, 'server.pid'), String(process.pid));
  console.log(`研究试验看板: http://${host}:${port}/  (数据: npm run update / npm run schedule)`);
});
const stop = () => { try { fs.unlinkSync(path.join(RUNTIME_DIR, 'server.pid')); } catch { /* ignore */ } process.exit(0); };
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
