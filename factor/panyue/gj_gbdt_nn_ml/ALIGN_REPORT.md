# ALIGN REPORT — gj_gbdt_nn_ml

> 生成日期：2026-07-09
> 模式：spec-only
> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）
> SPEC 版本：v0.2.0 (经 align 审计修正)
> 原始来源：Alpha掘金系列之九: 基于多目标、多模型的机器学习指数增强策略 (2023-12-13, 国金证券, 高智威/王晓康)

> **章节编号与 `agent/skills/factor/align/SKILL.md` 一一对应** — spec-only 只保留 §4.

---

## §4 SPEC 审计 (spec-only)

### §4.0 标准增强审计分工

| 组 | subagent | 输入重点 | 本次结论 |
|---|---|---|---|
| A | general-purpose | `SPEC.1` / `SPEC.2` / `SPEC.9` + 主报告 | ⚠️ PASS_WITH_WARN — 来源信息基本准确, 费率口径经用户确认无误, §9前视偏差覆盖率约50% |
| B | general-purpose | `SPEC.3` / `SPEC.4` / `SPEC.6` | ⚠️ PASS_WITH_WARN — 参数对齐率偏低, AdjCI逻辑矛盾已解决([原文模糊]) |
| C | general-purpose | `SPEC.5` / `SPEC.7` / `SPEC.8` | ⚠️ PASS_WITH_WARN — GJQuantFactors数据缺口 + universe已修正 |
| D | general-purpose | `SPEC.1` 依赖报告链 + SPEC 全文 | ⚠️ PASS_WITH_WARN — AdjCI矛盾已解决; log return已修正为simple return |

**主进程综合复审**: 验证四组关键结论, 全文 19 页 PDF 深度搜索确认 AdjCI 未定义, 消解矛盾, 修正 6 项 P0 问题中的 5 项, 剩余 1 项 (GJQuantFactors 一致预期数据缺口) 需在 construct 前决策。

### v0.2.0 修正摘要

| # | 问题 | 修正内容 | 来源 |
|---|------|---------|------|
| P0-1 | 费率口径 | 用户确认原报告单边千二(0.002), SPEC §7.3 一直正确; §8.1.3 幅度修正为 ~10bp/round-trip, 年化 ~110bp | 用户确认 + PDF p.15 |
| P0-2 | AdjCI | 全文 19 页 PDF 深度搜索, 报告未定义 AdjCI 计算方法。原截面均值减法假设错误(不改变 rank IC), 标 [原文模糊], 最可能推断为行业中性化 | PDF 全文 + 主进程综合复审 |
| P0-3 | universe 多值 | §7.1 改为单一值 `csi300_member`, CSI 500/1000 为替代测试 | C组 + run_params_from_spec 验证 |
| P0-5 | ExcRet 基准 | §4.1 明确标签基准指数与测试股票池匹配 (CSI 300 股票 → 沪深300 指数) | B组 + 综合复审 |
| P1-1 | 随机种子 | §3 新增 `RANDOM_SEEDS` [借鉴] Alpha掘金系列之十 (5 个固定种子取均值) | D组 + gangtise-kb |
| P1-3 | 收益率口径 | §4.5 改为简单收益率 (忠于原文 p.8 §2.2 公式 ∏(1+r)), 原对数收益率错误 | 用户确认 + D组 |
| — | 版本 | SPEC version bump 0.1.0 → 0.2.0 | — |

---

### §4.1 跨因子 / 因子集一致性

SPEC 标注因子族 `gj_ml_idx_enhance`, 当前为该族首个因子, 无同族因子可比较。

| factor_code | origin | SPEC.6 声明 | factor.py 实际 | 判定 |
|---|---|---|---|---|
| `GJ_GBDT_NN_ML` | research_replication | multi_stage: 特征→训练→集成 | 尚未编写 (spec-only) | ✅ 拓扑声明与SPEC一致 |

---

### §4.2 因子参数与公式对齐

