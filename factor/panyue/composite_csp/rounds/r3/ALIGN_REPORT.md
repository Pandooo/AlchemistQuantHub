# ALIGN REPORT — COMPOSITE_CSP (复合K线形态选股因子)

> 生成日期: 2026-06-01
> 模式: full
> 审计模式: 标准审计
> Round: r3
> SPEC 版本: v0.2.1
> 原始来源: 国盛证券量化专题报告: K线形态信息中的alpha (doc_id: manual_20260328_7757c9)

---

## §0 概览

**锚点对账聚合**

| 项 | 数 |
|---|---:|
| 终态指标锚点总数 (§3.1.1) | 5 |
| 中间产物锚点总数 (§3.1.2) | 12 |
| ✅ within | 5 |
| ⬆️ above | 0 |
| ⬇️ below | 0 |
| ❌ flag | 1 |
| ⚠️ unmatched | 11 |

**修订结论 (2026-06-01)**: r3 不再判定为可进入 standard。虽然 5 个终态表格锚点落入 SPEC.8 容忍区间, 但原文图表级审计暴露出“多头累计 / 多头超额”口径未被认真拆解: 当前 `long_nav.png` 的蓝线使用未复权收盘价收益评价, 与原文 Wind 回测收益口径高度可疑地不一致。r3 只能作为 IC 与多空方向验证, 不能作为忠实复现版本。

---

## §3 结果差距审查

### §3.1 锚点对齐

#### §3.1.1 终态指标锚点对账

| 锚点 | SPEC 预期 | 容忍范围 | r3 实测 | 偏差 | 判定 |
|---|---:|---:|---:|---:|---|
| IC 均值 | 9.6% | 7%~12% | 8.18% | -14.8% | ✅ within |
| ICIR | 4.13 | 3.0~5.0 | 3.84 | -7.0% | ✅ within |
| IC 胜率 | 92.8% | 85%~98% | 87.9% | -5.3% | ✅ within |
| 多空年化收益 | 32.3% | 20%~40% | 34.3% | +6.3% | ✅ within |
| 多头年化超额 | 11.5% | 7%~15% | 9.39% | -18.4% | ✅ within |

补充标准产物:

| 指标 | r3 实测 |
|---|---:|
| 多头年化收益 | 5.96% |
| long_short_cumulative_return | 18.29 |
| long_relative_return | 1.46 |
| max_drawdown | -48.97% |
| relative_max_drawdown | -8.42% |
| score coverage mean | 98.52% |

#### §3.1.1.a 原文图表级复核补充

2026-06-01 复核原始 PDF 后确认:

| 原文位置 | 图表 | 内容 | 与 r3 可比性 |
|---|---|---|---|
| p12 图表23 | CSP 因子 IC 和多空净值 | 简单版 CSP 的 IC 柱、`多空累计`、`多头累计`曲线 | 不是复合 CSP, 只能作形状参考 |
| p14 图表29 | 复合 CSP 因子分年绩效 | 年度与全样本表: 多空收益 / 多头超额 / 空头超额 / IC / ICIR / IC胜率 | r3 终态锚点的主对账对象 |
| p14 图表30 | 复合 CSP 因子分域绩效 | 5/10/20日窗口与宽基指数池绩效表 | r3 暂未跑子市场, A10/A11 unmatched |

因此, r3 当前 `charts/long_nav.png` 的 `Long / Benchmark / Excess NAV` 曲线**没有原文同构曲线可逐点对齐**。它只能用于辅助检查: r3 多头绝对净值终值约 1.85, benchmark 约 0.72, excess/relative NAV 约 2.47; 对应年化多头收益 5.96%、年化多头超额 9.39%。与原文 p14 图表29的全样本多头年化超额 11.5% 相比偏低 18.4%。但“落在容忍区间”不足以判定复现成功, 因为多头绝对净值形态明显异常, 且收益评价口径存在未复权嫌疑。

