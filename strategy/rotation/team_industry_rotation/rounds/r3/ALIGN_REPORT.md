# ALIGN REPORT - TEAM行业轮动三策略复现

> 生成日期: 2026-06-03
> 模式: full
> 审计模式: 标准审计 + 基金 T 数据构建复核
> Round: r3
> SPEC 版本: 0.1.0
> 原始来源: TEAM行业轮动策略：四主体行为解构与信号合成 (天风证券)

## §0 概览

r3 在 r2 基础上修复了 Gild `cn_fund_portfolio` 衍生管线的无歧义清洗问题: `serialnumber <= 10` 与 `investtype in (1,2)`。三只策略交易代码未修改, 未做终态绩效调参。

结论: **not standard-ready**。趋势层通过; 拥挤度、财报景气、基金 T 仍需迭代。基金 T 的最新 p36 锚点显示强反向, 但原文公式明确, 不能由 agent 直接把最终行业 T 分数取负。

## §3 结果差距审查

### §3.1 终态指标锚点

| 锚点 | 原文值 | r3 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| A4 策略一年化收益 | 17.03% | 10.07% | -6.96pp | below |
| A5 策略一年化超额 | 8.75% | 2.08% | -6.67pp | below |
| A6 策略一超额最大回撤 | -20.72% | -31.56% | 更深 10.84pp | below/worse |
| A7 策略二年化收益 | 18.05% | 11.90% | -6.15pp | below |
| A8 策略二年化超额 | 9.77% | 3.78% | -5.99pp | below |
| A9 策略二信息比率 | 1.19 | 0.4402 | -63.0% | below |
| A10 策略三 top3 多头年化超额 | 9.81% | -3.64% | 方向相反 | flag |
| A11 策略三 top3-bottom3 多空年化 | 13.75% | -4.77% | 方向相反 | flag |
| A12 策略三 2023 以来多空年化 | 16.34% | -3.06% | 方向相反 | flag |

### §3.2 单因子/二因子诊断锚点

| 锚点 | 原文值 | r3 实际 | 偏差 | 判定 |
|---|---:|---:|---:|---|
| A1 趋势 top5-bottom5 多空年化 | 9.43% | 9.27% | -0.16pp | within |
| A2 拥挤度 top5-bottom5 多空年化 | 4.11% | -2.18% | 方向相反 | flag |
| A3 趋势+拥挤二维多空年化 | 11.82% | 9.26% | -2.56pp | below |

### §3.3 p36 最新截面排名

| 字段 | r3 MAE | r3 Spearman | 判定 |
|---|---:|---:|---|
| trend | 1.7857 | 0.9622 | within |
| crowd | 4.1429 | 0.7553 | rank within, return fail |
| financial | 7.5357 | 0.3354 | flag |
| composite | 5.9286 | 0.5326 | below |
| fund | 13.1429 | -0.8139 | flag |

### §3.4 基金 T 数据构建复核

| 诊断 | 结果 | 结论 |
|---|---|---|
| 当前行业 T 分数 vs p36 fund | Spearman -0.8139, MAE 13.1429 | 强反向 |
| 最终行业 T 分数整体取负 | Spearman 0.8139, MAE 3.0000 | 可显著贴近 p36, 但与原文公式方向冲突 |
| `serialnumber <= 10` | Spearman 仍 -0.8139 | 必要清洗, 不是主因 |
| `investtype in (1,2)` | Spearman 仍 -0.8139 | 不是主因 |
| Q2/Q4 使用全持仓局部诊断 | Spearman -0.8358 | 不解决方向 |
| `fund_change_threshold` 从 0 到 0.05 变体 | Spearman -0.81 到 -0.92 | 阈值不是主因 |
| 当前基金分数 vs 上一期基金分数映射 | 均为负相关 | 滞后选择不是主因 |

原文 p20-p22 明确给出:
- `SHT = 重仓基金数量占比 - 流通市值占比`
- `IFL_T = MA3{W_{T-1} × ΔSHT}`
- `delta_w`: 加仓 +1, 减仓 -1
- `industry_factor = mean(delta_w × FundScore)`

因此 r3 不直接取负。该项进入用户 checkpoint: 若用户确认以 p36 最新锚点优先, 可在下一轮 SPEC 标注为“报告图表方向校准”并重建行业 T 矩阵; 若坚持公式文本优先, 策略三保持 blocked, 继续查 Wind/Gild 供应商口径差异。

## §4 SPEC 审计

`check_spec_params.py` 解析 49 个参数。r3 未新增策略参数, 未修改 `financial_ema_span=15` / `analyst_ma_window=7`。

`check_impl_details.py` 仍提示若干通用维度为部分覆盖, 其中与本轮结论相关的是:
- 拥挤度三项历史口径仍需拆解。
- 财报景气 ROE/净利/营收三项仍需继续对齐 p36。
- 基金 T 的公式文本与图表锚点存在冲突。

## §5 引擎合规

| 检查项 | 结果 |
|---|---|
| backtest artifacts | PASS, 3/3 strategies complete |
| fitting behavior | 0 findings |
| BacktestEngineGuard | 合规, 扫描 1 个运行时策略文件, 0 违规 |
| matrix 水位 | `ricequant_cn_eq_stock_turnover_1d_month` raw watermark 2026-06-02 > matrix 2026-06-01; 当前回测结束 2026-05-22, standard 前需刷新 |

## §7 综合结论

r3 full align 判定为 **blocked_at_formula_checkpoint**:

1. 趋势层基本复现, 不再调趋势。
2. 拥挤度 A2 方向相反, 策略一/二仍不通过。
3. 财报/综合景气 p36 对齐不足, 策略一/二仍不通过。
4. 基金 T 的 p36 与绩效均方向相反; 取负可贴近 p36, 但没有足够原文公式证据支持 agent 自行改。
5. 当前不得进入 `/auto-strategy-replicate:standard`。

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| 用户 checkpoint | 当前 | 判定基金 T 是否允许按 p36 锚点做符号校准 |
| construct | 用户确认后 | 若确认取负, 先改 SPEC 标注依据, 再改数据管线/重建 matrix/跑 r4 |
| construct | 若不取负 | 拆拥挤度三项与财报三项, 基金 T 保持 blocked |
| data update | standard 前 | 刷新 RiceQuant turnover matrix 水位 |
