# ALIGN REPORT — dtlc_rl_decoupled_contrastive (DTLC_RL)

> 生成日期：2026-06-29
> 模式：spec-only
> 审计模式：标准增强审计（A/B/C/D subagents + 主进程综合复审）
> SPEC 版本：0.1.0
> 原始来源：强化学习驱动下的解耦时序对比选股模型 (西南证券, 2025-12-25, 郑琳琳/祝晨宇) · doc_id `manual_20260629_5ca3e2`
> 依赖报告：PINN 信息约束与时序截面双流网络选股模型 (西南证券, 2025-04-09) · doc_id `manual_20260629_ef76c9`

> spec-only 模式：跳过 §3 (无 backtest 产物) / §5 / §6，保留 §4 SPEC 审计 + §7 综合结论 + §8 路由。

---

## §4 SPEC 审计

### §4.0 标准增强审计分工

| 组 | subagent | 输入重点 | 本次结论 |
|---|---|---|---|
| A | `quant-spec-auditor` | SPEC.1/2/9 + 主报告 | 0 Critical / 3 Major / 7 Minor; 29 项对齐。Major 中 1 项 (复现起止时间) 经综合复审判为**误判** |
| B | `quant-spec-auditor` | SPEC.3/4/6 + 主报告 | 0 Critical / 4 Major / 8 Minor; **38+ 项对齐 (全部 6 因子锚点精确)**。M4 (DTLC_EQUAL zscore) 升 P0 |
| C | `quant-spec-auditor` | SPEC.5/7/8 + §FIT + 主报告 | 0 Critical / 4 Major / 9 Minor; 锚点全部精确对齐。M3 (roemeantostd) 已修 |
| D | `dependency-report-auditor` | SPEC.1 依赖链 (PINN) + SPEC 全文 | **0 错标**; 19 项追溯 (11 强证据 / 4 [假设]准确 / 1 有意差异)。PINN 微观超参确未披露 |

**主进程综合复审**: 亲自复核四组关键结论 — 38 个锚点数值 (表2/4/7/8/10/11) 在 B/C 组双重核对下**全部精确一致**, 无 Critical 偏差。已直接修订 7 项明确偏差 (见各节), 判定 1 项 A 组 Major 为误判, 余 4 项升级为 construct 前 P0 决策 (见 §8)。

---

### §4.1 因子集一致性

| factor_code | origin | SPEC.6 声明 | 判定 |
|---|---|---|---|
| BETA_TCN / ALPHA_TRANSFORMER / THETA_RESMLP | research_replication | 三子空间独立监督训练 (1-IC), 各被研报表2/4/7 独立评估 | ✅ [B组] |
| DTLC_EQUAL | research_replication | 三子 score 等权和 | ⚠️ description 含"截面 zscore", 原文未提 (P0, §8) |
| DTLC_LINEAR | research_replication | 端到端联合训练 (三编码器+对比+正交+线性Softmax) | ✅ [B组] |
| Factor=DTLC_RL (主) | research_replication | PPO 强化学习动态融合 | ✅ [B组] |

6 类拓扑与研报"三空间 + 三融合对照"一致。single_stage 判定正确 (calc 各自加载 checkpoint, 无 matrix 拓扑)。

### §4.2 因子参数与公式对齐 (B 组 + 综合复审)

| 参数/公式 | SPEC 值 | 原文值 | 原文位置 | 状态 | 处理 |
|---|---|---|---|---|---|
| 通用训练设定 (10年*/5天采样/标签20日/seq_len60/80:20/lr1e-4/1-IC/年度月频/时序标准化/截面zscore) | 全部 | 全部一致 | 📖 p10-11 | ✅×13 | — |
| Beta TCN (2块/膨胀[1,2]/2层/输出32) | 一致 | 一致 | 📖 p11 | ✅ | 已补 `beta_tcn_norm=BatchNorm` [B组M1] |
| Alpha 多尺度 (13特征/尺度/门控融合) | [20,40,60] | 正文20/40/60, 图14/PINN 20/40/80 | 📖 p13 | ❓→已消融 | 适配 seq_len=60; 补量化阈值 IC<0.110 触发消融 [B/C组M2] |
| Theta GRN (8→32/Tanh) | 一致 | 一致 | 📖 p16 | ✅ | theta_grn_blocks=2 标[假设] (图18仅画1块) |
| InfoNCE (τ=0.1/正>80%/负<0%) | 一致 | 一致 | 📖 p8/p18 | ✅ | 已补 Σ 上界=N⁻ 负样本注 [B组M3] |
| 正交约束 (协方差非对角平方和) | 一致 | 一致 | 📖 p18 | ✅ | — |
| PPO (Actor 3层FC+Softmax/GAE/L^CLIP/reward 3项) | 一致 | 一致 | 📖 p20-21 | ✅ | clip/γ/λ 标[假设] (原文未给) |
| `roemeantostd` 助记符 | 已改 | roemeantostd | 📖 表6 | ✅ | 已统一 [C组M3] |

