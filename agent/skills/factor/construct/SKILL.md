---
name: construct
description: 因子构建工具。从 SPEC.md 生成 factor.py (BaseFactor) + 创建 rounds/r{N}/ 目录 + (条件) 写 strategy.py 复现骨架。仅做静态校验 + 数据 dry-load + 5-bar smoke. 触发词：/auto-factor:construct、构建因子、施工
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 2
depends-on: ["/auto-factor:spec → SPEC.md"]
produces:
  - "factor/research/{user}/{name}/exploration/factor.py"
  - "factor/research/{user}/{name}/rounds/r{N}/"
  - "factor/research/{user}/{name}/rounds/r{N}/strategy.py  ← 条件 (SPEC 声明配套策略时)"
next: /auto-factor:backtest
skip-allowed: true
---

# /auto-factor:construct — 因子构建 (Phase 2)

> **流程位置**: Phase 2 — 上一步: `/auto-factor:spec` | 下一步: `/auto-factor:backtest`
> **交互模式**: 全自动施工, 仅多次自动修复仍失败时才请用户决策.

> **★ 边界界定** (重要):
> - construct **不跑** 完整 `FactorRunner.run()` (那是 backtest Phase A 的硬任务)
> - construct **只做**: 代码静态校验 + 数据 dry-load + 5-bar smoke (验证 calc 跑通) + 写 strategy.py 复现骨架 (条件)
> - 因子值 / IC / 分组 / 8 字段产物**全部归 backtest Phase A** (`/auto-factor:backtest` 在 rounds/r{N}/factors/ 下产出)

---

## §0 可用 quant_core API (本 skill 强制依赖)

> **★ factor.py 公开入口**: 研究因子只 import `quant_core.factor`.
> `legacy.py` 是底层实现文件, 但不是 factor.py 的直接依赖面; BaseFactor / Dependency / PostProcess 和常用后处理步骤均由 `quant_core.factor` 公开导出.
> **construct 写 factor.py 时**: 用 templates.py 渲染骨架 → 按 SPEC 填充 calc + dependencies + post_processing → 用 run_checkpoints.py 做 execute_factor 级 smoke.

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `BaseFactor` | `quant_core.factor` | 因子基类 (8 metadata + dependencies + post_processing + calc) | factor.py 子类化 |
| `Dependency(field, window)` | `quant_core.factor` | matrix 字段依赖 + lookback | factor.py Factor.dependencies |
| `PostProcess(name, method, params, index)` | `quant_core.factor` | 后处理步骤声明 (winsorize / neutralize / standardize) | factor.py Factor.post_processing |
| `WINSORIZE_3SIGMA` / `NEUTRALIZE_INDUSTRY_DEMEAN(field)` / `STANDARDIZE_RANK` | `quant_core.factor` | 预定义常用后处理步骤 (直接引用) | factor.py post_processing tuple |
| `validate_factor(source, cls)` | `quant_core.factor.validators` | ★ AST 静态扫描 (DISALLOWED_IMPORTS / 8 字段 / calc 签名 / `.shift` 负数 / bfill / merge) | scaffold.py 渲染后 + CP0 |
| `load_factor_class` / `load_factor_classes` / `load_factor_module` | `quant_core.factor.registry` | factor.py 标准加载入口 | scaffold.py / smoke 加载 |
| `FactorRegistry` | `quant_core.factor.registry` | 因子动态发现 (替代 `_path_index.yaml`) | 路径定位 |
| `DEFAULT_TEMPLATE` / `render_default_template` | `quant_core.factor.templates` | factor.py 骨架模板 | scaffold.py render |
| `MULTI_FACTOR_CLASS_TEMPLATE` / `render_multi_factor_template` | `quant_core.factor.templates` | 多因子骨架 (单文件多 Factor 类) | scaffold.py render (SPEC §2.7 触发) |
| `execute_factor` | `quant_core.factor` | 逐 bar 冒烟执行, 不算 IC/分组 | CP2 smoke |
| `MatrixAdapter.get_matrix` / `make_loader` | `quant_core.data.adapter` / `quant_core.factor.runner` | matrix + 本文件上游 factor score 加载 | CP1/CP2 smoke |
| `StrategyBase` | `quant_core.strategy` | 策略基类 (init + handle_bar / handle_tick) | rounds/r{N}/strategy.py 子类化 |

