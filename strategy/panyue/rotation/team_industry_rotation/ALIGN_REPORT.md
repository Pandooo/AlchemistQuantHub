# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 最新轮次: r10
> 状态: data_vendor_gap_not_standard_ready

最新完整报告:

- `rounds/r10/ALIGN_REPORT.md`
- `rounds/r9/ALIGN_REPORT.md`
- `rounds/r8/ALIGN_REPORT.md`
- `rounds/r7/ALIGN_REPORT.md`
- `rounds/r7/diagnostics/DIAGNOSTICS_REPORT.md`

## 结论

r7 已按用户确认的“公募主动权益基金 = 股票型、灵活配置型、偏股混合型”修复基金池，并按 `maincode` 合并重复份额。r8 拆解基金 T 因子中间层后发现反向对齐现象。r9 已按用户要求重读原文 p20-p22/p36，不根据结果推测符号；源文明确支持当前 `delta_w`、`SH_T`、`W_{T-1}` 和 MA3 的方向定义，不支持直接改符号。r10 进一步审计数据等价性：Gild Q2/Q4 全持仓与当前前十大输入差异很大，但只读全持仓替代口径的 p36 Spearman 仍为 -0.8922，较 r8 当前 -0.8079 更反向；本地 Wind 相关 raw 仅有 2026 分区，缺全历史。当前不能 standard 入库。

| 项目 | r7 结果 |
|---|---:|
| 候选基金份额 | 10,146 |
| `maincode` 合并后基金 | 5,704 |
| 实际持仓计算基金 | 5,401 |
| 基金 T 分数基金数 | 5,272 |
| 行业 T 非空记录 | 2,488 |
| 策略三年化收益 | 5.18% |
| 策略三年化超额 | -3.57% |
| 策略三 top3 多空年化 | -7.07% |
| 策略三 2023 以来多空年化 | -6.42% |
| 基金因子 IC | -0.0026 |
| p36 基金截面 Spearman | -0.8079 |
| `delta_w` only p36 Spearman | 0.8905 |
| 反转 final sign p36 Spearman | 0.8079 |
| r10 Q2/Q4 全持仓替代 p36 Spearman | -0.8922 |
| r10 Q2/Q4 全持仓替代 MAE | 14.11 |
| 本地 Wind `cn_eq_stock_valinfo` 覆盖 | 2026-01-01 至 2026-06-03 |
| 本地 Wind `cn_fund_stock_portfolio` 覆盖 | 2026-01-05 至 2026-05-29 |

## 当前判断

- 基金池污染已修复, 但不是策略三偏差的主因。
- Gild `invest_style_name` 没有直接“偏股”标签, 当前以“积极配置/行业混合”映射偏股混合型。
- r8 显示 `delta_w` 方向本身与 p36 高度一致, 但乘上当前基金 T 分数后几乎完全反向。
- 但 r9 源文重读确认: p20 明确加仓为正、减仓为负; p21 明确 `SH_T = 重仓基金数量占比 - 流通市值占比`; p22 明确基金因子越大基金得分越高。因此不能用 r8 结果反向修改公式。
- r10 确认 Gild Q2/Q4 全持仓是实质覆盖缺口，但单独补这个口径不能解释策略三反向问题。
- 本地 Wind `S_DQ_MV` 和 `ChinaMutualFundStockPortfolio` 只有 2026 分区，不能支撑严格复现全历史回测。
- 当前策略三在披露日即可读取 signal，而原文 p21 示例显示 2026Q1 披露日 2026-04-22、样本日 2026-04-23，后续如继续施工应补 next-trading-day 可见性。

## 下一步

保持 SPEC 符号不变。若继续严格复现策略三，需要先在授权环境导出 Wind 全历史:

```bash
python3 wind_export.py --only eod_derivative fund_basic fund_stock_portfolio --year-start 2001 --year-end 2026
```

回收后再构建 Wind `S_DQ_MV` 和 Wind 基金股票持仓的 matrix 变体，并修正披露日后一交易日可见性。未完成前，策略三标记为 source-formula-consistent but data/vendor-not-reproducible，保持 not standard-ready。
