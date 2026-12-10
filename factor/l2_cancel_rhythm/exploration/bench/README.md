# 因子工作台 (撤单因子 20 组筛选页)

用户 2026-09-21 要求: TWAP 与 VWAP 两个口径池分列, 表格按指标排序, 点行切换时序图 (净值 / 分组 / IC), 自己挑因子。

| 文件 | 作用 |
|---|---|
| `bench_export.py` | 读 r65 (全市场 20 组) / r66 (中证1000 20 组) 全部已回测因子 → `logs/runs/bench_data.json` (日期轴共享 + 净值 ×1000 整数, 约 110 个日期点) |
| `bench_template.html` | 页面模板, 数据占位符 `DATA_BLOB` |
| `bench_build.py` | 注入数据 → `logs/runs/bench.html`, 发布为 artifact |

```bash
.venv/bin/python3 logs/runs/bench_export.py && .venv/bin/python3 logs/runs/bench_build.py
```

补因子: 把 score 软链进 `rounds/r65|r66/factors/<code>/`, 跑
`logs/runs/sweep_bt.py --round-dir rounds/r65 --universe all_market --n-groups 20 --prefix L2C`, 再重跑上面两步。