> `*` train_history_years=10: PINN 用 8 年, DTLC_RL 主报告 p10 有意扩展为 10 年 [D组], 已注记。

**对齐结论**: 参数/公式对齐率 ~90%, 核心公式结构全部一致, 无 Critical。

### §4.3 Backtest 参数与原文对齐 (C 组)

| 参数 | 原文口径 | SPEC.7 值 | 判定 |
|---|---|---|---|
| 回测区间 | 2019-01 ~ 2025-11-28, 全A | 2019-01-01 ~ 2025-11-28, all_market | ✅ |
| rebalance_period / entry_lag | 月频, 标签未来20日 | 20 / 1 (T+1 close, P13) | ✅ |
| n_groups / direction | 多头前10% | 10 / high | ✅ |
| benchmark | 万得全A 881001 | ⚠️ 881001 不在 matrix → 000985 替代 [P0, §8] | ⚠️ |
| winsorize/standardize | 模型内已截面标准化 | None / none (显式 no-op, 防重复) | ✅ |
| 6 因子全锚点 (IC/ICIR/年化/波动/IR/maxdd/换手) | 表2/4/7/8/10 | 全部精确匹配 (38 数值点) | ✅ |

**Backtest 参数对齐率**: ~95%。唯一待决: benchmark (万得全A 数据缺口)。

### §4.4 数据合约与实现细节

| 维度 | SPEC 覆盖 | 遗漏/待决 |
|---|---|---|
| 数据预处理 | 时序标准化(除最后步)+截面zscore+基本面winsorize | ✅ |
| 标的筛选 | 全A, 不剔ST/停牌 (RankIC口径) | ⚠️ Mask 建议标[假设] [C组m7] |
| 调仓执行 | T+1 close, 月频 (P13) | ✅ |
| 评价方式 | RankIC + 10分组 Top10% + 万得全A超额 | ⚠️ benchmark 数据缺口 (P0) |
| 数据缺口 | 指数换手率(beta_liq) + 万得全A + 营业利润率派生 | ⚠️ 指数换手率/万得全A → P0 (§8) |

> close window=80 建议标 [派生] (csl需60均线+标签未来20) [C组m6]; 已在 SPEC.5.1 备注。

### §4.5 参数拟合行为审计 (§FIT, spec-only 无代码)

| 检查 | 结论 |
|---|---|
| SPEC 参数来源可追溯 | ✅ 所有参数标 📖 页码 或 [假设]; [假设] 集中于深度学习微观超参 (原文/PINN 均未披露), 标注规范 |
| 指标导向调参话术 | ✅ 无; SPEC 版本 0.1.0 初版, 无"为匹配锚点调参"表述 |
| 扫描/拟合 API | N/A (无代码) |

**结论**: 无拟合风险信号。深度学习超参 [假设] 标注合法 (D 组确认 PINN 确未披露)。

### §4.6 依赖报告链审计 (D 组 + 综合复审)

| 参数 | SPEC 标注 | PINN 证据 | 判定 |
|---|---|---|---|
| alpha_scales [20,40,60] / upsample 60 | PINN 20/40/80 + 80基准, DTLC 适配 seq_len 调整 | 📖 PINN §2.1 p7-8 字面确认 | ✅ 标注准确 |
| alpha_n_features 13 = PINN 14 去 bread | 📖 表3 = PINN 表1 去 bread | 📖 PINN 表1 p7 (14特征, 第14=bread市场宽度) | ✅ 标注准确 |
| alpha_d_model 64 / n_heads 4 / n_layers 2 / output_dim 32 | [假设] PINN 未披露 | PINN 全文确无 d_model/heads/layers 数值 | ✅ **[假设] 标注准确, 0 错标** |
| 训练设定 (5天/标签20/80:20/lr1e-4/1-IC) | 沿用 PINN | 📖 PINN p7 §2.1 全部字面声明 | ✅ |
| train_history_years 8(PINN) vs 10(DTLC) | 主报告 p10 = 10 | PINN p7 = 8, 有意差异 | ✅ 已注记 [已修] |

