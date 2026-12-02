// 研究试验看板 — 服务 / 定时 / 检查脚本的公共件 (只用 Node 内置模块)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const FRAME_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const PROJECT_ROOT = path.resolve(FRAME_DIR, '..', '..');
export const RUNTIME_DIR = path.join(FRAME_DIR, '.runtime');
export const DATA_DIR = path.join(FRAME_DIR, 'assets', 'data');

export function readConfig() {
  return JSON.parse(fs.readFileSync(path.join(FRAME_DIR, 'frame.json'), 'utf8'));
}

export function ensureRuntime() {
  fs.mkdirSync(RUNTIME_DIR, { recursive: true });
}

export function log(file, msg) {
  ensureRuntime();
  const line = `[${new Date().toISOString()}] ${msg}\n`;
  fs.appendFileSync(path.join(RUNTIME_DIR, file), line);
  process.stdout.write(line);
}
