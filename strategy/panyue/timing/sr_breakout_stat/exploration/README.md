# sr_breakout_stat / exploration

> 上级: [SPEC.md](../SPEC.md) · [manifest.json](../manifest.json) · 汇总报告第 8 节: `../../elliott_wave_weibo/rounds/r3/report.html` (artifact J8BnzoULiY8cmdp6HW5gex)

画线突破 (趋势线 / 通道箱体 / 三角楔形) 的事件研究。**在项目根运行**:

```bash
.venv/bin/python3 strategy/panyue/timing/sr_breakout_stat/exploration/sr_events.py
```

约 2 分钟, 峰值内存约 3 GB (加载池层 7,042 列收盘与成交量)。

## 依赖

- `strategy/panyue/timing/elliott_wave_weibo/exploration/wave_engine.py` (因果 ZigZag) 与 `px.py` (非股票资产快照)
- 美股: 池层 `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume,total_return_adj_factor,is_active,chain_index}`

## 产物 (`data/`, 不入 git)

| 文件 | 内容 |
|---|---|
| `sr_events.parquet` | 172,724 个事件: 标的段 / 日期 / 形态 typ+sub / 方向 / 线价 / 尺度 / 5 天内回到线内 / 5·20·60 根取号收益 (s) / 减漂移 (x) / 美股减等权市场 (mx) |
| `sr_summary.csv` | 按 (域, 形态, 子类, 方向, 持有期) 汇总: 均值、按周聚类 95% 区间、胜率、假突破率 |

## 设计要点

- 美股域不用标普成分 (列键是 gild chain_id, 与池层 ticker 不同轴), 改为每月按上月末 60 日成交额中位数取前 500 (含退市, 时点正确)
- ticker 换主体 (`chain_index` 变化) 处切段, 不跨段算收益
- 对照组 D20 (20 日新高低) / SW (越过前高前低) 与画线同一套结果口径
