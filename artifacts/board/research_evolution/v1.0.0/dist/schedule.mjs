// 研究试验看板 — 常驻定时: 启动即跑一次 update, 之后按 frame.json#schedule.interval_minutes 循环; 每次后跑 push。
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { PROJECT_ROOT, RUNTIME_DIR, readConfig, log, ensureRuntime } from './_common.mjs';

const cfg = readConfig();
const minutes = Math.max(1, Number(cfg.schedule?.interval_minutes || 10));
const PY = path.join(PROJECT_ROOT, '.venv', 'bin', 'python3');
const SCRIPT = path.join('artifacts', 'board', 'research_evolution', 'v1.0.0', 'pipeline', 'update.py');
let running = false;

function run(cmd, args, opts) {
  return new Promise((resolve) => {
    const p = spawn(cmd, args, { ...opts, stdio: ['ignore', 'pipe', 'pipe'] });
    let out = '';
    p.stdout.on('data', (d) => { out += d; });
    p.stderr.on('data', (d) => { out += d; });
    p.on('close', (code) => resolve({ code, out: out.trim() }));
  });
}

async function tick() {
  if (running) { log('schedule.log', '上一轮 update 仍在运行, 跳过本轮'); return; }
  running = true;
  try {
    const r = await run(PY, [SCRIPT], { cwd: PROJECT_ROOT });
    log('schedule.log', `update rc=${r.code} ${r.out.split('\n').slice(-3).join(' | ')}`);
    const p = await run(process.execPath, [path.join('dist', 'push.mjs')], { cwd: path.resolve(RUNTIME_DIR, '..') });
    if (p.out) log('schedule.log', `push rc=${p.code} ${p.out}`);
  } finally {
    running = false;
  }
}

ensureRuntime();
fs.writeFileSync(path.join(RUNTIME_DIR, 'schedule.pid'), String(process.pid));
log('schedule.log', `定时启动: 每 ${minutes} 分钟 update 一次`);
await tick();
setInterval(tick, minutes * 60 * 1000);
const stop = () => { try { fs.unlinkSync(path.join(RUNTIME_DIR, 'schedule.pid')); } catch { /* ignore */ } process.exit(0); };
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