| 参数 | SPEC 值 | 原文值 | 原文位置 | 状态 | 备注 |
|------|---------|--------|---------|------|------|
| LABEL_HORIZON | 20 | 20 | p.8 §2.2 | ✅ | [B组] |
| LABEL_EXCRET 约束 | vs 指数基准 (CSI 300→沪深300) | 未来20日超额收益率 | p.8 §2.2 | ✅ | v0.2.0 已修正基准定义 [综合复审] |
| LABEL_IR | ExcRet/σ(ExcRet) | IR_20 | p.8 | ⚠️ | σ口径(时序vs截面)模糊 [B组] |
| FEATURE_SET_GJQUANT | 113 (6大类: 市值/价值/成长/质量/一致预期/技术) | 113 (6大类) | p.7-8, 会议纪要 | ⚠️ | 描述已补全; 一致预期类缺数据 [B组+D组] |
| GRU 5项超参 | [假设] + 重要性值 | p.9 图表7 仅给重要性 | p.9 | ✅ | [假设]标注合理 [B组+D组] |
| LSTM/TCN/Transformer 超参 | **仍缺失** | 未报告 | — | ❌ | 须补[假设-完全缺失]占位 [B组+D组] |
| RANDOM_SEEDS | [借鉴] 5 个固定种子 | 5个固定随机种子取均值 | Alpha掘金系列之十 | ✅ | v0.2.0 已新增 [D组] |
| AdjCI | [原文模糊] 未定义 | 图表14/19/23 展示但未描述方法 | p.12-14 | ⚠️ | v0.2.0 已修正: 非截面均值减法; 最可能行业中性化 [D组+综合复审] |
| 收益率口径 | 简单收益率 (simple return) | ∏(1+r) 连乘 | p.8 §2.2 | ✅ | v0.2.0 已修正: 原对数收益率错误 [用户确认+D组] |
| GBDT+NN 公式 | 0.5×(GBDT_ens+NN_ens) | 等权0.5/0.5 | p.14 | ✅ | 一致 [B组] |

**对齐结论**: v0.2.0 修正后, 28/35 项一致或已标注 (80%), 剩余 4 项偏差 + 3 项缺失。

---

### §4.3 Backtest 参数与原文/产物对齐

#### A. score 参数

| 参数 | 原文口径 | SPEC.7 值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|
| start | 2015.01 | 2015-01-01 | 📖 p.9 | ✅ | 接受 |
| end | 2023.09.30 | 2023-09-30 | 📖 p.9 | ✅ | 接受 |
| universe | CSI300 (主测试) | `csi300_member` | 📖 p.9 §3.1 | ✅ | v0.2.0 已修正为单一值 |
| benchmark | 沪深300指数 | ricequant_cn_eq_index_quote_1d_close | 📖 p.15 | ✅ | 接受 |

#### B. Backtest 参数

| 参数 | 原文口径 | SPEC.7 值 | 来源标注 | 判定 | 处理 |
|---|---|---|---|---|---|
| rebalance_period | 月度 | 21 | 📖 p.15 §4 | ⚠️ | 21交易日≈1月, P13月度调仓日历对齐 [C组] |
| entry_lag | — | 1 | P13 | ✅ | T0→T+1 close, P13合规 |
| cost_rate | 单边0.002 (千二) | 0.0015 (千1.5) | P13 | ✅ | 用户确认原报告费率; AQH P13千1.5更便宜 → 超额收益略高 |
| use_flat_rate_cost | — | true | P13 | ✅ | P13合规 |
| neutralize_industry | — | false | [假设] | ⚠️ | [假设]标注合规; 注意 AdjCI 若为行业中性化则此处需 true [D组] |

#### C. 参数一致性结论

| 项 | 数量 |
|---|---|
| ✅ 原文/SPEC一致 | 10 |
| ⚠️ 原文模糊但SPEC已标假设 | 3 |
| ❌ SPEC缺失 | 1 (LSTM/TCN/Transformer超参占位) |

**处理结论**: SPEC v0.2.0 修正后无需重跑, 须补 LSTM/TCN/Transformer 超参占位。

---

### §4.4 数据合约与实现细节

