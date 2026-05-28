---
name: physics-extract
description: 物理因子信号提取。从论文中提炼物理公式、映射金融时序、频率退化预检、生成 SPEC.md。触发词：/auto-factor-physics:physics-extract、公式提取、信号提炼
argument-hint: [factor_name | arxiv_id]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
phase: 0.2
depends-on: ["/auto-factor-physics:arxiv-fetch → 论文 PDF (可选)"]
produces:
  - "factor/research/{user}/{name}/SPEC.md"
  - "factor/research/{user}/{name}/THEORY.md"
  - "factor/research/{user}/{name}/manifest.json"
next: /auto-factor-physics:physics-construct
skip-allowed: false
---

# /auto-factor-physics:physics-extract — 信号提取 (Phase 0.2)

> **流程位置**: Phase 0.2 — 上一步: `arxiv-fetch` (可选) | 下一步: `physics-construct`
> **核心职责**: 从论文/理论提炼可量化信号 → 频率退化预检 → 生成正式 SPEC.md
> **原 auto-physics**: 对应旧 `physics-extract` skill 的核心逻辑

## §0 与 quant_core.factor 的强对齐

SPEC.md 的每个字段最终落地到 `quant_core.factor` API:

| SPEC 字段 | quant_core.factor 落点 |
|---|---|
| header 8 字段 (factor_code/factor_name/author/version/category/market/frequency/description) | `BaseFactor.{...}` class 属性 |
| `SPEC.3` 周期参数 | `execute_factor._filter_rebal_dates` |
| `SPEC.5` 数据合约 | `Dependency(field, window)` + `MatrixAdapter` |
| `SPEC.4` 信号定义 | `Factor.calc(self, data)` |
| `SPEC.5` mask 声明 | `BaseFactor.masks` |
| `SPEC.6` 因子集声明 | 多 Factor 类 / matrix_derived 拓扑 |
| `SPEC.7` Backtest 参数表 | `FactorRunner.run_many(...)` score 参数 + `FactorScoreBacktestParams(...)` 标准回测参数 + runtime artifact 输入 |
| `SPEC.8` Backtest 预期 | physics-align full 基于共享 backtest 标准产物对账, 不作为执行参数源 |
| `SPEC.9` 前视清单 | `validate_factor()` AST 扫描 |

**硬约束**: 物理因子也必须使用 auto-factor-replicate 的新版 `SPEC.7` 参数契约。`physics-extract` 生成 SPEC 时不得把回测区间、持有期、建仓延迟、分组数、复权口径、winsorize/standardize、中性化、runtime/checkpoint 输入写在散文里, 也不得继续使用 legacy `horizons` 作为主参数。

## §1 公式提炼

### §1.1 论文精读 (有论文时)

从 arxiv-fetch 产出的 PDF 中提取:

1. **关键公式清单**: 论文中所有可量化的数学/物理公式, 标注 Eq. 编号
2. **物理模型假设**: 模型对市场的类比假设 (如价格≈粒子位置, 波动率≈温度)
3. **参数清单**: 每个参数的物理含义 + 论文默认值 + 可取值范围
4. **特征时间尺度**: 模型的自然时间尺度 (影响降频可行性)

### §1.2 金融映射

将物理量映射到金融时序数据:

| 物理量 | 常见映射 | matrix 数据源 |
|--------|---------|-------------|
| 粒子位置 | 对数价格 ln(close) | `close` |
| 粒子速度 | 对数收益率 | `close` → diff(ln) |
| 温度/能量 | 波动率 / 成交额 | `close` / `amount` |
| 粒子数密度 | 换手率 | `turnover` |
| 外场 | 市场因子 / 行业因子 | Barra |
| 熵 | 信息熵 / 排列熵 | `close` → ordinal patterns |
| 分形维数 | Hurst / MFDFA 谱 | `close` → DFA |

### §1.3 信号候选

从映射结果中识别 1~N 个候选信号:
- 每个候选: 名称 + 公式 + 输入变量 + 预期方向 (正/负) + 物理直觉

多候选时:
- **非交互模式** (默认): 全部保留, 在 SPEC 中声明多 Factor 类
- **交互模式**: AskUserQuestion 展示候选列表, 让用户选择

## §2 频率退化预检 (FDP)

学术论文信号通常基于高频数据, 必须预评估降频可行性:

### §2.1 理论分析

| 检查项 | 方法 | 通过标准 |
|--------|------|---------|
| 特征时间尺度 | 从公式推导或论文引用 | ≥ 目标频率 (日频因子需 ≥ 1 天) |
| 信息衰减速率 | 自相关衰减估计 | 半衰期 ≥ 预期持仓周期 |
| 样本量需求 | 参数数 × 最小样本倍数 | 可用截面数 ≥ 阈值 |

### §2.2 仿真验证 (可选, 计算密集)

使用仿真器在合成数据上验证:

| 仿真器 | 适用模型 | 说明 |
|--------|---------|------|
| GBM (几何布朗运动) | 基准对照 | 最简单的随机过程 |
| Heston | 随机波动率模型 | 含 vol-of-vol + mean-reversion |
| Jump-diffusion (Merton) | 跳跃扩散 | 含 Poisson 跳跃 |
| 序数模式仿真器 | 排列熵 / Circulance | 专用于序数因子 |
| 多重分形仿真器 | MFDFA / DCCA / ρ_q | 专用于分形因子 |

