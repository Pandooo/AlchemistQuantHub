---
name: physics-improve
description: 物理因子改进。瓶颈诊断→≤8 改进方向→选优迭代。触发词：/auto-factor-physics:physics-improve、改进因子、瓶颈诊断
argument-hint: [factor_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: 2.5
depends-on:
  - "backtest 完成 (rounds/r{N}/factors/ 已产出)"
produces:
  - "factor/research/{user}/{name}/exploration/factor.py (改进版)"
  - "factor/research/{user}/{name}/rounds/r{N+1}/ (新 round)"
next: backtest (重跑) → physics-align 或 standard
skip-allowed: true
---

# /auto-factor-physics:physics-improve — 物理因子改进 (Phase 2.5)

> **流程位置**: Phase 2.5 — 上一步: `backtest` (Phase 3) | 下一步: 重跑 `backtest` → `physics-align` 或 `standard`
> **核心职责**: 基于回测诊断瓶颈, 生成 ≤8 理论驱动的改进方向, 选优后迭代
> **原 auto-physics**: 对应旧 `physics-improve` skill 的完整逻辑
> **触发条件**: backtest 完成后因子表现未达 standard 门槛, 或用户主动请求改进

## §1 前置条件

1. `rounds/r{N}/_metadata.json.phases.factor_scores = "done"` 且 `backtest_factors = "done"`
2. `rounds/r{N}/factors/{FACTOR_CODE}/` 下共享 backtest 标准产物齐全: `score.parquet`、`summary.parquet`、`group_summary.parquet`、`ic_series.parquet`、`autocorrelation.parquet`、`params.json`、`preprocess_lineage.json`、`leakage_audit.json`、`factor_quick_check.json`
3. `agent/skills/factor/backtest/scripts/validate_artifacts.py` 已按 `SPEC.7` 的 `rebalance_period` 回检通过
4. `factor/research/{user}/{name}/SPEC.md` 存在
5. `factor/research/{user}/{name}/THEORY.md` 存在 (物理推导参考)

若前置产物不齐, 先回共享 backtest 补 `run_factor.py` + `run_backtest.py`, 不在 physics-improve 内自跑简化回测。

## §2 瓶颈诊断

读取最新 round 的标准回测结果, 系统化诊断弱点。诊断脚本只读共享产物, 不重算因子值、不自建收益标签、不手写 NAV。

### §2.1 指标诊断矩阵

| 指标 | 健康范围 | 瓶颈信号 | 可能原因 |
|------|---------|---------|---------|
| RankIC 均值 | > 0.03 | < 0.02 | 信号被噪声淹没 / 映射不当 |
| ICIR | > 0.5 | < 0.3 | 信号不稳定 / 参数过拟合 |
| 单调性 | > 0.6 | < 0.4 | 非线性关系 / 需要变换 |
| 多空年化 | > 5% | < 2% | 信号强度不足 |
| Alpha 纯度 (t-stat) | > 2.0 | < 1.5 | 与已知风险因子共线 |
| IC 自相关 | > 0.3 | < 0.1 | 信号衰减过快 |
| 覆盖度 | > 70% | < 50% | 计算条件限制 / 数据缺失 |
| Barra 暴露 | 最大 < 0.3 | 最大 > 0.5 | 可能是已知因子变装 |

**读取顺序**:
1. `factor_quick_check.json` 的 `summary/checks/params` 快速指标
2. `summary.parquet`、`group_summary.parquet`、`ic_series.parquet`、`coverage.parquet`、`autocorrelation.parquet` 的标准 DataFrame
3. `alpha_purity_report.json` / `alpha_purity_summary.json` (若 physics-align full 已运行)
4. `params.json` 与 `preprocess_lineage.json` 用于判断瓶颈是否来自回测约束或重复预处理

`leakage_audit.json.status = FAIL` 或 `preprocess_lineage.duplicate_check != PASS` 时, 不生成调参建议; 先回 backtest/construct 修时序或处理阶段。

### §2.2 物理归因

结合 THEORY.md 的物理模型, 从物理视角解释瓶颈:
- 模型假设违背 (如平稳性假设在牛/熊市失效)
- 参数映射偏差 (如温度→波动率的映射过于粗糙)
- 时间尺度错配 (特征时间 << 交易频率)
- 非线性效应未捕获

## §3 改进方向生成

基于诊断结果, 生成 **≤8 个** 理论驱动的改进方向:

改进方向必须先分类型, 再决定是否可执行:

| 类型 | 允许行为 | 必须写入 |
|---|---|---|
| 理论公式修正 | 基于 THEORY.md 或论文公式补漏 | `SPEC.4` + `THEORY.md` |
| 物理参数变更 | 窗口、尺度、嵌入维度、衰减系数等 | `SPEC.3` bump version, 标明物理依据 |
| 回测评价参数变更 | `rebalance_period/entry_lag/n_groups/direction/winsorize_sigma/standardize` 等 | `SPEC.7` bump version, 标明原值/新值/来源 |
| 数据增强 | 新增 OHLCV、高频、行业/Barra 字段 | `SPEC.5` 数据合约; 缺 matrix 走 auto-data |
| 后处理域调整 | factor post_process 与 backtest preprocess 分工 | `SPEC.7.2.1` 截面处理阶段声明 |

**禁止**: 为了让指标更好而静默调参、降低窗口、缩短区间、改频率、换字段或跳过 mask。任何因数据缺失导致的参数妥协, 必须按 AGENTS.md 的数据妥协流程询问用户。

### §3.1 标准改进维度

| 维度 | 典型操作 | 适用瓶颈 |
|------|---------|---------|
| **参数调优** | 窗口期 / 衰减系数 / 嵌入维度 | IC 不稳定 / 信号衰减 |
| **变换改进** | 对数 / 排序 / 分位 / Box-Cox | 单调性差 / 分布偏斜 |
| **频率调整** | 改变调仓频率 / 改用滚动窗口 | 信号衰减过快或过慢 |
| **正交化** | 截面 OLS 去 Barra / 去行业 | Alpha 纯度低 |
| **组合改进** | 多时间尺度融合 / 信号叠加 | 单一尺度信息不足 |
| **模型升级** | 从 GBM→Heston / 加跳跃项 | 模型假设过于简化 |
| **数据增强** | 加入 OHLCV 更多字段 / 高频特征 | 输入信息不足 |
| **后处理优化** | 调整 winsorize/neutralize/standardize 管道 | 极值或因子暴露问题 |

### §3.2 方向评估与排序

每个方向给出:
- **预期改善**: 哪个指标可能改善 + 幅度估计
- **物理合理性**: 改进是否有物理理论支撑 (不是纯数据挖掘)
- **实现成本**: 代码改动量 + 是否需要新数据
- **风险**: 可能引入的前视偏差或过拟合

按 (预期改善 × 物理合理性 / 实现成本) 排序。

## §4 选优执行

### §4.1 Top-K 执行

默认执行排序最高的 **3 个方向** (可配置):

1. 为每个变体先生成改动说明, 明确影响 `SPEC.3` / `SPEC.4` / `SPEC.5` / `SPEC.7` 哪些章节
2. 需要改变公式或参数时, 先更新 SPEC/THEORY 并等待用户确认; 仅纯实现 bug 可直接改 factor.py
3. 每个变体修改 factor.py 后只跑 CP0-2 smoke, 不做简化回测
4. 为采纳候选创建新 round, 调共享 [[agent/skills/factor/backtest/SKILL.md|backtest]] 的 `run_factor.py` + `run_backtest.py`
5. 跑 `validate_artifacts.py --rebalance-period <SPEC.7值>` 强制回检
6. 比较变体 vs 基线时只读标准产物: `summary.parquet`、`factor_quick_check.json`、`leakage_audit.json`、`preprocess_lineage.json`

### §4.2 选优判定

| 结果 | 判定 | 下一步 |
|------|------|--------|
| 有变体显著优于基线 | **采纳** | 用最优变体替换 factor.py → 新 round → 重跑完整 backtest |
| 所有变体无显著改善 | **放弃改进** | 保留基线版本 → 标准化或放弃 |
| 多变体互有优劣 | **询问用户** | AskUserQuestion 展示对比表, 让用户选 |

显著优于基线必须同时满足:
- `leakage_audit.status != FAIL`
- `preprocess_lineage.duplicate_check = PASS` 或 `SPEC.7.2.1` 已解释处理域差异
- IC/ICIR/单调性/覆盖度改善不是由回测参数口径变化单独造成; 如口径变化, 对比表必须单列 "参数变化贡献"

### §4.3 迭代约束

- 单次 improve 最多执行 **1 轮** 选优 (不自动嵌套迭代)
- 需要更多轮次 → 由 orchestrator 重新路由到 physics-improve
- 最大迭代轮次由 orchestrator 控制 (默认 ≤3 轮 improve)

## §5 SPEC 同步

改进采纳后, 必须更新 SPEC.md:
- bump version (如 v0.1.0 → v0.2.0)
- 在 `SPEC.4` 信号定义中标注改进内容 + 物理依据
- 在 `SPEC.3` 参数表中更新变更参数 + 标 `[improve r{N}]`
- 若变更回测口径, 在 `SPEC.7` 更新 score/backtest/runtime 参数, 并在 `SPEC.7.3` 记录 legacy/旧口径换算或差异
- 在 `SPEC.8` 更新预期范围时, 必须区分理论预期、历史回测观察和用户确认; 不得用本轮结果倒填成"预期"

同步更新 THEORY.md (如有物理模型变更)。

## §6 产物

| 产物 | 路径 | 说明 |
|------|------|------|
| factor.py (改进版) | `factor/research/{user}/{name}/exploration/factor.py` | 最优变体 |
| 新 round | `rounds/r{N+1}/` | 由后续 backtest 填充 |
| SPEC.md (更新) | `factor/research/{user}/{name}/SPEC.md` | version bump + 改进记录 |
| _metadata.json | `rounds/r{N+1}/_metadata.json` | 含 improve_summary |

## §7 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 专属脚本 | [[agent/skills/factor/physics-improve/scripts/bottleneck_diagnosis.py\|bottleneck_diagnosis.py]] | 8 维瓶颈诊断 + 理论驱动改进建议 |
| 上游 | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | 回测结果 (诊断输入) |
| 下游 | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | 重跑验证 |
| 理论参考 | `factor/research/{user}/{name}/THEORY.md` | 物理模型参考 |
| 经验辅助 | `retrieve_for_phase.py` (phase=physics-improve) | 历史改进经验 |
| quant_core | `validate_factor()` + `execute_factor` | 变体快速校验 |