**铁律**: factor.py 内**只**从 `quant_core.factor` 导入因子声明符号 (BaseFactor / Dependency / PostProcess / 预定义后处理步骤). 其他 quant_core 模块由 backtest 阶段的 FactorRunner / RQAlphaPlus 内部用, agent 不在 factor.py / strategy.py 内 import 内部模块.

---

## §1 前置准备

### §1.1 前置条件

- `factor/research/{user}/{factor_name}/SPEC.md` 存在 (通过 `FactorRegistry().discover()` 动态发现, `_path_index.yaml` 范式已废弃)
- SPEC 已通过 `agent/skills/factor/spec/scripts/validate_spec.py` 校验

### §1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/scaffold.py` | 从 SPEC.md header 渲染 factor.py (走 `quant_core.factor.templates`) | `.venv/bin/python3 agent/skills/factor/construct/scripts/scaffold.py factor/research/{user}/{name}/SPEC.md` |
| `scripts/scaffold_strategy.py` | 从 SPEC §0 配套策略段渲染最小可运行 strategy.py (走 `StrategyBase`, 消费 Phase A score) | `.venv/bin/python3 agent/skills/factor/construct/scripts/scaffold_strategy.py factor/research/{user}/{name} --round latest --strategies "TopK_Equal:30:M:top"` |
| `scripts/run_checkpoints.py` | 跑 CP0-2 (validate / topology / execute_factor 5-bar smoke), 通过后创建/复用 rounds/rN 并写 `_metadata.json` | `.venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py factor/research/{user}/{name}` |

---

## §2 前置检查 (施工前逐项通过)

### §2.1 数据可用性盘点

检查因子所需数据是否已在本地 matrix / cache 中可用. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单、缓存路径结构、字段分区方式、源间分工规则.

**默认路径 — 主 agent 直接调 matrix-build skill 盘点** (适合 ≤ 5 项数据需求):

读 `agent/skills/data/matrix-build/SKILL.md` §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点.

**可选: 委派 auto-data-ops subagent** (仅 SPEC §5 数据需求 ≥ 6 项 / 上下文压力大):

1. 从 SPEC §5 数据合约逐项提取需求 (资产 / 字段 / 频率 / 年份 / 特殊口径)
2. Agent 工具 + `subagent_type="auto-data-ops"` 发起 read-only 盘点 — subagent 只返 HIT/MISS 列表, 不执行 fetch/build
3. HIT → 记 matrix 名; PARTIAL → AskUser; MISS → AskUser (照搬 subagent 建议源)
4. 用户选源 → `/auto-data:{源}` 落 raw → `/auto-data:matrix-build` 转 matrix → 复验

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明.

### §2.2 ops 算子检查

SPEC 引用 `quant_core.factor.ops` 共享算子时 (P8: 算子是公式文档, 不是 API):

1. Read `quant_core/factor/ops/catalog.yaml` — 确认引用算子存在
2. 验证算子语义与 SPEC 公式定义一致 (查 `operators/<NAME>.md` 公式 + 等价 pandas)
3. 缺失 → `/auto-factor:ops --action build` 创建
4. 接口不匹配 → AskUserQuestion: 扩展算子 vs 因子内适配
5. 输出: `[x]` 存在且匹配 / `[ ]` 缺失需创建

### §2.3 计算性能 (★ 简化, agent 只写 calc)

`Factor.calc` 由 `quant_core.factor.execute_factor` 逐 bar 调度 (frequency: D/W/M/Q/Y). 内部向量化优化, agent 写 calc 时**只需严格按 SPEC §3 信号定义实现**.

**严禁**: factor.py 内自跑 main() 循环 / 自实现 cumprod NAV / 自实现并行 — 这些**全部由 quant_core 接管**.

