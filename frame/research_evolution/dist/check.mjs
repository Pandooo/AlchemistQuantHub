// 研究试验看板 — 检查: 页面数据是否存在且新鲜、数据生成脚本在、页面引用的文件都在、端口是否空闲。
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { FRAME_DIR, DATA_DIR, readConfig } from './_common.mjs';

const cfg = readConfig();
const problems = [];
const ok = [];

for (const f of ['index.html', 'project.html', 'dist/board.js', 'assets/style.css', 'pipeline/update.py']) {
  (fs.existsSync(path.join(FRAME_DIR, f)) ? ok : problems).push(`文件 ${f}`);
}
try {
  const built = JSON.parse(fs.readFileSync(path.join(DATA_DIR, '_built.json'), 'utf8'));
  const ageMin = (Date.now() - Date.parse(built.built_at)) / 60000;
  const limit = 3 * Number(cfg.schedule?.interval_minutes || 10);
  (ageMin <= limit ? ok : problems).push(`页面数据 ${built.projects} 个研究 / ${built.nodes} 个试验, 构建于 ${Math.round(ageMin)} 分钟前`);
  JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'board.json'), 'utf8'));
} catch (e) {
  problems.push(`页面数据缺失或损坏 (${e.message}); 先 npm run update`);
}

const port = Number(cfg.service.port);
const free = await new Promise((resolve) => {
  const s = net.createServer().once('error', () => resolve(false)).once('listening', () => s.close(() => resolve(true)));
  s.listen(port, cfg.service.host || '127.0.0.1');
});
ok.push(`端口 ${port} ${free ? '空闲' : '已占用 (若是本看板的服务在运行则正常)'}`);

for (const m of ok) console.log(`✓ ${m}`);
for (const m of problems) console.log(`✗ ${m}`);
process.exit(problems.length ? 1 : 0);
