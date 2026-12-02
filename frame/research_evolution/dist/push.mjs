// 研究试验看板 — 推送: 当前只做本地 (frame/README.md §8), targets 为空即跳过。
import { readConfig } from './_common.mjs';

const targets = readConfig().push?.targets || [];
if (!targets.length) process.exit(0);
console.log(`推送目标 ${targets.length} 个, 但推送尚未实现 (外部目标待用户确定)`);
process.exit(0);