**云 GPU 路由**: 预估总耗时 > 2 小时 (高频 / 全市场 / ML), AskUser 路由 `/auto-compute:featurize`. 路由前提硬门槛: 因子代码必须含 `import torch / cupy / tensorflow / jax / mlx` (grep 自检) — 不满足则回去重写 calc, 不上 GPU.

---

## §3 施工规则 (P0/P1 两级)

### §3.1 P0 铁律 — 违反即停工

#### SPEC 强制对齐 (每次动代码前)

1. Read SPEC.md 全文, 确认当前版本
2. 实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 窗口 / 数据粒度 / 信号逻辑 / 横截面排序 / 中性化
3. 发现偏差 → **停止施工** → AskUserQuestion 说明: SPEC 定义 / 实现意图 / 差异影响
4. 确认后先更新 SPEC (含版本记录), 再写代码

#### ★ Factor 类是"逐 bar 构建"模型 — 写法决定前视风险

**核心概念**: `Factor.calc(data)` 在每个 bar 单独调用, 计算**当期 bar** 的因子值. `data` 字典中每个 DataFrame 由调用方 (`execute_factor`) **预切片到 bar 之前**.

> 只要 Factor.calc **只读 data 字典传入的内容**、**不读未来日**、**不引外部全局 frame**, 因子计算自然规避前视风险.

```python
class Factor(BaseFactor):
    dependencies = (
        Dependency("close", window=21),    # data["close"] 是 bar 之前最近 21 天切片
    )

    def calc(self, data):
        # data["close"] 已是 (21, N) 切片, 含 bar_date 及之前 20 天
        # 直接用 .iloc[-1] / .pct_change(20) 即可, 无须 PIT / shift 防前视
        return data["close"].pct_change(20).iloc[-1]
```

**P0 铁律仅 2 条**:

| 规则 | 原因 | Good Practice |
|------|------|---------------|
| ★ **只读 `data` 字典传入的 DataFrame**, 不引外部 frame | 外部 frame 可能含未来日 | 因子内部不 import 全局数据 / 不读 .data/raw / 不读其他 cache |
| ★ **若代码内对 matrix.index 做切片, 只能切到 bar 之前** | 切到未来 = 显式前视 | `data["close"].loc[:bar_date]` 或 `.iloc[-window:]` (调用方已切到 bar 之前) |

#### origin 必须显式声明

每个 BaseFactor 子类**必须在类体内显式声明** `origin`, 不允许走基类默认值. `validate_factor` AST 扫描每个 ClassDef body, 必须含字面量 `origin = "..."` 赋值, 否则报错:

```
<class_name> 必须在类体内显式声明 origin (取值 ['matrix_derived', 'research_replication', 'self_built']); 不允许走基类默认值
```

| origin 值 | 含义 |
|---|---|
| `research_replication` | 研报/论文复现因子 |
| `matrix_derived` | 基于 matrix 字段公式衍生 (含上游 factor + matrix 组合; e.g. 中性化 / winsorize / 复合算子聚合) |
| `self_built` | 自研因子 (无外部研究来源) |

#### 单文件 factor.py 含全部 Factor 类

`exploration/factor.py` 单文件含全部 Factor 类:
- research_replication 主因子
- matrix_derived 中间因子, 作为 research_replication 的依赖
- self_built 自研因子 (罕见)

不强制按 origin 分文件 — 单文件拓扑关系一目了然, 单文件 sha 校验, 版本一致.

#### factor_code 引用范式 (跨 factor Dependency)

依赖上游 factor 的因子, `Dependency.field` 直接用 **factor_code (大写)**, 由 FactorRunner 内置 data_loader 自动识别:

```python
class NeutMoneyFlowHfDecay(BaseFactor):
    factor_code = "NEUT_MONEY_FLOW_HF_DECAY"
    origin = "matrix_derived"
    dependencies = (
        Dependency("HF_TECH_MONEY_FLOW_HF_DECAY", window=1),  # ← factor_code, 自动查找
        Dependency("gild_cn_eq_stock_industry_zx1_firstindustrycode",
                    as_industry_dummy=True),
        Dependency("gild_cn_eq_stock_valuation_1d_negotiablemv", window=1),
    )
```