上一版 ALIGN_REPORT 若暗示“已完成原图曲线对齐”, 该表述不充分; 正确结论应为: **已对齐原文 p14 表格终态锚点, 未完成也无法完成同构 NAV 曲线逐点对齐, 因原文未给复合 CSP 的 Long/Benchmark/Excess NAV 曲线。**

年度层面, r3 与原文 p14 图表29对比如下:

| 年份 | 原文多空 | r3多空 | 原文多头超额 | r3多头相对 | 原文IC | r3IC |
|---|---:|---:|---:|---:|---:|---:|
| 2014 | 53.6% | 47.6% | 22.8% | 12.9% | 11.7% | 12.4% |
| 2015 | 94.2% | 57.8% | 40.7% | 16.5% | 11.3% | 8.7% |
| 2016 | 28.9% | 56.5% | 12.4% | 20.0% | 11.7% | 11.1% |
| 2017 | 24.6% | 36.9% | 10.8% | 8.0% | 10.3% | 9.8% |
| 2018 | 24.6% | 32.3% | 9.0% | 4.8% | 10.6% | 7.1% |
| 2019 | 25.9% | 15.2% | 3.2% | 1.8% | 8.3% | 6.6% |
| 2020 | 14.3% | 17.8% | 7.7% | 4.6% | 5.7% | 6.9% |
| 2021 | 31.6% | 23.7% | 7.3% | 3.0% | 8.9% | 6.2% |
| 2022 | 22.5% | 19.9% | 2.0% | 4.0% | 7.8% | 5.4% |
| 2023 | 26.5% | 23.5% | 9.7% | 10.5% | 10.7% | 8.1% |
| 2024 | 17.7% | 17.4% | 7.7% | 9.4% | 8.5% | 6.9% |

年度对比显示: 多空收益方向和量级多数接近, 但 r3 的多头相对收益在 2015、2018、2021 明显弱于原文; 这与 `long_nav.png` 中蓝线 2015 后长期横盘/回撤、红线相对净值平稳上行的形态一致。终态达标主要来自空头端贡献与整体排序 IC, 不应把它解读为“多头绝对净值曲线与原文形状一致”。

#### §3.1.1.b 多头累计口径诊断

基于同一份 r3 `score.parquet`, 仅替换收益评价口径做诊断。诊断不重算因子值, 用于隔离“打分口径”与“多头累计评价口径”:

| variant | IC | ICIR | 多头年化 | 多头超额年化 | 多头累计 | 多头超额累计 | 多空累计 | 最大回撤 | G1 年化 | G10 年化 | 2015 多头超额 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline_raw_close_r3 | 8.18% | 3.84 | 5.96% | 9.39% | 78.81% | 146.09% | 1828.72% | -48.97% | -22.44% | 5.96% | 16.45% |
| adj_eval_keep_preprocess | 8.11% | 3.71 | 12.61% | 8.49% | 229.33% | 126.64% | 1323.09% | -43.06% | -15.00% | 12.61% | 14.25% |
| adj_eval_no_winsor_no_rank | 8.11% | 3.71 | 12.61% | 8.49% | 229.33% | 126.64% | 1323.09% | -43.06% | -15.00% | 12.61% | 14.25% |
| adj_eval_no_filters_no_winsor | 7.77% | 3.59 | 21.20% | 14.33% | 588.67% | 283.57% | 2721.82% | -37.81% | -14.54% | 21.20% | 86.95% |

审计判断:

- `adj_factor_field=None` 对 K 线形态输入或许合理, 但对收益评价 / 多头累计不应默认合理。复权收益评价后, 同一 score 的多头年化从 5.96% 跳到 12.61%, G10 年化同幅提升, 说明 r3 多头累计异常的一级嫌疑是收益评价口径。
- 关闭 `winsorize` / `rank_pct` 对结果几乎无影响, 因此本轮差距不是 backtest 截面标准化造成。
- 关闭 ST / 停牌 / 上市天数过滤会把多头收益推得过高, 不应直接采纳; 但它提示原文“全 A”过滤口径仍需单独审计。
- r4 必须把“形态输入用未复权 OHLC / 收益评价用复权 close”拆成两个显式参数, 不能再用一个 `adj_factor_field=None` 同时覆盖两件事。

