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
> - 因子值 / IC / 分组 / 8 字段产物**全部归 backtest**

## §0 可用 quant_core API

与 auto-factor-replicate:construct §0 相同:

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
| `MatrixAdapter` | `quant_core.data.adapter` | matrix 取数 |

**铁律**: factor.py 内**只**从 `quant_core.factor` 导入。

## §1 代码生成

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

## §2 门控协议

> **注**: 频率退化预检 (FDP) 已在上游 `physics-extract` (Phase 0.2 §2) 完成。
> construct 只需读取 SPEC header 中的 `频率退化预检: PASS/WARN/FAIL` 结论即可。

### CP0: AST 静态校验

调 `validate_factor(source, cls)` 检查:
- DISALLOWED_IMPORTS
- 8 字段完整
- calc 签名合规
- 无 `.shift` 负数 / bfill / merge

### CP1: 数据 dry-load

加载 factor.py, 验证所有 Dependency 声明的 matrix 字段可获取。
- FAIL → 数据缺口子流程 (路由到 `/auto-data:matrix-build`)

### CP2: 5-bar smoke

调 `execute_factor` 在真实数据上跑 5 个 bar, 验证 calc 不报错、输出形状正确。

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
| 下游 skill | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | Phase 3 FactorRunner 批量回测 |
| 专属脚本 | [[agent/skills/factor/physics-construct/scripts/run_physics_checkpoints.py\|run_physics_checkpoints.py]] | FDP 预检 + CP0-2 smoke (含 THEORY.md 检查) |
| 共享模板 | `quant_core.factor.templates` | factor.py 骨架渲染 |
| 共享校验 | `quant_core.factor.validators` | CP0 AST 校验 |
| 共享执行 | `quant_core.factor.execute_factor` | CP2 smoke |
| 经验辅助 | [[agent/skills/factor/experience/scripts/retrieve_for_phase.py\|retrieve_for_phase.py]] | CP 失败时经验检索 |