`data_loader` 解析优先级: 本次 run_many 内 factor > FactorRegistry (已 standard 入库) > MatrixCatalog. 详见 backtest skill §2.

#### 拓扑校验 (CP0 之外的扩展检查)

construct 在 CP0 静态校验之外, 新增拓扑校验:

1. `load_factor_classes(factor.py)` 加载全部 BaseFactor 子类
2. 扫每个类的 `dependencies`, 解析 `Dependency.field`:
   - field 在本文件 factor_code 集合中 → factor 内部依赖
   - field 在 FactorRegistry 全局集合中 → 外部 factor 依赖 (已 standard 入库)
   - field 在 MatrixCatalog 中 → matrix 依赖 (叶子节点)
   - 都不命中 → 报错
3. 调 `quant_core.factor.runner.topological_layers(factors)` 检环
4. `FactorRegistry.discover` factor_code 全局唯一 + `assert_no_matrix_collision` factor_code ↔ matrix 名不冲突

#### 财报数据特殊场景 (PIT 视图)

财报 `report_date` 早于 `announce_date`. **调用方** (FactorRunner 内部) 负责把 `data["xxx"]` 切到 bar 之前可见数据 (用 `PointInTimeView.panel()`). Factor.calc 仍只读 data 字典即可, **不在 factor.py 内 import PointInTimeView**.

### §3.2 P1 工程规范

#### quant_core 接口复用

factor.py 内只允许从 `quant_core.factor` 导入因子声明符号. 其他模块由 FactorRunner / RQAlphaPlus 内部用.

```python
# ✅ Good
from quant_core.factor import BaseFactor, Dependency
from quant_core.factor import WINSORIZE_3SIGMA, STANDARDIZE_RANK

# ❌ Bad — 自实现 / 自跑 cache / 自算 IC
from quant_core.data.adapter import CacheWriter   # 仅 runner 内部用
from quant_core.scorer import ic_score             # 仅 runner 内部用
```

#### 其他 P1 规范

| 规范 | 说明 |
|------|------|
| factor.py 输出 | `Factor.calc(data)` 必须返回 pd.Series (当 bar 截面); 整段 DataFrame 由 runner/回测阶段管理 |
| SPEC 同步更新 | 代码改动涉及公式/参数时立即更新 SPEC |
| 参数命名一致性 | SPEC §2 词汇表的参数, 代码必须用该名称 |
| 跨因子共享逻辑 | TTM / 行业中性 / WINSORIZE 等走 `quant_core.factor.ops/operators/*.md` 公式 |

#### 时间参数化 (废弃 main() 范式)

> factor.py **不再** 自写 `main()` + 环境变量读. 任意 start/end 由 `FactorRunner.run(start=X, end=Y)` 接管 (在 backtest 阶段执行). `incremental_ready` 等价于"FactorRunner 接口任意区间可重跑".

---

## §4 施工执行

### §4.1 因子代码骨架 (exploration/factor.py)

```python
# factor/research/{user}/{name}/exploration/factor.py
"""
Factor: {factor_code}
SPEC: factor/research/{user}/{name}/SPEC.md (v{N})
"""

from __future__ import annotations
import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency


class Factor(BaseFactor):
    factor_code = "{FACTOR_CODE}"              # UPPER_SNAKE
    factor_name = "{中文名}"
    author = "{user}"
    version = "0.1.0"
    category = "{value|profit|momentum|liquidity|growth|other}"
    market = "CN_STOCK"                          # / CN_FUT / CN_OPT / CN_BOND / CN_CB / CN_FUND / MULTI
    frequency = "D"                              # D / W / M / Q / Y
    description = "{一句话经济逻辑}"

    dependencies = (
        Dependency("close", window=21),
        Dependency("bp_mrq", window=1),
    )

    def calc(self, data: dict) -> pd.Series:
        close = data["close"]                              # (21, N_symbols)
        momentum = close.iloc[-1] / close.iloc[0] - 1      # 当 bar 截面 Series
        return momentum.rank(pct=True)
```