#### §3.1.2 中间产物锚点对账

| 锚点 | 描述 | SPEC 预期 | r3 实测 | 判定 |
|---|---|---:|---|---|
| A1 | 基础CSP全样本IC | 4.5% | 未产出基础版 | ⚠️ unmatched |
| A2 | 基础CSP全样本ICIR | 2.97 | 未产出基础版 | ⚠️ unmatched |
| A3 | 基础CSP全样本IC胜率 | 84.8% | 未产出基础版 | ⚠️ unmatched |
| A4 | 基础CSP全样本多空 | 17.0% | 未产出基础版 | ⚠️ unmatched |
| A5 | 基础CSP全样本多头超额 | 7.4% | 未产出基础版 | ❌ flag |
| A6-A9 | 基础CSP分年多空 | 原文图表22 | 未产出基础版分年统计 | ⚠️ unmatched |
| A10 | 复合CSP中证1000 IC | 9.0% | 未跑子市场 | ⚠️ unmatched |
| A11 | 复合CSP国证2000 IC | 10.0% | 未跑子市场 | ⚠️ unmatched |
| A12 | 形态前后两年绩效相关性 | ~25% | 未产出形态稳定性诊断 | ⚠️ unmatched |

基础 CSP 图表23/24 是原文给出的曲线级锚点, 不能再作为“非终态诊断项”轻放。r3 未产出基础 CSP 复刻图, 也未复核多头累计定义, 因此阻塞 standard 路由。

### §3.2 数据合约复审

| 检查项 | r3 口径 | 原文口径 | 审计结论 |
|---|---|---|---|
| 行情 | `ricequant_cn_eq_stock_quote_1d_{open,high,low,close,prev_close,total_turnover}` | Wind 日行情 | 用户确认主动切源; 字段语义等价, 数据商细节差异记录为 `[DATA]` |
| 行业 | `ricequant_cn_eq_stock_industry_change_industry_code` | 原文行业中性化 | raw 未声明申万/中信标准; 已构建 event_state_snapshot, PIT 消费正确 |
| 市值 | `ricequant_cn_eq_stock_valuation_1d_a_share_market_val` | Wind 流通市值 | 语义接近, 作为 style_residual 与最终中性化 size 项 |
| 时间 | 2014-01-01 ~ 2024-07-01 | 原文同区间 | 一致 |
| 股票池 | all_market | 全 A | 一致 |

新增 matrix:

| matrix | 产物 | 验证 |
|---|---|---|
| `ricequant_cn_eq_stock_industry_change_industry_code` | `.data/matrix/*.parquet` + `.md` | 2967 个事件日, 5523 列; `load_state_panel` 切片验证通过 |

### §3.3 显性信息对比

| 环节 | SPEC / 代码 | 原文 | 判定 |
|---|---|---|---|
| K线分类 | body / upper / lower + 24 类编码 | p3, p6 | ✅ 等价 |
| 组合形态 | 3 根聚合K线 × 成交量标签 | p7 | ✅ 等价 |
| 多周期 | 1~10 日聚合周期 | p7, p13 | ✅ 等价 |
| IR 训练 | 3 年训练, 排除未来 20 日 | p7, p11 | ✅ 等价 |
| 复合标签 | market / industry / style_residual | p13 举例 | ✅ 合理假设 |
| 中性化 | 行业 dummy + log 流通市值 | p11 | ✅ 方法等价, 行业源为 r3 用户确认替代 |

### §3.4 隐含信息对比

