# R4 对齐报告

## 对齐对象

- 候选：`weekly_r4_alpha8_risk8`（alpha/risk = 8/8）。
- 基准：R3 `weekly_r3_server_aligned`（alpha/risk = 16/16）。
- 唯一算法差异：ASTGNN alpha/risk 打分头由 16/16 改为 8/8；数据、标签、损失、训练窗口、seed、FP32、P13 时点与费率均保持一致。

## 训练与推理门禁

| 门禁 | 结果 |
|---|---:|
| 正式 checkpoint | 50/50 |
| resume | 0 |
| serving score | 50/50 |
| serving weak | 50/50（lastdim=16） |
| formal | 1/1（仅 2018-2026） |
| daily / intraday / Stage-2 | 0（按 SPEC 禁止） |

结论：R4 lineage、头宽与正式年份边界均通过；未发现超出 16/16→8/8 的算法漂移。

## 比较口径

- 只新跑 R4 monthly/weekly 两项；R3 monthly/weekly 从已完成的 `stage1_weekly_ensemble/native` 只读复用。
- 两者使用相同日期轴、finite mask、P13 T+1 close 与单边 0.0015 费率。
- 输出不包含等权/市场 benchmark 或 excess 字段。
- 完成坐标 4 个、R4 新执行 2 个、R3 复用 2 个、相对比较 2 个；37 个正式比较文件与 2 个 `_SUCCESS.json` 均在云端通过门禁。

## 结论

8/8 头在本次同口径对比中没有形成决定性统计优势：monthly 年化与 Sharpe 略高、IC/ICIR 略低；weekly 指标基本持平。paired daily return 的描述性 95% CI 两个频率均跨 0。详细数字见 `BACKTEST_REPORT.md`。