> **⚠️ factor.py 只定义 Factor 类, 严禁写 main()**.
>
> 跑 FactorRunner 走 backtest Phase A. construct 只做静态校验 + 5-bar smoke.

#### ★ 多因子模式 (单 factor.py 多 Factor 类)

适合一篇研报含多个子因子 / 同 SPEC 对照实验. 工作流:

1. **SPEC §2.7 多因子声明** — 列每个 Factor 类的 metadata
2. **scaffold 渲染** — `scaffold.py` 解析 §2.7, 调 `render_multi_factor_template` 生成多类 factor.py
3. **load_factor_classes 加载** — `load_factor_classes(path)` 取所有 BaseFactor 子类 (主类 `Factor` 排首位 + factor_code 全局唯一)
4. **逐类 CP** — 每个 Factor 类独立跑 CP0-2

### §4.2 ★ rounds/r{N} 创建 (强制)

`run_checkpoints.py` 在 CP0-2 全部通过后, **必须** 创建或复用当前轮次目录, 并写 round metadata:

```python
from quant_core.utils.round_manager import get_current_round_dir, next_round_dir, save_round_metadata

round_dir = get_current_round_dir(base_dir)  # 若 latest 尚未进入 backtest, 复用
round_dir = round_dir or next_round_dir(base_dir)
# → factor/research/{user}/{name}/rounds/r1/  (或 r2 / r3 / ... 按已有轮次递增)
save_round_metadata(round_dir, phases={"construct": "done"}, factor_codes=[...])
```

**轮次复用规则** (沿用 debug/backtest/align 共享):

| 场景 | 处理 |
|------|------|
| 当前 r{N}/ 不存在 | 新建 r1 (或递增) |
| 当前 r{N}/ 存在但无 factors/ 和 strategies/ | 复用当前轮次 |
| 当前 r{N}/ 已有 factors/ 或 strategies/ | 创建 r{N+1} |

写入 `_metadata.json`:

```json
{
  "round": "r1",
  "created_by": "construct",
  "created_at": "2026-05-11T15:30:00",
  "factor_codes": ["MAIN_FACTOR", "SUB_A", "SUB_B"],
  "has_strategy": true,
  "strategy_codes": ["TopK_Equal", "QuintileSpread"],
  "phases": {"construct": "done"}
}
```

### §4.3 ★ 策略复现脚本 (rounds/r{N}/strategy.py — 条件生成)

> **触发条件**: SPEC §0 来源章节 / §3 信号定义中明确描述了"基于因子的交易策略" (e.g. Top-K 等权 / Bottom-K 等权 / 月末调仓规则). 单纯因子值评估(只看 IC/分组)**不**生成 strategy.py.
>
> **脚手架边界**: `scaffold_strategy.py` 只泛化生成 top/bottom 多头等权策略. 多空组合 / 行业内对冲 / Q5-Q1 spread 等含空头或约束的策略, agent 必须按 SPEC 手写 strategy.py 并确保 backtest Phase B 参数支持, 不允许把复杂声明静默降级成 Top-K.

#### §4.3.1 判定流程

施工前 agent 读 SPEC, 自检以下信号:

| SPEC 信号 | 是否生成 strategy.py |
|---|---|
| 原报告含"策略回测结果"章节 (年化/Sharpe/回撤等) | ✅ 生成 |
| 来源类型 = `research_replication` + SPEC §0 摘录提到具体仓位/调仓规则 | ✅ 生成 |
| 来源类型 = `matrix_derived` | ✗ 不生成 (仅评估因子值) |
| 来源类型 = `research_replication` 但原报告只看 IC/分组 | ✗ 不生成 |
| SPEC §3 信号定义中含"持仓/调仓/对冲"等关键词 | ✅ 生成 |

判定不确定 → AskUserQuestion: "SPEC 是否包含需要复现的配套策略? [是/否/不确定]"