**漏报清单**: [已修正] 0 项 (无错标 [假设]); [需补全] 1 项 (8年vs10年差异注记, 已补)。

**核心结论 (D 组)**: SPEC 对 PINN 依赖的标注**零错标**, 4 个 Alpha 微观超参 [假设] 全部准确 (PINN 确未披露), 尺度/特征/训练设定的 PINN 来源全部有原文支撑。

---

## §7 综合结论

| 维度 | 评估 |
|---|---|
| 锚点数值对齐 | ✅ **38/38 精确一致** (B/C 双重核对): 6 因子 IC/ICIR/年化/波动/IR/maxdd/换手 + 逐年超额 |
| 因子参数对齐 | ~90% (核心公式全对齐; 深度学习微观超参 [假设] 合规) |
| Backtest 参数对齐 | ~95% (唯一待决 benchmark 数据缺口) |
| 依赖报告链 | ✅ 0 错标; PINN 证据全部准确追溯 |
| Critical 偏差 | **0** |
| 拟合风险 | 无 |

**整体评估**: SPEC 原文对齐质量**高**。38 个业绩锚点全部精确, 核心模型结构 (三空间编码器/对比学习/正交约束/PPO 6步) 与原文逐一吻合, PINN 依赖链零错标。已在 align 阶段直接修订 7 项明确偏差。无 Critical, 可在解决 4 项 construct 前 P0 决策后放行 construct。

**align 阶段已直接修订 (7 项)**:
1. InfoNCE 分母 Σ 上界注 (N⁻ 负样本, 防全 batch 当负样本) [B组M3]
2. `beta_tcn_norm=BatchNorm` 参数补登 (防误用 LayerNorm) [B组M1]
3. Alpha 尺度量化消融阈值 IC<0.110 + PINN p7-8 页码 [B/C组M2]
4. `roemeanstd` → `roemeantostd` 助记符统一原文 [C组M3]
5. Beta 特征数 "6(标题/正文) vs 5(表体)" 脆弱性 + construct IC 验证触发 [C组M1]
6. train_history 8(PINN)/10(DTLC) 差异注记 [D组]
7. 对比学习施加层级 [待确认] 注 (子空间内 vs 联合) [A组m2/B组]

**综合复审覆盖 (1 项 subagent 误判)**:
- A 组 M2 "复现起止时间应填研报区间" → **覆盖**: 平台惯例此字段=复现项目起止日 (参 [[abcm_alpha_beta_comining]] 同写复现日); 研报回测区间在 SPEC.7/8 已正确填 2019-01~2025-11。保留 2026-06-29。

---

## §8 下一步路由

**4 项 construct 前 P0 决策** (待用户确认后进 construct):

| # | 决策 | 类型 | 选项 | 默认倾向 |
|---|---|---|---|---|
| P0-1 | 指数换手率 (beta_liq 市场换手) 数据缺口 | 数据 | A 个股市值加权聚合代理 / B 新建 ricequant 指数换手率 matrix | A (近似, 不阻塞) |
| P0-2 | 万得全A 超额评估基准缺口 (881001 不在 matrix) | 数据 | A 000985 中证全指替代 / B 新建万得全A matrix | A (全市场宽基近似) |
| P0-3 | DTLC_EQUAL 等权融合是否加截面 zscore | 实现 | 加 (对齐量纲) / 不加 (原文字面"直接等权") | 加 (对照组, 影响小) |
| P0-4 | RL state `market_env_t` 具体字段 + 对比学习施加层级 | 实现 | 默认 (指数收益/波动/换手聚合 + 子空间内分别 InfoNCE) + 标[假设] / 用户指定 | 默认推进 + construct 验证 |

| 路由 | 触发 | 说明 |
|---|---|---|
| `/auto-factor-replicate:construct` | P0 决策确认后 | 进入 construct, r1 先做三子空间编码器 |
| `/auto-data:ricequant` | 若 P0-1/P0-2 选 B | 新建指数换手率 / 万得全A matrix |

**禁止**: 为凑锚点在 construct 跑无 SPEC 授权的参数微调。深度学习超参消融须在 SPEC 标 [消融] 授权。
