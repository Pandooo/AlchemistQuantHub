---
name: physics-align
description: 物理因子理论对齐审计。对比 SPEC / 代码 / backtest 产物与源论文物理理论的一致性 — 理论对齐 + Alpha 纯度 + Barra 暴露 + 经验启示。触发词：/auto-factor-physics:physics-align、理论对齐、物理审计
argument-hint: [factor_name] [--mode spec-only|full] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: null
depends-on:
  - "源论文 (SPEC 含 ## 来源 章节 + arXiv ID)"
  - "full 模式额外: rounds/r{N}/factors/ 已由 backtest 产出"
produces: ["ALIGN_REPORT.md (含理论对齐 + Alpha 纯度分析)"]
next: /auto-factor-replicate:standard | /auto-factor-physics:physics-construct
skip-allowed: true
---

# /auto-factor-physics:physics-align — 理论对齐审计

> **定位**: 将因子实现与源物理论文/理论做系统化对齐, 产理论偏差审计意见 + Alpha 纯度检验.
> **适用**: SPEC 来源类型 = `physics_paper` (含 `## 来源` 章节 + arXiv ID).
> **不适用**: `physics_theory` origin (无特定论文对标) — 自动跳过.

与 `auto-factor-replicate:align` 的关键区别：
- **对齐对象**: 物理论文而非金融研报, 关注物理假设/公式推导而非回测指标复现
- **额外检查**: Alpha 纯度 (截面 OLS 去 Barra) + 频率退化验证
- **锚点体系**: 理论锚点 (公式映射/参数含义/假设条件) 而非回测锚点 (IC/分层/年化)

## §1 前置条件

1. `factor/research/{user}/{name}/SPEC.md` 存在, 含 `## 来源` 章节 (论文标题 / arXiv ID / 关键公式)
2. 无来源引用 → 报告 "physics-align 不适用 (physics_theory origin)", 终止
3. **full 模式额外要求**:
   - `rounds/r{N}/_metadata.json.phases.backtest_factors = "done"`
   - `rounds/r{N}/factors/{FACTOR_CODE}/factor_quick_check.json` 至少 1 个存在

## §2 运行模式

| 模式 | 触发时机 | 执行范围 | 输出位置 |
|------|---------|---------|---------|
| `spec-only` | physics-extract 之后 | §3 理论审计 | `factor/research/{user}/{name}/ALIGN_REPORT.md` |
| `full` | backtest 之后 | §3 → §4 → §5 → §6 全链路 | `factor/research/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

## §3 理论对齐审计 (spec-only + full)

### §3.1 公式映射检查

| 检查项 | 方法 |
|--------|------|
| 公式完整性 | 论文中所有关键公式是否在 SPEC.4 中有对应映射 |
| 参数映射 | 物理参数 → 金融时序参数的映射是否合理 (如温度→波动率) |
| 简化合理性 | 从论文完整公式到 SPEC 信号的简化步骤是否有信息丢失 |
| 假设条件 | 论文的模型假设 (如平稳性/各态遍历) 在金融数据中是否近似成立 |

### §3.2 频率退化一致性 (spec-only)

对比 SPEC 频率退化预评估与论文中信号的特征时间尺度, 检查降频合理性。

## §4 结果差距审查 (full 模式)

### §4.1 理论锚点对照表

理论锚点不同于金融研报的回测锚点。物理因子的锚点是:

| 锚点类型 | 说明 | 判定标准 |
|---------|------|---------|
| 信号方向 | 论文预测的信号方向 (正/负) 是否与实际 IC 符号一致 | 符号一致 |
| 衰减特征 | IC Decay Profile 是否符合论文预测的衰减模式 | 半衰期量级一致 |
| 截面特征 | 分组单调性是否符合物理模型预测 | 单调性 > 0.6 |
| 频率敏感性 | 不同频率下的 IC 衰减是否符合 FDP 预期 | 与仿真一致 |

### §4.2 Alpha 纯度检验 (physics-align 专属)

截面 OLS 回归去除 Barra 7 因子暴露, 检验残余 Alpha:

| 指标 | 门控 | 含义 |
|------|------|------|
| Alpha t-stat | > 2.0 | 去 Barra 后 Alpha 显著 |
| R² | < 0.3 | 不是已知风险因子的变装 |
| 最大 Barra 暴露 | 标注但不门控 | 高暴露 ≠ 无效, 但需警惕风险溢价 |

- Alpha 纯度 PASS → 继续
- Alpha 纯度 FAIL → AskUserQuestion: "因子去 Barra 后 Alpha 不显著 (t={t_stat:.2f}), 可能是已知风险因子的变装. 要继续标准化 / 修改信号 / 放弃?"

## §5 引擎合规 (full 模式)

复用 auto-factor-replicate:align 的引擎合规检查:
- execute_factor 参数 vs SPEC 一致性
- Dependency 声明 vs 实际数据消费
- 前视泄漏扫描

## §6 经验启示 (full 模式)

调 `retrieve_for_phase.py` (phase=physics-align) 检索相似物理因子的历史对齐经验。

## §7 产物

| 产物 | 路径 |
|------|------|
| ALIGN_REPORT.md | spec-only: `factor/research/{user}/{name}/ALIGN_REPORT.md` |
| ALIGN_REPORT.md | full: `factor/research/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md` |

报告结构:
1. 理论对齐总结 (公式映射 + 参数映射 + 假设检查)
2. Alpha 纯度分析 (Barra OLS + t-stat + R²) — full 模式
3. 理论锚点对照表 — full 模式
4. 引擎合规检查 — full 模式
5. 经验启示 — full 模式
6. 综合结论 + 下一步路由建议

## §8 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| reference | [[agent/skills/factor/physics-align/references/quality_requirements.md\|quality_requirements.md]] | 质量门控标准 (pv/fd/ae 门槛) |
| reference | [[agent/skills/factor/physics-align/references/evaluation_metrics.md\|evaluation_metrics.md]] | 评估指标体系 (IC/ICIR/单调性/纯度) |
| 专属脚本 | [[agent/skills/factor/physics-align/scripts/alpha_purity.py\|alpha_purity.py]] | Alpha 纯度检验 (截面 OLS 去 Barra 7 因子) |
| 专属脚本 | [[agent/skills/factor/physics-align/scripts/theory_anchor_check.py\|theory_anchor_check.py]] | 理论锚点对照 (方向/衰减/单调性) |
| 共享脚本 | [[agent/skills/factor/align/scripts/spec_diff.py\|spec_diff.py]] | SPEC 差异比对 (复用) |
| 共享脚本 | [[agent/skills/factor/align/scripts/check_spec_params.py\|check_spec_params.py]] | 参数检查 (复用) |
| 经验检索 | [[agent/skills/factor/experience/scripts/retrieve_for_phase.py\|retrieve_for_phase.py]] | 后视经验检索 |
| skill 脚本 | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py\|run_params_from_spec.py]] | SPEC.7 回测参数解析参考 (如需复用应在对应 skill 内复制/封装, 不从 quant_core 反向依赖) |