仿真流程:
1. 生成 N 条模拟路径 (日频, 按 SPEC 参数)
2. 在模拟数据上计算因子值
3. 计算不同频率 (日/周/月) 下的 IC profile
4. **判定**: 目标频率下 |IC| > 0.02 且 p < 0.05 → PASS; 否则 WARN/FAIL

### §2.3 FDP 结论

- **PASS** → 频率退化可行, 继续
- **WARN** → 存疑, 标注在 SPEC header, 继续 (用户可在 physics-align 审视)
- **FAIL** → AskUserQuestion: "频率退化预检表明信号在 {target_freq} 下不显著. 选项: (a) 调整目标频率 (b) 修改信号公式 (c) 强制继续 (d) 放弃此候选"

## §3 SPEC 生成

基于提炼结果生成正式 SPEC.md, 遵循 auto-factor-replicate:spec 的标准 `SPEC.1`-`SPEC.9` 章节结构。物理字段只作为 header 扩展和 `THEORY.md` 补充, 不改变共享 factor SPEC 契约。

### §3.1 物理因子 SPEC 额外字段

SPEC header 必须包含:
```markdown
> - **来源类型**: `physics_paper` 或 `physics_theory`
> - **物理分支**: `stochastic_process` / `thermodynamics` / `wave_equation` / `fractal` / `information_theory` / `other`
> - **模型假设**: (简述物理模型对市场的类比假设)
> - **频率退化预检**: `PASS` / `WARN` / `FAIL` + 理由
> - **arXiv ID**: `XXXX.XXXXX` (有论文时)
```

### §3.2 THEORY.md 生成

独立产出 `THEORY.md`, 记录:
- 完整的物理推导过程 (从论文公式到金融信号)
- 参数映射表 (物理含义 ↔ 金融含义)
- 模型局限性分析
- 频率退化分析细节

### §3.3 参数边界与 Backtest 契约

物理模型参数和回测评价参数必须分层声明:

| 参数类型 | 写入位置 | 示例 | 规则 |
|---|---|---|---|
| 物理公式参数 | `SPEC.3` | 嵌入维度、延迟阶数、分形尺度、温度窗口、POD 模态数 | 必须有物理含义、单位、当前值、约束和来源; 不得为了回测表现静默调参 |
| 因子刷新频率 | header `frequency` | `D` / `W` / `M` | 只控制 score 计算频率, 不代表持有期 |
| score 计算参数 | `SPEC.7.1` | `start/end/universe/close_field/adj_factor_field` | `start/end` 必填; `adj_factor_field` 必填, 不复权写 `None` |
| 标准回测参数 | `SPEC.7.2` | `rebalance_period/entry_lag/n_groups/direction/winsorize_sigma/standardize` | `rebalance_period` 替代 legacy `horizons`; `winsorize_sigma` 与 `standardize` 必须显式写值或 no-op |
| 截面处理阶段 | `SPEC.7.2.1` | factor post_process vs backtest preprocess | 同类处理不得无说明重复执行; 域不同才允许并写清楚 |
| runtime/artifact | `SPEC.7.4` | checkpoint、GPU 环境、仿真 artifact | 模型/checkpoint 因子必填; `inference_only` 缺 artifact 时不得进入 backtest |

**数据妥协禁止项**: 若 FDP、dry-load、backtest 暴露数据起点/字段/频率不足, 不得自行降低窗口、缩短持有期、改频率或换字段。必须停下来说明影响的 `SPEC.3` 或 `SPEC.7` 参数, 让用户在修数据、改区间、改参数之间做业务决策。

### §3.4 前置检查

- 调 `FactorClassRegistry().discover()` 检查同名/近似因子
- 调 `retrieve_for_phase.py` (phase=physics-extract) 从 `.data/experience/auto-factor-physics/` 检索相似因子经验
- 调 `validate_spec.py` 校验 SPEC 结构合规
- 调 `validate_physics_spec.py` 校验物理 header + THEORY.md + FDP; 该脚本会先复用共享 `validate_spec.py`, 因此 `SPEC.7` 缺失或结构不合规必须在本阶段修正

## §4 产物

| 产物 | 路径 | 说明 |
|------|------|------|
| SPEC.md | `factor/research/{user}/{name}/SPEC.md` | 正式因子规约 |
| THEORY.md | `factor/research/{user}/{name}/THEORY.md` | 物理推导记录 |
| manifest.json | `factor/research/{user}/{name}/manifest.json` | pipeline_method = auto-factor-physics |

## §5 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 上游 skill | [[agent/skills/factor/arxiv-fetch/SKILL.md\|arxiv-fetch]] | 论文获取 |
| reference | [[agent/skills/factor/physics-extract/references/data_branches.md\|data_branches.md]] | 数据分支路由 (pv/fd/ae) |
| 专属校验 | [[agent/skills/factor/physics-extract/scripts/validate_physics_spec.py\|validate_physics_spec.py]] | 物理 SPEC 合规检查 (header + THEORY.md + FDP) |
| 专属模板 | [[agent/skills/factor/physics-extract/templates/spec_physics_header.md\|spec_physics_header.md]] | 物理因子 SPEC header 额外字段模板 |
| 专属模板 | [[agent/skills/factor/physics-extract/templates/theory_template.md\|theory_template.md]] | THEORY.md 推导记录模板 |
| 共享校验 | `validate_spec.py` (agent/skills/factor/spec/scripts/) | SPEC 结构校验 (复用) |
| 经验检索 | `retrieve_for_phase.py` (agent/skills/factor/experience/scripts/) | 前视经验检索 |
| quant_core | `FactorClassRegistry().discover()` | 因子族检测 |