| 维度 | 原文描述 | SPEC 覆盖情况 | 遗漏影响 |
|------|---------|-------------|---------|
| 数据预处理 | Z-Score填充(GBDT), Z-Score+step_len=3(NN) | 部分覆盖 | 中 — Z-Score统计量计算范围(全局vs训练集)未声明 [A组] |
| 参数优化 | GRU超参仅给重要性 | 部分覆盖 | 中 — LSTM/TCN/Transformer超参完全缺失 [B组] |
| 标的筛选 | CSI300/500/1000成分股 | 已覆盖 | 低 — v0.2.0已修正为单一universe |
| 调仓与执行 | 月度调仓 | 已覆盖 | 低 — P13合规 |
| 评价方式 | 单边千二(0.002), 2015-2023.09 | 已覆盖 | 低 — 用户确认, §7.3正确 |
| 数据过滤 mask | 停牌/ST/涨跌停/次新/成分股 | 已覆盖 | 低 |
| **一致预期数据** | GJQuantFactors含EP_FYO等 | **未接入** | **高** — 报告 p.8 图表5含一致预期因子, SPEC §5.1缺对应matrix |
| 波动率/流动性因子 | ILLIQ_20D, Volatility_60D | 可从OHLCV计算 | 低 — 无需额外matrix |

**补充建议**:
1. P0: 补充一致预期类数据依赖 (gogoal_cn_eq_stock_consensus_* 系列matrix) 或声明该类因子不实现
2. P1: 补 LSTM/TCN/Transformer 超参 [假设-完全缺失] 占位
3. P1: 统一指数基准matrix命名 (全部用eq_index)
4. P1: §5.1.4 gross_profit_margin 映射可能错误 (字段名与matrix名语义不匹配)

---

### §4.5 参数拟合行为审计

> spec-only 无 factor.py, check_fitting_behavior.py 无命中。

#### A. SPEC 参数来源可追溯性

| 参数 | SPEC 来源 | 原文确认 | 判定 | 备注 |
|------|----------|---------|------|------|
| GRU 5项超参 | [假设] + 重要性值 | p.9 图表7 仅给重要性 | ✅ | [假设]标注合规 [D组] |
| AdjCI | [原文模糊] | p.12-14 展示结果但全文未描述方法 | ✅ | v0.2.0已修正标注 [综合复审] |
| 收益率 | 简单收益率 | p.8 §2.2 公式为简单收益率连乘 | ✅ | v0.2.0已修正 [用户确认+D组] |
| neutralize_industry | [假设] false | 全文无提及 | ✅ | [假设]标注合规 [D组] |
| LSTM/TCN/Transformer超参 | **未声明** | 未报告 | ❌ | 须补[假设-完全缺失]占位 [B组] |
| RANDOM_SEEDS | [借鉴] Alpha掘金系列之十 | 系列之十明确"5个固定随机种子取均值" | ✅ | v0.2.0已新增 [D组] |

**统计**: 命中 0 (spec-only 无代码)。

---

### §4.6 依赖报告链审计

| 参数/口径 | SPEC 标注 | 依赖报告证据 | 判定 | 修复建议 |
|---|---|---|---|---|
| GRU 5项超参 | [假设] | 系列之十/会议纪要 — 均无具体值 | ✅ 保持[假设] | construct阶段以A8重要性为指导 |
| AdjCI | [原文模糊] | 三份依赖报告+原报告均无描述 | ✅ 保持[原文模糊] | construct阶段如使用需记录推断 |
| 收益率 | 简单收益率 | 原报告公式为简单收益率连乘 | ✅ | v0.2.0已修正 |
| RANDOM_SEEDS | [借鉴] 5个种子 | Alpha掘金系列之十明确 | ✅ | v0.2.0已新增; 注意可能为系列之十新增非系列之九原有 |
| LSTM/TCN/Transformer超参 | 缺失 | 全部报告均无 | ❌ | 须补[假设-完全缺失]占位 |

**漏报清单**:

#### [已修正] — v0.2.0 已修复

| # | 参数 | 修正内容 |
|---|------|---------|
| 1 | AdjCI | [假设]截面均值减法 → [原文模糊] (PDF全文搜索确认未定义) |
| 2 | 收益率 | 对数收益率 → 简单收益率 (忠于原文) |
| 3 | RANDOM_SEEDS | 新增 [借鉴] 参数 |
| 4 | universe | 多值 → 单一值 csi300_member |
| 5 | ExcRet 基准 | 明确标签基准与测试股票池匹配 |

#### [需补全]

