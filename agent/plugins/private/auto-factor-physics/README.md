# Plugin: auto-factor-physics

## 用途

物理因子研究私域插件 — 从物理学/数学视角构建量化因子。研究过程可开放演化, 但最终只允许落地为标准 factor 产物及其派生 cache/pipeline。

## 研究范式

从 arXiv 物理/数学论文或纯物理理论中提取量化信号, 经频率退化预检、理论驱动改进、Alpha 纯度检验, 产出标准因子。

典型物理模型: 布朗运动 / 热力学类比 / 波动方程 / 多重分形 (MFDFA/DCCA) / 排列熵 / Hilbert POD / Rogers-Satchell 波动率。

## 结构

```
auto-factor-physics/
├── README.md          本文档
├── commands/physics.md 入口指令路由
├── scripts/           重建脚本
└── marketplace.json   Claude/Codex 自动发现
```

## Skill 矩阵 (5 专属 + 3 共享)

| Skill | 类型 | Phase | 说明 |
|---|---|---|---|
| arxiv-fetch | 物理专属 | 0.1 | 论文获取 + 可量化性初筛 |
| physics-extract | 物理专属 | 0.2 | 公式提炼 + 金融映射 + 频率退化预检 (FDP) + SPEC.md/THEORY.md 生成 |
| physics-construct | 物理专属 | 2 | factor.py 生成 (BaseFactor) + CP0-2 门控 |
| backtest | 共享 (factor) | 3 | `run_factor.py` 计算 score + `run_backtest.py` 生成标准回测产物 |
| physics-improve | 物理专属 | 2.5 | 瓶颈诊断 + ≤8 改进方向 + 选优迭代 (backtest 后条件触发) |
| physics-align | 物理专属 | 3.5 | 理论对齐审计 + Alpha 纯度检验 (替代研报对齐) |
| standard | 共享 (factor) | 4 | 标准化入库 + StateIndex + Pipeline |
| experience | 共享 (factor) | 旁路由 | 经验蒸馏闭环 |

## 双来源路径

| 来源 | 流程 |
|------|------|
| `physics_paper` | arxiv-fetch → physics-extract → physics-construct → backtest → physics-improve(条件) → physics-align → standard → experience |
| `physics_theory` | physics-extract → physics-construct → backtest → physics-improve(条件) → standard → experience |

## 与 auto-factor-replicate 的关系

- 同属 `private` tier, 同一 `factor` 研究域
- 共享 backtest / standard / experience 3 个 skill
- 共享 quant_core 耦合层 (FactorRunner / `run_score_backtest` / StateIndex / MatrixAdapter)
- 研究产物落同一 `factor/research/{user}/{name}/` 目录, 通过 `manifest.json#pipeline_method.plugin` 区分

## 状态

v1.1.0 对齐 auto-factor-replicate v2.6 的 SPEC.7 + 两段式 backtest 约束; physics 专属 skill 不再维护旧版 factor 生成/简化回测方法。