| 隐含决策 | 当前处理 | 判定 |
|---|---|---|
| `entry_lag=1` | T 日信号次日建仓 | ✅ 合理; 原文未写执行滞后, AQH 标准防前视 |
| 不使用复权因子 | `adj_factor_field=None` | ❌ 口径混淆: K线形态输入可使用原始 OHLC / prev_close, 但收益评价与多头累计应优先按复权 close 审计 |
| 行业源切换 | ricequant 行业变更历史 | ✅ 用户确认主动源切换; align 记录口径漂移 |
| style_residual 训练日暴露 | 训练标签逐样本日使用 t 日行业 / 市值 | ✅ 修正 r2 类“最后一日暴露套全训练期”的潜在偏差 |

### §3.5 偏差判定

| 项 | 结论 |
|---|---|
| leakage_audit | PASS |
| 终态锚点 | 表格口径 5/5 within, 但图表级多头累计审计未通过 |
| 数据消费 | event_state_snapshot 通过 row-level as-of 展开, 未列级 ffill 覆盖显式 NaN |
| 代码逻辑 | production-mode 单截面 smoke: 850 交易日 × 600 股票, 584 非空, std=5.44 |
| 执行约束 | `exclude_st=true`, `exclude_suspended=true`, `exclude_untradeable=false`, 与 SPEC.7 一致; 但原文过滤口径未明确, r4 需作为执行口径诊断 |

#### Coverage 图解释

r3 有三种不同 coverage 口径, 不能混读:

| 口径 | 文件/来源 | r3 数值 | 含义 |
|---|---|---:|---|
| FactorRunner score coverage | `score_summary.json` | 98.52% | 按运行时 all_market membership 统计的 score 覆盖, 是本轮最接近“有效股票覆盖”的口径 |
| 静态列 coverage | `score.parquet.notna().mean(axis=1)` | 均值约 70.11%, 2014约46%, 2024约96.7% | 分母是全期 5287 个静态列, 早年很多股票尚未上市, 所以前低后高 |
| Backtest daily coverage | `coverage.parquet` / `coverage_series.parquet` | 均值约 4.93% | 分母按日历日, 但本因子是月频; 非调仓/信号日 score 为 NaN, 所以覆盖率呈月度脉冲 |

`charts/funnel.png` 中绿色 coverage 的“跳动”来自第三种口径: backtest 把月频 score 展开到日频评价日历, 只有每月信号日有非空 score, 其余交易日为 0。它不是数据源覆盖突然消失, 而是低频因子在日频 coverage 图上的显示伪影。若要用于报告, 应改成“只画信号日 coverage”或“信号值持有期 forward-fill 后的持仓覆盖”。

### §3.6 per-anchor 偏差审计意见

本轮新增图表级与多头累计口径 flag, 需要先修 SPEC / 回测口径, 再重跑 r4。

| 建议 | 优先级 | 说明 |
|---|---|---|
| 修 SPEC.7: 拆分形态输入价格口径与收益评价价格口径 | [高] | K线分类继续使用原始 OHLC / prev_close; forward return、IC、NAV、group return 需优先使用复权 close |
| r4 重跑收益评价口径 | [高] | 同一 score 的复权评价已显著改善多头累计, 需作为正式 r4 回测而非临时诊断 |
| 补基础 CSP 图表23/24 复刻 | [高] | 先复刻原文简单版 CSP 的 IC / 多空累计 / 多头累计, 再评估复合 CSP |
| 审计全 A 过滤口径 | [中] | 关闭过滤会显著抬高多头收益, 但可能引入不可交易样本; 只能作为诊断, 不直接采纳 |

---

## §4 SPEC 审计

### §4.1 跨因子一致性

`kline_csp` 因子族中已有 `KLINE_CSP_PROXY` 为启发式代理版, 与本因子的历史 IR 查表复现不是同一实现路线。本轮不要求参数共享。

### §4.2 SPEC-报告参数对齐

