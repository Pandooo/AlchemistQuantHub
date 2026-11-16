# elliott_wave_weibo / exploration

> 上级: [SPEC.md](../SPEC.md) · [manifest.json](../manifest.json) · 方法论归纳 [rounds/r1/METHOD.md](../rounds/r1/METHOD.md) · 报告 `rounds/r3/report.html` (artifact J8BnzoULiY8cmdp6HW5gex)

微博 @波浪理论学习 波浪方法的检验代码。所有脚本**在项目根运行** (MatrixAdapter 按相对路径解析 `.data/matrix`)。
行情只经 MatrixAdapter 读 AQH matrix, 不写任何 matrix / cache; 产物落本目录 `data/` (不入 git)。

## 运行顺序

| # | 脚本 | 作用 | 产物 |
|---|---|---|---|
| 0 | `tools/ocr_vision.swift` | macOS Vision OCR (编译: `swiftc -O ocr_vision.swift -o bin/ocr_vision`); 批处理入口见 `logs/runs/ew_ocr_run.sh` | `.data/weibo_cache/波浪理论学习/images_ocr.jsonl` |
| 1 | `px.py` | 读 matrix → 统一 OHLC 快照; 美股拆股因子跳变对齐 (`align_split_factor`); 发帖时点 → bar 映射 (`locate`) | `data/px_snapshot.parquet` |
| 2 | `levels.py` | 正文 + OCR → 点位表 (目标/监测点/支撑/压力/区间/极限/显式比例), 事后宣称打标 | `data/levels.parquet` |
| 3 | `eval_blogger.py` | r1: 目标触及 vs 历史/GBM 基准; 越线后取号超额 vs 随机点位; 方向判断 | `data/eval_{touch,lines,direction}.parquet` |
| 4 | `eval_robust.py` | r1 稳健性: 同窗镜像对照 + 「标的×月」块自助 | `data/eval_touch_robust.parquet` |
| 5 | `fib_reverse.py` | r2: 宽松斐波那契反推 + 随机扰动对照 | `data/fib_reverse.parquet` |
| 6 | `compare_algo.py` | r2: 收紧反推; 算法在博主同一时刻自出目标, loss 与方向一致率 | `data/{fib_tight,compare_algo}.parquet` |
| 7 | `bt_wave.py` | r3: 「买 2 浪回撤」12 组网格 vs 同几何随机对照 | `data/bt_wave_{trades.parquet,summary.csv}` |
| 8 | (对话内脚本, 结果已存) | r3: 逐笔收益拆漂移 / 择时 / 市场 β | `data/bt_decompose.parquet` |
| 9 | `report_build.py` + `report_template.html` | 汇总报告 (内联 SVG, 数字现读), 含 sr_breakout_stat 延伸章节 | `../rounds/r3/report.html` |

一键链 (1→7): `logs/runs/ew_research_chain.sh`。

## 其他目录

- `corpus/`: 2023-12 起帖子精简文本 + 4 段切分 (子代理抽取输入)
- `extract/`: 4 段子代理抽取结果 —— `predictions_part*.jsonl` (1,197 条判断) 与 `method_notes_part*.md` (方法论原话证据)
- `wave_engine.py`: 因果多浪级 ZigZag、斐波那契匹配、艾略特硬规则检查 (sr_breakout_stat 复用)
- `export_aqh_prices.py`: 早期 (Linux 虚拟机阶段) 的 CSV 导出脚本, 已被 `px.py` 取代, 保留作记录

## 已知坑

- 博主「指数」= 比特币, 点位按 BTC/10 书写 (`px.BLOGGER_SCALE`)
- 美股读 clean 层: 池层 mdl 依赖 gild 校验, 只到 2026-08-25; 研究区间到 2026-11-13 只能用 clean
- clean 拆股因子跳变日错位已于 2026-11-16 在平台层修复并重建 (`matrix/fmp/us_acs_quote_clean.py`, 代码尚未提交); 修复后 `align_split_factor` 退化为空操作, 快照 `px_snapshot.parquet` 是修复前用对齐后的数据生成的, 两者一致