#### §4.3.2 strategy.py 最小可运行脚本 (走 quant_core.strategy.StrategyBase)

```python
# factor/research/{user}/{name}/rounds/r{N}/strategy.py
"""
Strategy: 因子 {factor_code} 的配套策略复现 (源自 SPEC §0 原报告)
仅本轮回测使用, 不入 strategy/standard/.
"""

from __future__ import annotations
import pandas as pd

from quant_core.strategy import StrategyBase


class TopKEqualWeightStrategy(StrategyBase):
    """复现原报告 §X.X: 每月末取因子 Top-K, 等权持有."""
    strategy_code = "FACTOR_BT_{factor_name}_TOPK_EQUAL"
    tags = {"category": "factor_replication", "based_on_factor": "{factor_code}", "is_temporary": True}

    def __init__(self, top_k: int = 30, rebalance: str = "M"):
        self.top_k = top_k
        self.rebalance = rebalance
        self.long_side = "top"           # top / bottom
        self._factor_score_dir = None    # 由 backtest Phase B 注入 rounds/rN/factors

    def init(self, context):
        # 从 rounds/rN/factors/<FACTOR_CODE>/score.parquet 读取因子值
        self._scores = self._load_factor_scores()

    def handle_bar(self, context, bar_dict):
        # 到调仓 key 时取最近一期 score, 按 long_side 选 Top/Bottom-K, 调 order_target_percent
        # 生成脚本必须无 NotImplementedError; SPEC 更复杂时 agent 在此基础上细化
        return
```

#### §4.3.3 多策略约束

| 项 | 约束 |
|---|---|
| 单文件 | 一个 strategy.py 含全部策略 class (类似 factor.py 多 Factor 模式) |
| 主类命名 | 主策略类自由命名 (无 `Factor` 强制约束), 由 SPEC §0 决定 |
| strategy_code 全局唯一 | 走 `FACTOR_BT_{factor_name}_{variant}` 命名模式, 全局 grep 不冲突 |
| dependencies | 仅依赖 Phase A 的 factor cache + matrix 价格. **不依赖**其他策略 cache |
| is_temporary | tags 必须含 `is_temporary: True`, 表示**不**入 strategy/standard/ |
| 可运行性 | 生成脚本必须可 import、可实例化、`init/handle_bar` 不抛 NotImplementedError |
| 泛化范围 | 脚手架仅支持 top/bottom 多头等权; long-short/spread/hedge 必须手写, 不静默降级 |
| 中间脚本 | 草稿 / 探索 notebook 放 `exploration/` 不放 rounds/r{N}/ |

### §4.4 Checkpoint 协议 (CP0-2, 仅 smoke 级)

> **★ 重大调整**: construct 不跑 FactorRunner.run() (那是 backtest Phase A). 只跑 3 个 smoke 级 CP — 验证代码合规 + 数据可加载 + calc 跑通 5 bar.

#### CP0: validate_factor 静态扫描

| 维度 | 说明 |
|------|------|
| **执行** | `validate_factor(source, Factor)` AST 检查 |
| **PASS** | 8 metadata 字段齐 + calc 签名规范 + DISALLOWED_IMPORTS 不命中 (subprocess/socket/requests) + `.shift(-N)` 不命中 + `bfill` 不命中 + `merge` 不带 `direction='backward'` 不命中 |
| **FAIL** | 命中任一 → 立即报告 + AskUser |

#### CP1: 数据加载 dry-load (shape)

| 维度 | 说明 |
|------|------|
| **执行** | `run_checkpoints.py` 用 `make_loader` 解析 leaf matrix / 外部 standard factor / 本文件上游 factor, 按 dependency.window / 本地拓扑 / frequency 推断短 smoke 窗口 |
| **PASS** | 字段能加载并让 `execute_factor` 产出非空 factor_values; universe 覆盖率可诊断 |
| **FAIL** | 字段加载失败 → 主 agent 调 `MatrixCatalog.suggest()` 复核 matrix 名 (大批量盘点可委派 auto-data-ops) |