| 参数 | SPEC 值 | 原文依据 | 判定 |
|---|---|---|---|
| body_thresholds | (0.015, 0.03) | p6 | ✅ |
| shadow_threshold | 0.02 | p6 | ✅ |
| volume_high / low | 1.2 / 0.8 | p7 | ✅ |
| volume_ma_window | 20 | p4 | ✅ |
| n_combine_bars | 3 | p7 | ✅ |
| agg_periods | 1~10 | p7, p13 | ✅ |
| training_years | 3 年 | p7 | ✅ |
| forward_return_window | 20 日 | p7, p11 | ✅ |
| csp_lookback | 20 日 | p11 | ✅ |
| n_groups | 10 | p11 | ✅ |

### §4.3 Backtest 参数与产物对齐

| 参数 | SPEC.7 | 产物 | 判定 |
|---|---|---|---|
| score start/end | 2014-01-01 / 2024-07-01 | `score_params.json` 一致 | ✅ |
| score universe | all_market | `score_params.json` 一致 | ✅ |
| close_field | ricequant close | `score_params.json` 一致 | ✅ |
| adj_factor_field | None | `score_params.json` / `params.json` 一致 | ❌ 参数一致但与多头累计复现目标冲突; r4 需改为收益评价使用 `ricequant_cn_eq_stock_quote_1d_adj_factor` |
| rebalance_period | 20 | `params.json` 一致 | ✅ |
| entry_lag | 1 | `params.json` 一致 | ✅ |
| n_groups / direction | 10 / high | `params.json` 一致 | ✅ |
| standardize | rank_pct | `params.json` 一致 | ✅ |
| neutralize_industry | false | `params.json` 一致 | ✅ |

### §4.4 实现细节对比

| 维度 | 审计结论 |
|---|---|
| 数据预处理 | OHLC / prev_close / amount 口径与 SPEC 一致 |
| 标签构造 | market_excess / industry_excess / style_residual 均在训练窗口内计算 |
| 中性化 | 因子内部最终中性化, backtest 不重复行业中性化 |
| 稳定性 | `AQH_SMOKE=1` 仅影响 smoke 环境; 本轮 score 未设置该环境变量, 使用 production 参数 |

### §4.5 拟合行为审计

未发现为了贴近终态锚点而调因子常量的证据。但 r3 align 存在审计不足: 过度依赖终态表格容忍区间, 没有把原文图表23/24与多头累计口径作为硬锚点处理, 导致 `adj_factor_field=None` 被错误判为通过项。

---

## §5 引擎合规

| 检查项 | 结论 |
|---|---|
| BaseFactor / Dependency | ✅ |
| `validate_factor` | ✅ PASS |
| FactorRunner 标准 score | ✅ `score.parquet` shape=(127, 5287) |
| 标准 backtest artifacts | ✅ done |
| leakage audit | ✅ PASS |
| 手写回测旁路 | ✅ 未发现 |

---

## §6 经验启示

本轮最有价值的经验是数据消费层: 区间行业归属必须先建 event-state snapshot, 再用 row-level as-of 展开到训练日历; 不能对稀疏变更行做列级 ffill。该经验可沉淀到 data/matrix-build 与 factor align 案例库。

---

## §7 综合结论

r3 对齐结论: **不通过, 暂停 standard, 进入 r4 多头累计专项复现**。

| 维度 | 评价 |
|---|---|
| 方向正确性 | ✅ IC 正、多空正、分组 G10 高于 G1 |
| 量级一致性 | ⚠️ 表格锚点 within, 但多头累计图表级口径未通过 |
| 前视风险 | ✅ leakage audit PASS |
| 数据风险 | ⚠️ ricequant 行业 raw 未声明标准, 且收益评价复权口径需修正 |
| 过拟合风险 | ✅ 未发现因子参数拟合行为; 但 align 误判需修正 |

---

## §8 下一步路由

| 路由 | 判定 | 说明 |
|---|---|---|
| standard | ❌ 暂停 | r3 多头累计口径未通过; 不可入库 |
| experience | 暂缓 | 等 r4 修正收益评价与基础 CSP 复刻后再沉淀 |
| construct r4 | ✅ 必须 | r4 专项目标: 复权收益评价 + 基础 CSP 图表23/24 + 复合 CSP 图表29 |
