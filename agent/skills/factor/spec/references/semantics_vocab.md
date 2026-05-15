# 因子语义词汇表 (D1 业务语义层)

> **用途**: 给 SPEC `semantics:` frontmatter 提供受控枚举值, 保证语义可机读 + 跨因子可比 + D4 搜索按主题过滤可用。
>
> **使用位置**: SPEC.md header 紧随 BaseFactor 8 字段之后的 yaml frontmatter (见 `templates/semantics_block.md`)。
>
> **变更流程**: 新增 / 修改枚举值不允许擅自添加 — 须在 `/auto-factor:spec` 苏格拉底环节经研究员确认后, 由 spec skill 维护者更新本文件并升 schema_version。

---

## 1. theme (投资主题 — 单选必填)

PPT §3 "语义空间" 6 大主题, 严格枚举, 不允许混搭。

| 枚举值 | 中文 | 经济逻辑核心 | 典型 sub_logic |
|---|---|---|---|
| `momentum` | 动量 | 收益序列正自相关, 趋势延续 | `cross_section_momentum` / `industry_momentum` / `volatility_adjusted_momentum` |
| `reversal` | 反转 | 短期 over-reaction 后均值回归 | `short_term_reversal` / `overreaction_reversal` / `idiosyncratic_reversal` |
| `capital_flow` | 资金行为 | 主力 / 大单 / 北向资金的方向性信号 | `northbound_inflow` / `large_order_imbalance` / `institutional_holding_change` |
| `expectation_gap` | 预期差 | 分析师预期与实际 / 共识与个体之间的 gap | `eps_revision` / `consensus_dispersion` / `surprise_drift` |
| `event_driven` | 事件驱动 | 围绕公告 / 事件 / 政策窗的 abnormal return | `earnings_announcement` / `policy_window` / `index_inclusion` |
| `quality_value_growth` | 质量·价值·成长 | 基本面定价缺口 (ROE / B/P / EPS growth 等) | `quality_roic` / `value_bp` / `growth_eps` / `quality_value_composite` |

**注意**:
- 一个因子**只能选一个 theme**。如果同时涉及多个主题 → 应拆为多个因子分别声明, 或归类为"主导主题" 并在 §1 经济逻辑文字描述中说明次要主题。
- `sub_logic` 是自由字段 (snake_case 字符串), 用于在主题内进一步细分 — 不强制枚举, 但应在 SPEC §1 经济逻辑中能找到对应描述。

---

## 2. variable_classes (变量映射类 — 多选, 至少 1 项)

PPT §4 "变量映射" — 自然语言需求转可计算变量的桥梁。受控枚举, 多选:

| 枚举值 | 中文 | 典型公式形态 | 常见上游 matrix 类 |
|---|---|---|---|
| `capital_inflow` | 资金流入 | 主动买入额 / 大单净流入 / 北向净买入 | level2 资金流 / 大单分类 / 北向持仓 |
| `continuous_inflow` | 持续流入 | 资金流入的多日 sum / decay_mean / 序列相关 | 资金流 + 时序算子组合 |
| `price_unresponse` | 价格未反应 | 资金强而价格弱的 divergence | 资金流 + 价量算子组合 |
| `short_alpha` | 短周期 alpha | 1~5 日窗口的 zscore_ts / corr / slope | 日内 / 日频价量 |
| `tradability` | 可交易性 | 流动性 / 换手率 / amihud / 涨跌停标记 | 成交量 / 价格区间 / 涨跌停标识 |
| `momentum_signal` | 动量信号 | T-N ~ T 累积收益 / 排名变化 | 日频 close 复权 / 行业 close |
| `reversal_signal` | 反转信号 | 短期超额收益取负 / 残差反向 | 日频 close + Barra 残差 |
| `quality_metric` | 质量指标 | ROIC / ROE / 毛利率稳定性 | 财务披露 (利润表 / 资产负债表) |
| `value_metric` | 价值指标 | B/P / E/P / S/P / EV-based | 财务披露 + 市值 |
| `growth_metric` | 成长指标 | EPS / 营收 YoY / TTM 增速 | 财务披露 + ttm 算子 |
| `event_signal` | 事件信号 | 公告窗 abnormal return / 政策事件标记 | 公告日期 / 事件标签矩阵 |
| `expectation_signal` | 预期信号 | 分析师 EPS 预期 / 上下调 / 离散度 | gogoal 一致预期 / 分析师明细 |
| `risk_exposure` | 风险暴露 | 行业 / 市值 / Barra style 暴露 | Barra 因子表 |

