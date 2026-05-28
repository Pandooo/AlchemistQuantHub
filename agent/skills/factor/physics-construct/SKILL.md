---
name: physics-construct
description: 物理因子构建工具。从 SPEC.md + THEORY.md 生成 factor.py (BaseFactor) + CP0-2 门控。触发词：/auto-factor-physics:physics-construct、物理因子构建
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: 2
depends-on:
  - "/auto-factor-physics:physics-extract → SPEC.md + THEORY.md"
produces:
  - "factor/research/{user}/{name}/exploration/factor.py"
  - "factor/research/{user}/{name}/rounds/r{N}/"
next: backtest (共享)
skip-allowed: true
---

# /auto-factor-physics:physics-construct — 物理因子构建 (Phase 2)

> **流程位置**: Phase 2 — 上一步: `physics-extract` (Phase 0.2) | 下一步: `backtest` (共享)
> **交互模式**: 全自动施工, 仅多次自动修复仍失败时才请用户决策.

> **★ 边界界定**:
> - construct **不跑** 完整 `FactorRunner.run()` (那是 backtest 的硬任务)
> - construct **只做**: 代码生成 + AST 校验 + 数据 dry-load + 5-bar smoke
> - 频率退化预检 (FDP) **已在** `physics-extract` (Phase 0.2) 完成, construct 不重复
> - 因子值 / IC / 分组 / 标准 DataFrame / `factor_quick_check.json` / 图表**全部归共享 backtest**
> - backtest 参数只从 `SPEC.7` 解析; construct 不读取 `SPEC.8` 作为执行参数

## §0 可用 quant_core API

与 auto-factor-replicate:construct §0 相同。`factor.py` 的唯一允许导入面仍是 `quant_core.factor`; `MatrixAdapter`、`FactorRunner`、`run_score_backtest` 只在 skill 脚本或共享 backtest 内部使用, 不写进 `factor.py`。

| API | 模块 | 用途 |
|---|---|---|
| `BaseFactor` | `quant_core.factor` | 因子基类 |
| `Dependency(field, window)` | `quant_core.factor` | matrix 字段依赖 |
| `Mask(field, rule, value, applies_to, name)` | `quant_core.factor` | 数据过滤器 |
| `PostProcess(name, method, params, index)` | `quant_core.factor` | 后处理步骤 |
| `validate_factor(source, cls)` | `quant_core.factor.validators` | AST 静态校验 |
| `load_factor_class` / `load_factor_classes` | `quant_core.factor.factor_class_registry` | 加载入口 |
| `DEFAULT_TEMPLATE` / `render_default_template` | `quant_core.factor.templates` | 骨架模板 |
| `execute_factor` | `quant_core.factor` | 冒烟执行 |
| `MatrixAdapter` | `quant_core.data.adapter` | exploration/CP dry-load 取数, 不进入 factor.py |

**铁律**: factor.py 内**只**从 `quant_core.factor` 导入。

## §1 代码生成

### §1.0 SPEC 强制对齐

每次生成或修改 `exploration/factor.py` 前必须重新通读 `SPEC.md` 与 `THEORY.md`:

1. `SPEC.3` 物理参数、窗口、频率、约束与 `THEORY.md` 推导逐项一致
2. `SPEC.4` 金融映射、信号方向、公式简化与代码实现逐项一致
3. `SPEC.5` 的每个 Dependency/Mask 字段都有 matrix 元数据支撑
4. `SPEC.7` 只作为后续 backtest 参数事实源; construct 不把 `rebalance_period`、`entry_lag`、`n_groups` 等评价参数写进 calc

发现代码实现会偏离 SPEC 或 THEORY 时停止, 先更新 SPEC/THEORY 并等待用户确认, 再继续生成代码。

### §1.1 骨架渲染

调 `render_default_template` 或 `render_multi_factor_template` 生成 factor.py 骨架, 按 SPEC 填充:
- `calc(self, data)` — 实现物理信号计算逻辑
- `dependencies` — matrix 字段依赖
- `masks` — 条件过滤 (如有)
- `post_processing` — 后处理管道

### §1.2 物理模型实现注意事项