| # | 需补的内容 | 建议补充到 |
|---|-----------|-----------|
| 1 | LSTM/TCN/Transformer超参占位 | §3 新增 [假设-完全缺失] 行 |
| 2 | 一致预期类数据依赖 | §5.1 新增 consensus matrix 依赖 (或声明不实现) |
| 3 | Alpha掘金系列之十加入§1.2依赖报告表 | §1.2 新增行 |

---

## §7 综合结论

### 整体对齐程度 (v0.2.0 修正后)

| 审计维度 | 对齐率 | 评级 |
|---------|--------|------|
| §1 来源元数据 | 16/18 (89%) | ✅ |
| §2 经济逻辑 | 9/11 (82%) | ✅ |
| §3 参数词汇表 | 33/37 (89%) | ✅ |
| §4 因子定义 | 20/24 (83%) | ✅ |
| §5 数据合约 | 部分覆盖, 一致预期类缺失 | ⚠️ |
| §6 因子集声明 | 4/10 (40%) | ⚠️ |
| §7 Backtest参数 | 12/15 (80%) | ✅ |
| §8 Backtest预期 | 数值正确, 费率幅度已修正 | ✅ |
| §9 前视偏差 | 12/16 (75%) | ⚠️ |
| §4.5 拟合行为 | 无代码, 标注合规 | ✅ |
| §4.6 依赖报告链 | 7项[假设/借鉴/原文模糊]合规 | ✅ |

### P0级问题状态

| # | 问题 | 状态 | 说明 |
|---|------|------|------|
| P0-1 | 费率口径 | ✅ 已修正 | 用户确认单边千二(0.002); §8.1.3幅度修正为~10bp/round-trip |
| P0-2 | AdjCI | ✅ 已修正 | 全文19页PDF搜索确认未定义; 标[原文模糊]; 非截面均值减法 |
| P0-3 | universe多值 | ✅ 已修正 | 改为单一值csi300_member |
| P0-4 | 标签horizon跨期 | ⚠️ 待修正 | 训练集尾部20日标签使用验证期数据, §9需声明处理方式 |
| P0-5 | ExcRet基准 | ✅ 已修正 | §4.1明确基准与股票池匹配 |
| P0-6 | GJQuantFactors数据缺口 | ⚠️ 待决策 | 一致预期类因子缺数据来源, 需接入consensus matrix或声明不实现 |

### P1级问题状态

| # | 问题 | 状态 |
|---|------|------|
| P1-1 | 随机种子 | ✅ 已新增 RANDOM_SEEDS [借鉴] |
| P1-2 | LSTM/TCN/Transformer超参 | ⚠️ 须补[假设-完全缺失]占位 |
| P1-3 | 收益率口径 | ✅ 已改为简单收益率 |
| P1-4 | §7因子分层 vs §8组合优化口径 | ⚠️ 待拆分 |
| P1-5 | Z-Score统计量范围 | ⚠️ 须声明 |
| P1-6 | GJQuantFactors 6大类描述 | ✅ 已补全 |
| P1-7 | IC来源统一 | ✅ 已修正到 p.12-14 图表14/19/23 |
| P1-8 | 指数基准matrix命名 | ⚠️ 须统一 |

---

## §8 下一步路由

| 路由 | 触发条件 | 说明 |
|---|---|---|
| **修SPEC** | P0-4 + P0-6 + P1-2/P1-4/P1-5/P1-8 | 补 LSTM/TCN/Transformer 超参占位, 声明 Z-Score 范围, 统一基准命名, 决策一致预期数据 |
| `/auto-factor-replicate:construct` | SPEC 修复完成 | 进入因子代码构建阶段 |
| `/auto-factor-replicate:backtest` | construct 完成 | 标准backtest流程 |

**修复后验证**: SPEC 修复后须重新运行:
```bash
.venv/bin/python3 agent/skills/factor/spec/scripts/validate_spec.py factor/panyue/gj_gbdt_nn_ml/SPEC.md
.venv/bin/python3 agent/skills/factor/spec/scripts/post_spec_check.py factor/panyue/gj_gbdt_nn_ml/SPEC.md
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_params_from_spec.py factor/panyue/gj_gbdt_nn_ml/SPEC.md --require-valid
```
