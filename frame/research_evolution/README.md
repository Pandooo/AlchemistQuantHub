> 规范: [[quant_core/evolution/README|研究试验记录]] · [[frame/README|frame 规范 §13 全局研究过程看板]]

# 研究试验看板 (research_evolution)

全局研究过程看板 (frame 规范 §13 的例外类型, 用户 2026-12-02 裁定): 跨全部 factor / strategy 研究, 展示每个研究的试验树 ——
每次试验 (r[N] 与 r[N][X]) 从哪个版本出发、为什么做、改了什么、口径、指标、判定、一句话结论; 初心与目标变化; 主线; 防偏离提示 (软提示)。

| 页面 | 内容 |
|---|---|
| `index.html` 总览 | 每个研究一张卡: 初心、目标是否变更、主线末端与主指标 vs 目标、判定分布、进行中数、提示数、最近动作 |
| `project.html?p=<研究路径>` | 一句话现状 → 初心与目标 (含目标变化) → 防偏离提示 → 试验树 (画布: 拖动平移, 滚轮 / 双指滑动平移, ⌘/Ctrl + 滚轮或捏合缩放, 适配全图 / 定位主线末端, 分支可折叠, 点节点看详情) → 主线主指标走势 → 同口径比较 → 全部试验表 |

## 数据

- 输入: 统一状态库 `research_ledger` 汇总表 (事实源是各研究目录的 `EVOLUTION.jsonl`, 只经 `python -m quant_core.evolution` 写入)。
- `npm run update` → `pipeline/update.py`: 先从文件刷新汇总表, 再写 `assets/data/board.json` 与 `_built.json` (不入 git)。
- 不封板、不对账: 这是实时视图; frame_version 只随页面与展示口径变。

## 命令 (在本目录执行)

```bash
npm run update     # 刷新页面数据
npm start          # 起本地服务 http://127.0.0.1:8800/
npm run schedule   # 常驻定时: 每 10 分钟 update 一次
npm run check      # 检查页面数据、文件、端口
```

无 npm 依赖, 不需要 `npm install`; Python 用项目的 `.venv/bin/python3`。

## 文件

`frame.json` 配置 · `package.json` 命令 · `index.html` / `project.html` 页面 · `dist/board.js` 前端 (原生 SVG, 无外部库) ·
`dist/server.mjs` 只读服务 · `dist/schedule.mjs` 定时 · `dist/check.mjs` 检查 · `dist/push.mjs` 推送 (当前只本地, 空) ·
`assets/style.css` 样式 (亮 / 暗) · `pipeline/update.py` 数据生成 · `.runtime/` 日志与进程号 (不入 git)。