#### CP2: 5-bar smoke calc

| 维度 | 说明 |
|------|------|
| **执行** | 按 `topological_layers()` 对每个 Factor 类跑 `execute_factor(..., data_loader=loader)` 短区间; 本文件内部上游 score 只写临时目录, 为下游 lookback 可多预热少量 bar |
| **PASS** | factor_values 非空 + 横截面 std ≠ 0 (避免常数因子) + null_rate < 100% |
| **不验** | ★ 数值是否对 / IC 是否高 / 分组是否单调 — 这些归 **backtest Phase A**, construct 不验 |
| **FAIL** | calc 抛异常 → 经验辅助 (§4.5) + AskUser |

> **设计**: 5-bar smoke 足以暴露 calc 实现 bug (column 错位 / index 不对齐 / dependency 取错), 同时避免拖慢 construct 阶段. 全区间因子值由 backtest Phase A 一次性算清.

### §4.5 经验辅助 (CP 失败时触发)

当 CP 自动修复 1 次仍失败时:

1. 触发条件: 首次自动修复后 re-run 仍 FAIL
2. 执行: 引用 `agent/skills/factor/experience/references/retrieval_protocol.md` 调用 subagent, `phase="construct"`, `concern` 描述失败模式 (e.g. "CP2 calc shape mismatch")
3. 匹配 → 应用建议修复
4. 仍失败 → AskUser, 附经验检索结果
5. 记录: `cite_experience.py --phase construct`

> AQH 当前状态: experience skill 待 M2+ 迁入.

### §4.6 构建摘要

```
【构建摘要】 {factor_name}

CP0 (validate_factor):  PASS — 8 字段 OK + calc 签名规范 + 无 DISALLOWED 命中
CP1 (数据 dry-load):    PASS — close (5×300) bp_mrq (5×300), 5 bar shape OK
CP2 (5-bar smoke):      PASS — factor_values 非空 + cs_std=0.45 + null_rate=3.2%

生成文件:
  factor/research/{user}/{name}/exploration/factor.py            ← 主稳定本
  factor/research/{user}/{name}/rounds/r{N}/                     ← 轮次目录
  factor/research/{user}/{name}/rounds/r{N}/strategy.py          ← 配套策略 (条件)
  factor/research/{user}/{name}/rounds/r{N}/_metadata.json       ← {factor_codes, has_strategy, phases}

下一步: /auto-factor:backtest factor/research/{user}/{name} --round r{N}
  (Phase A: factors/ 因子值硬任务 + Phase B: strategies/ 策略复现 可选)
```

### §4.7 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| SPEC 实现方式有多种 → 影响结果 | 说明差异对表现的影响 |
| CP1 数据 shape 与 SPEC 偏差 > 10% | 实际 vs 预期, 可能原因 |
| ops 算子接口不完全匹配 | 改算子 markdown vs 因子内适配 |
| §4.3 配套策略判定不确定 | "SPEC 是否含需复现的策略? [是/否/不确定]" |
| 多策略命名/差异化不清晰 | 列出策略候选 + 字段定义请用户选 |
| 预估总耗时 > 2 小时 (高频/全市场/ML) | 云端路由 vs 本地 (详见 §2.3) |

---

## §5 下一步路由

construct 完成 (CP0-2 全 PASS + r{N} 创建 + strategy.py 条件生成) 后:

| 下一步 | 条件 | 说明 |
|---|---|---|
| `/auto-factor:backtest` | 默认 | Phase A (硬, FactorRunner 跑所有 Factor 类 → factors/) + Phase B (可选, RQAlphaPlus 跑 strategy.py → strategies/) |

> **完整流程**: spec → construct → backtest → align → standard.
> **construct 边界**: 静态合规 (CP0) + 数据可达 (CP1) + calc 可跑通 (CP2) + r{N} 创建 + strategy.py (条件). **不构成因子有效性判断**.
> 数值对账归 align(full); 完整回测 + 业务嗅探归 backtest Phase A.