**注意**:
- 多选 — 一个因子可同时声明多个变量类 (e.g. 资金行为因子典型为 `[capital_inflow, continuous_inflow, price_unresponse]`)
- 用户描述中找不到对应枚举 → AskUserQuestion: 是新变量类 (走 ops 算子新增流程) 还是某已有枚举的别名

---

## 3. factor_structure (因子结构 — 单选必填)

PPT §8 因子结构 5 类。决定因子在 §3 信号定义中的数学表达形态。

| 枚举值 | 中文 | 公式骨架 | 典型场景 |
|---|---|---|---|
| `single` | 单因子 | `f(x)` — 直接对单一变量算指标 | 简单动量 = `rolling_mean(returns, n)` |
| `ratio` | 比率 | `f(x) / f(y)` — 两变量比 | 估值因子 = `book / market_cap` |
| `residual` | 残差 | `x - E[x \| group]` — 中性化 / Barra 残差 | 中性化动量 / 行业残差反转 |
| `conditional_group` | 条件分组 | `f(x) if cond else g(x)` — 按条件路由 | 高波动票池用 A 公式, 低波动用 B 公式 |
| `multi_factor_composite` | 多因子合成 | `Σ w_i × f_i` 或 NN(f_1, ..., f_n) | 三通道融合 / 多 sub_factor 加权 |

**注意**:
- `multi_factor_composite` 走"复杂算子"路径时, 应在 §5 数据合约 / DEPENDENCIES.md 内通过 `model.standard/<name>/v{N}` 引用 (走 OperatorRegistry.load) — 详见 D5 SKILL.md `§2.11 引用复杂算子` (M2 落地)。
- `conditional_group` 必须在 SPEC §3 给出明确的条件判定逻辑 (阈值 / 划分方式), 不允许 "看市场环境" 这种含糊表述。

---

## 4. schema_version

本词汇表的 schema 版本号 (与 `factor/standard/catalog.yaml` 内 `semantics_schema_version` 字段一致, 用于 D1 灰度演进):

- **当前**: `1.0.0` (2026-05-15 初始化, D1 业务语义层落地)

枚举值升级规则:
- **小版本** (1.0.x): 修复枚举值笔误 / 补充注释 — 不影响已声明 SPEC
- **次版本** (1.x.0): 新增枚举值 — 已声明 SPEC 仍合法
- **大版本** (x.0.0): 删除或重命名枚举值 — 需逐因子 migration

---

## 5. 与下游 D4 搜索 / D6 评估 的契约

| 下游环节 | 用法 |
|---|---|
| D4 `factor-search` | 按 `theme` 圈定搜索池 (e.g. `--theme momentum` 只在 momentum 主题内做参数搜索, 避免跨主题串味) |
| D6 `FactorCard` | `independence` 维度按 `theme` 取同主题 peer factor 算增量 IC, 不与异主题因子比 |
| `factor/standard/catalog.yaml` | 派生 `theme` / `factor_structure` 字段 (rebuild_catalog 自动) — 供 web 前端按主题筛选 |
| `BaseFactor.semantics_signature()` | 返回 `(theme, sub_logic, frozenset(variable_classes), factor_structure)` 元组, 用于跨因子哈希比对 |
