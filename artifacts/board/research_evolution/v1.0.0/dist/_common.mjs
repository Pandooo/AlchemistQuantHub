// 研究试验看板 — 服务 / 定时 / 检查脚本的公共件 (只用 Node 内置模块)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ARTIFACT_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const FRAME_DIR = ARTIFACT_DIR;
export const PROJECT_ROOT = path.resolve(ARTIFACT_DIR, '..', '..', '..', '..');
export const RUNTIME_DIR = path.join(ARTIFACT_DIR, '.runtime');
export const DATA_DIR = path.join(ARTIFACT_DIR, 'assets', 'data');

export function readConfig() {
  return JSON.parse(fs.readFileSync(path.join(ARTIFACT_DIR, 'artifact.json'), 'utf8'));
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