| 物理模型类 | 实现要点 |
|-----------|---------|
| 随机过程 (GBM/Heston) | 对数收益率 → 漂移/扩散估计, 窗口参数从 SPEC.3 |
| 热力学类比 | 价格分布 → 温度/熵计算, 注意截面 vs 时序 |
| 波动方程 | 价格序列 → Hilbert 变换 / POD 分解 |
| 多重分形 (MFDFA/DCCA) | 多尺度 DFA, 注意 O(n²) 复杂度 → 向量化 |
| 排列熵 / 序数模式 | 嵌入维度 + 延迟参数, 计算复杂度控制 |
| Rogers-Satchell / Yang-Zhang | OHLC 四价波动率估计 |

### §1.3 factor.py 输出形态

- `exploration/factor.py` 单文件包含全部 `BaseFactor` 子类; 多候选或多阶段物理信号用多 Factor 类表达, 不拆成多个运行脚本
- 每个类必须显式声明 `origin = "research_replication"`、`"matrix_derived"` 或 `"self_built"`; `physics_paper/physics_theory` 是 pipeline 来源类型, 不是 BaseFactor.origin 取值
- 依赖上游 Factor 时, `Dependency.field` 直接写上游 `factor_code`; 由共享 backtest 的 `FactorRunner.run_many` 统一拓扑排序
- `factor.py` 禁止 `main()`、环境变量区间读取、自写 cache、自写 IC/NAV、手写 forward return

## §2 门控协议

> **注**: 频率退化预检 (FDP) 已在上游 `physics-extract` (Phase 0.2 §2) 完成。
> construct 只需读取 SPEC header 中的 `频率退化预检: PASS/WARN/FAIL` 结论即可。

construct 的 CP0-2 与共享 construct 一致, 只是额外检查 `THEORY.md` 与 FDP 结论。`run_physics_checkpoints.py` 必须从 `SPEC.7.1 score` 的 `start/end` 推断 smoke 窗口; 若 `SPEC.7` 不合法, 先补 SPEC, 不回退到旧 `SPEC.8` 回测区间。
`FDP=FAIL` / 缺失 / 格式不合法默认阻断 construct; 只有用户明确确认强制推进时才能传 `--allow-fdp-fail`, 并在后续 align 中标注风险。

### CP0: AST 静态校验

调 `validate_factor(source, cls)` 检查:
- DISALLOWED_IMPORTS
- 8 字段完整
- calc 签名合规
- 无 `.shift` 负数 / bfill / merge
- 每个 BaseFactor 子类显式声明 `origin`

### CP1: 数据 dry-load

加载 factor.py, 验证所有 Dependency 与 Mask 声明的 matrix / 上游 factor 字段可获取。
- FAIL → 数据缺口子流程 (路由到 `/auto-data:matrix-build`)
- 不允许在 physics-construct 内临时手写 raw→matrix 正式逻辑; 需要新 matrix 时遵循共享 construct 的数据支线路径

### CP2: 5-bar smoke

调 `execute_factor` 在真实数据上跑 5 个 bar, 验证 calc 不报错、输出形状正确。

**不验内容**: IC、ICIR、分组单调性、NAV、Alpha 纯度、理论锚点都不在 construct 判断。它们分别归共享 backtest 和 `physics-align full`。

## §3 产物

| 产物 | 路径 |
|------|------|
| factor.py | `factor/research/{user}/{name}/exploration/factor.py` |
| round 目录 | `factor/research/{user}/{name}/rounds/r{N}/` |
| _metadata.json | `rounds/r{N}/_metadata.json` |

## §4 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 上游 skill | [[agent/skills/factor/physics-extract/SKILL.md\|physics-extract]] | SPEC.md + THEORY.md (含 FDP 结论) |
| 下游 skill | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | Phase 3 `run_factor.py` score + `run_backtest.py` 标准回测 |
| 专属脚本 | [[agent/skills/factor/physics-construct/scripts/run_physics_checkpoints.py\|run_physics_checkpoints.py]] | FDP 预检 + CP0-2 smoke (含 THEORY.md 检查) |
| 共享脚本 | [[agent/skills/factor/backtest/scripts/run_params_from_spec.py\|run_params_from_spec.py]] | 解析 `SPEC.7` score 窗口供 smoke 使用 |
| 共享模板 | `quant_core.factor.templates` | factor.py 骨架渲染 |
| 共享校验 | `quant_core.factor.validators` | CP0 AST 校验 |
| 共享执行 | `quant_core.factor.execute_factor` | CP2 smoke |
| 经验辅助 | [[agent/skills/factor/experience/scripts/retrieve_for_phase.py\|retrieve_for_phase.py]] | CP 失败时经验检索 |
