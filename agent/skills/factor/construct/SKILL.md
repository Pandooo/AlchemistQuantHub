---
name: construct
description: 因子构建工具。从 SPEC.md 全自动生成因子代码 (factor.py + quant_core.factor.legacy.BaseFactor)，逐步验证 checkpoint，输出构建摘要。触发词：/auto-factor:construct、构建因子、施工
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 2
depends-on: ["/auto-factor:spec → SPEC.md"]
produces: ["factor/research/{user}/{name}/exploration/factor.py"]
next: /auto-factor:backtest
skip-allowed: true
---

# /auto-factor:construct — 因子构建 (Phase 2)

> **流程位置**: Phase 2/4 — 上一步: `/auto-factor:spec` | 下一步: `/auto-factor:backtest`
> **交互模式**: 全自动施工，用户触发后等结果。仅多次自动修复仍失败时才请用户决策。

---

## §0 可用 quant_core.factor API (本 skill 强制依赖, 不自写替代)

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `BaseFactor` | `quant_core.factor.legacy` | 因子基类, 8 metadata 字段 + dependencies + calc | factor.py 子类化 |
| `Dependency(field, window)` | `quant_core.factor.legacy` | 声明 matrix 字段依赖 + lookback 窗口 | factor.py Factor.dependencies |
| `execute_factor` | `quant_core.factor.execute` | 底层逐 bar 调度器 (按 frequency filter 调仓日) | FactorRunner 内部调用, agent 不直接用 |
| `FactorRunner / FactorResult` | `quant_core.factor.runner` | ★ 标准因子计算器 (deterministic 计算 + IC + 分组 + 净值 + 结果对象) | run_checkpoints.py 入口 (align 阶段 spec_diff.py 也用) |
| `load_factor_class` / `load_factor_classes` / `load_factor_module` | `quant_core.factor.registry` | 标准 factor.py 加载入口 (替代自写 importlib) | run_checkpoints.py / scaffold.py 加载 |
| `validate_factor(source, cls)` | `quant_core.factor.validators` | ★ 代码合规校验 (DISALLOWED_IMPORTS 防 subprocess/socket/requests + 8 字段齐 + calc 签名规范) | scaffold.py 渲染后立即跑 + run_checkpoints.py CP0 |
| `DEFAULT_TEMPLATE / render_default_template` | `quant_core.factor.templates` | factor.py 骨架模板 (BaseFactor 风格) | scaffold.py render |
| `FactorRegistry` | `quant_core.factor.registry` | 因子发现/列表/重建 catalog | spec skill 完稿后 rebuild_catalog |
| `ReplayCache / FactorValueCache` | `quant_core.factor.cache` | 因子值回放缓存 (parquet, 默认 `.data/cache/_replay/`) | FactorRunner.run(replay_cache=...) 注入实现 round 暂存 |

**铁律**: agent 在 factor.py / scripts 中**只**从 `quant_core.factor` 导入, 严禁自写 importlib / 自实现 cache / 自实现 IC 计算 (违 P1).

---

## §1 前置准备

### §1.1 前置条件

- `factor/research/{user}/{factor_name}/SPEC.md` 存在 (通过 `FactorRegistry().discover()` 动态发现, `_path_index.yaml` 范式已废弃)
- SPEC 已通过 `agent/skills/factor/spec/scripts/validate_spec.py` 校验 (BaseFactor 8 字段 header + 7 必填章节 + 📖/[假设] 标注 + §4.3 锚点存在性 — 数值对账归 align)

### §1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/scaffold.py` | 从 SPEC.md header 渲染 factor.py 骨架 (走 `quant_core.factor.templates.DEFAULT_TEMPLATE`, 零拼字符串) | `.venv/bin/python3 agent/skills/factor/construct/scripts/scaffold.py factor/research/{user}/{name}/SPEC.md` |
| `scripts/run_checkpoints.py` | 走 `FactorRunner.run(save_cache=False)` 跑 Checkpoint 1-4 (P1: deterministic 计算落点) | `.venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py factor/research/{user}/{name} --start ? --end ?` |

---

## §2 前置检查 (施工前逐项通过)

施工前三项检查按序执行，全部 PASS 后进入 §4 施工执行。

### §2.1 数据可用性盘点

检查因子所需数据是否已在本地 matrix / cache 中可用。

**数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单、缓存路径结构、字段分区方式、源间分工规则。

**默认路径 — 主 agent 直接调 matrix-build skill 盘点** (适合 ≤ 5 项数据需求):

读 `agent/skills/data/matrix-build/SKILL.md` §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点.

**可选: 委派 auto-data-ops subagent** (仅 SPEC §5 数据需求 ≥ 6 项 / 上下文压力大):

**步骤**:

1. 从 SPEC §5 数据合约逐项提取需求（资产范围 / 字段 / 频率 / 年份 / 特殊口径）
2. 用 **Agent 工具** + `subagent_type="auto-data-ops"` 发起 **read-only 盘点** (模板见下) — subagent 只返结构化 HIT/MISS 列表, 不执行 fetch/build
3. 消化 subagent 返回:
   - **HIT** → 记录 matrix 名 / 主键 / 覆盖年份 / 字段要点，原样带入施工代码
   - **PARTIAL** → AskUserQuestion: 接受现状 / 补齐 / 替代口径
   - **MISS** → AskUserQuestion: 请用户决定补数据及源（**不预列固定源选项**，照搬 subagent 建议源 + "其他"/"跳过"）
4. 用户选定补源后 → 路由到 `/auto-data:{源}` 落 raw → `/auto-data:matrix-build` 转 matrix → 再次委派 subagent 复验

**subagent 调用模板**（不要贴具体路径/源名示例，会锚定 subagent 产生偏差）:

```
任务: 为因子 {因子名} (factor/research/{path}/) 做本地数据可用性盘点 (read-only, 不拉取新数据)。

SPEC §5 数据合约的数据需求:
  - 需求 A: {资产范围 / 字段 / 频率 / 特殊口径}
  - 需求 B: ...
回测区间: {start}~{end}

对每项需求独立判断:
  (a) 本地 matrix / cache 是否有可直接消费的数据? 如有, 给出完整 matrix_name + 字段映射
  (b) 若缺失或部分覆盖, 说明缺什么并建议补齐方案 (raw 源 + matrix-build 转换形态)

每项需求回答 HIT / PARTIAL / MISS 三选一 + 可执行的下一步。
禁止 Write/Edit; 禁止调用 /auto-data 拉数据。
```

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明。内容一律来自 subagent 返回，不编造。

**资产列表与 universe**:

```python
from quant_core.data.universe import Universe

# 内置 universe
universe = Universe.hs300()           # / csi500 / csi1000
# 自定义
universe = Universe.custom(["000001.XSHE", "000002.XSHE", ...])
# 在某日的成员
members = universe.members_for_date("2024-12-31")
```

### §2.2 ops 算子检查

当 SPEC 引用了 `quant_core.factor.ops` 共享算子时（P8: 算子是公式文档, 不是 API）:

1. **Read `quant_core/factor/ops/catalog.yaml`** — 确认引用的算子全部存在
2. 验证算子语义与 SPEC 公式定义一致 (查 `operators/<NAME>.md` 公式描述 + 等价 pandas)
3. 缺失 → 触发 `/auto-factor:ops --action build` 创建新算子 markdown
4. 接口不匹配 → AskUserQuestion: 扩展算子还是因子内适配?
5. 输出: `[x]` 存在且匹配 / `[ ]` 缺失需创建

> **算子使用方式** (P8): agent 看 `<NAME>.md` 的公式 + 等价 pandas, **自己生成代码**, 不调用算子函数 (因为没有). 数据飞轮 = 增量更新 markdown.

### §2.3 计算性能 (★ 简化, agent 只写 calc, 不写优化)

**Factor.calc 由 `quant_core.factor.execute_factor` 逐 bar 调度** (BaseFactor.frequency 字段控制频率: D 每交易日 / W 每周末 / M 每月末 / Q 每季末 / Y 每年末). 内部已做向量化优化, agent 写 calc 时**只需严格按 SPEC §3 信号定义逻辑实现**, 不必自行考虑性能.

**严禁**: agent 在 factor.py 内自跑 main() 循环 / 自己写 cumprod NAV / 自己写并行调度 — 这些**全部由 quant_core 接管**.

**云 GPU 路由**: 当预估总耗时 > 2 小时 (高频/全市场/ML), AskUser 路由 `/auto-compute:featurize`. 触发条件:

| 信号组合 | 预估耗时 | 行动 |
|---------|---------|------|
| 日频 + <全市场 + 纯因子 | < 10 min | 本地 |
| 日频 + 全市场 + 纯因子 | 10 min ~ 2 小时 | 本地 |
| **分钟频 + 任意规模** | **1-8 小时** | **→ AskUser → `/auto-compute:featurize`** |
| **ML/DL + 无本地 GPU** | **数小时-天** | **→ AskUser → `/auto-compute:featurize`** |

路由前提硬门槛: 因子代码必须含 `import torch / cupy / tensorflow / jax / mlx` (grep 自检) — 不满足则不路由云端 (纯 numpy/pandas 性能瓶颈是 Python 循环写得不对, 应回去重写 calc 让 quant_core 接管, 不是上 GPU).

本机能力速查:
```bash
sysctl -n hw.ncpu && sysctl -n hw.memsize | awk '{printf "%.0f GB\n", $0/1024/1024/1024}'
python3 -c "import torch; print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO GPU')" 2>/dev/null
```

---

## §3 施工规则 (P0/P1 两级)

### §3.1 P0 铁律 — 违反即停工

#### SPEC 强制对齐 (每次动代码前)

1. Read SPEC.md 全文，确认当前版本
2. 将实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 窗口大小 / 数据粒度 / 回测区间 / 信号逻辑 / 横截面排序方式 / 中性化设置
3. 发现偏差 → **停止施工** → AskUserQuestion 说明: SPEC 定义 / 实现意图 / 差异影响
4. 确认后先更新 SPEC（含版本记录），再写代码

#### ★ Factor 类是"逐 bar 构建"模型 — 写法决定前视风险

**核心概念**: `Factor.calc(data)` 在每个 bar (交易日) **单独**调用一次, 计算**当期 bar** 的因子值。`data` 字典中的每个 DataFrame 由调用方 (`execute_factor`) **预先切片到该 bar 之前**, 因此:

> 只要 Factor.calc **只读 data 字典传入的内容**、**不读未来日**、**不引外部全局 frame**, 因子计算自然规避前视风险。

```python
class Factor(BaseFactor):
    dependencies = (
        Dependency("close", window=21),    # 调用方保证 data["close"] 是 bar 之前最近 21 天
    )

    def calc(self, data):
        # data["close"] 已是 (21, N) 切片, 包含 bar_date 及之前 20 天
        # 直接用 .iloc[-1] 取当期 bar, 用 .pct_change(20) 算 20 日动量
        # ⚠ 无须显式做 PIT / merge_asof / shift 防前视, 因为 data 本身就是过去切片
        return data["close"].pct_change(20).iloc[-1]
```

**所以 P0 铁律仅 2 条**:

| 规则 | 原因 | Good Practice |
|------|------|---------------|
| ★ **只读 `data` 字典传入的 DataFrame**, 不引外部 frame | 外部 frame 可能含未来日 | 因子内部不 import 全局数据 / 不读 .data/raw / 不读其他 cache |
| ★ **若代码内对 matrix.index 做切片, 只能切到 bar 之前** (含 bar 自己) | 切到未来 = 显式前视 | `data["close"].loc[:bar_date]` 或直接用 `.iloc[-window:]` (调用方已切到 bar 之前) |

#### 财报数据特殊场景 (PIT 视图)

财报 `report_date` 早于 `announce_date`. **调用方** (FactorRunner 内部) 负责把 `data["xxx"]` 切到 bar 之前可见数据 (用 `PointInTimeView.panel()`). Factor.calc 仍只读 data 字典即可, **不在 factor.py 内 import PointInTimeView**.

#### 其他 (可不做, 但建议)

- `rolling/expanding` 指定 `min_periods=window` 避免首期虚高 (window 内不足数据时返 NaN)
- 横截面计算用 `axis=1` (同 bar 内 cross-section)

> **总结**: AQH 因子层 P0 不再过度防前视 — 调用方 (`execute_factor`) 已保证 data 字典是 bar 之前的切片. 因子作者只需"老实地基于 data 算", 不引外部 frame, 不切到未来, 即合规.

### §3.2 P1 工程规范 — 必须遵守

#### quant_core 接口复用

factor.py 内只允许 `from quant_core.factor import BaseFactor, Dependency` (详见 §0 API 表). 其他 quant_core 模块 (MatrixAdapter / scorer / cache 等) 由 FactorRunner 内部用, **agent 不在 factor.py 内 import**.

```python
# ✅ Good
from quant_core.factor import BaseFactor, Dependency

# ❌ Bad — 自实现 / 自跑 cache / 自算 IC
class MyAdapter: ...                          # 走 MatrixAdapter (runner 内部)
def my_pit_panel(...): ...                    # 走 PointInTimeView (runner 内部)
from quant_core.data.adapter import CacheWriter  # 仅 runner 内部用, agent 不直接 import
```

#### 其他 P1 规范

| 规范 | 说明 |
|------|------|
| factor.py 输出 | `Factor.calc(data)` 返回 pd.DataFrame (date×symbol) 或 pd.Series (单期 cross-section); 列与 universe 对齐 |
| SPEC 同步更新 | 代码改动涉及公式/参数时立即更新 SPEC（参数表、公式、数值示例三处对齐） |
| 参数命名一致性 | SPEC 词汇表标注"统一名称"的参数，代码必须用该名称 |
| 跨因子共享逻辑 | TTM / QFA / IndustryNeutralize / WINSORIZE 等必须走 `quant_core.factor.ops/operators/*.md` 公式 (agent 看公式生成代码), 禁止 factor/research/ 下重复实现 |
| 结果对象 lineage | 因子计算需 emit 结果对象, lineage 含 data_sources (matrix 名) + parent_factors (上游因子 cache) |

#### 时间参数化 (废弃 main() 范式, 由 FactorRunner 接管)

> **已废弃**: factor.py 不再自写 `main()` + 环境变量读 (`AQH_FACTOR_START_YEAR` 等). 任意 start/end 区间扩展由 `FactorRunner.run(start=X, end=Y)` 接管 — `incremental_ready` 等价于"通过 FactorRunner 接口任意区间可重跑" (由 standard skill 验证).

```python
# ✅ 参数命名 — 与 SPEC §2 词汇表统一
lookback = 20   # ← SPEC 里叫 lookback, 代码也叫 lookback
ma = close.rolling(lookback, min_periods=lookback).mean()

# ❌ 命名冲突 — 语义相同但名称不同
window = 20   # SPEC 里叫 lookback, 代码自造 window
```

---

## §4 施工执行

### §4.1 因子代码骨架

每个因子的 `exploration/factor.py` 含一个 BaseFactor 子类:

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
    factor_code = "{FACTOR_CODE}"          # UPPER_SNAKE, 与 SPEC §2.1 header 同
    factor_name = "{中文名}"
    author = "{user}"
    version = "0.1.0"
    category = "{value | profit | momentum | liquidity | growth | other}"
    market = "CN_STOCK"                     # / CN_FUT / CN_OPT / CN_BOND / CN_CB / CN_FUND / MULTI
    frequency = "D"                          # D / W / M / Q / Y — quant_core 据此过滤调仓日
    description = "{一句话经济逻辑, 与 SPEC §1 对齐}"

    # 依赖 matrix 字段 (经 MatrixAdapter 加载) + lookback window (max=>execute_factor 自动前推)
    dependencies = (
        Dependency("close", window=21),     # 21 日 lookback
        Dependency("bp_mrq", window=1),
        # ...
    )

    def calc(self, data: dict) -> pd.Series | pd.DataFrame:
        """单 bar 因子值计算 — execute_factor 逐 bar 调度本函数.

        Args:
            data: dict[field -> pd.DataFrame], 已切片到 [bar - window, bar] 历史窗口

        Returns:
            pd.Series (推荐, 跨股票截面) — execute_factor 自动拼成 (date × symbol) DataFrame
            或 pd.DataFrame — 用户自行实现 batch 一次性计算 (高级用法)
        """
        # P0 铁律: 走 ops 算子的公式描述 (P8 — agent 看 markdown 生成代码, 不调用 API)
        close = data["close"]                      # (window=21, N_symbols)
        momentum = close.iloc[-1] / close.iloc[0] - 1   # 当 bar 跨 21 日动量, 跨股票 Series
        return momentum.rank(pct=True)              # 当 bar 截面 rank pct
```

> **⚠️ factor.py 只定义 Factor 类, 严禁写 main() 自跑!**
>
> 跑因子值统一由 construct skill 走 `quant_core.factor.runner.FactorRunner` 调度 (通过 `run_checkpoints.py` 入口). agent 不直接 import execute_factor / 写 CacheWriter / 算 IC / 落 结果对象 — 这些**全部由 quant_core 接管** (P1 deterministic 计算落点).

#### ★ 多因子模式 (单 factor.py 多 Factor 类)

AQH 支持单文件多因子, 适合一篇研报含多个子因子 / 同 SPEC 内对照实验 / 参数化变体. 工作流:

1. **SPEC §2.5 声明多因子表** — 列每个 Factor 的 `类名 / factor_code / factor_name / category / frequency / description` (见 spec SKILL §2.5)
2. **scaffold 自动渲染** — `scaffold.py` 解析 §2.5, 调 `quant_core.factor.render_multi_factor_template` 生成多类 factor.py
3. **load_factor_classes 加载** — `run_checkpoints.py` 通过 `quant_core.factor.load_factor_classes(path)` 取所有 BaseFactor 子类 (主类 Factor 排首位 + factor_code 全局唯一检查)
4. **逐类跑 FactorRunner** — 每个 Factor 跑独立 CP0-4, 输出按 factor_code 分组的汇总表 (数值对账归 align)

**示例 factor.py (3 类对照实验)**:

```python
from quant_core.factor import BaseFactor, Dependency


class Factor(BaseFactor):                          # 主因子, header §2.1 8 字段对应
    factor_code = "MOMENTUM_1M"
    factor_name = "1月动量"
    author = "panyue"
    version = "0.1.0"
    category = "momentum"
    market = "CN_STOCK"
    frequency = "M"
    description = "月末 21 日 close 收益率"
    dependencies = (Dependency("close", window=21),)
    def calc(self, data):
        return data["close"].iloc[-1] / data["close"].iloc[0] - 1


class MomentumNeutralFactor(BaseFactor):           # 对照: 加行业中性
    factor_code = "MOMENTUM_1M_NEUTRAL"
    factor_name = "1月动量(行业中性)"
    author = "panyue"; version = "0.1.0"
    category = "momentum"; market = "CN_STOCK"; frequency = "M"
    description = "主因子 + 申万一级中性化"
    dependencies = (Dependency("close", window=21), Dependency("industry_sw1", window=1))
    def calc(self, data):
        raw = data["close"].iloc[-1] / data["close"].iloc[0] - 1
        # ... 行业中性化逻辑
        return raw_neutralized


class MomentumQnormFactor(BaseFactor):             # 对照: qnorm 标准化
    factor_code = "MOMENTUM_1M_QNORM"
    # ...
```

> **注意**: 因子 skill 不写策略代码 (`strategy.py`) 和回测代码 (`run_backtest.py`)。这些属于 strategy 模块职责。construct 阶段只验证 Factor.calc 正确 + IC/分组评估通过 (Checkpoint 1-4).

### §4.2 Checkpoint 协议 (1-4)

全自动运行，不暂停。失败时 AI 自行修复后重跑。结果写入日志文件。

#### Checkpoint 1: 数据加载 (matrix → DataFrame)

| 维度 | 说明 |
|------|------|
| **执行** | 通过 `MatrixAdapter.get_matrix()` 加载 SPEC §5 数据合约声明的全部 matrix |
| **记录** | shape、日期范围、列名、dtypes、universe 覆盖率 |
| **PASS** | shape 与 SPEC 预期偏差 <10%；日期覆盖 SPEC 回测区间；无全 NaN 列；universe 覆盖率 >95% |
| **常见失败** | matrix 名错误 → 主 agent 直接调 `MatrixCatalog.suggest()` / `get_by_field()`; 日期空白段 → 检查 `time_consistency.check`; 缺字段 → 主 agent 调 matrix-build skill (大批量盘点可委派 auto-data-ops) |

#### Checkpoint 2: 因子值结构

| 维度 | 说明 |
|------|------|
| **执行** | FactorRunner 跑出 `FactorResult.factor_values` (date × symbol) |
| **记录** | 横截面 std 均值 / null% / mean / std (全 cs flatten) |
| **PASS** | 横截面 std 非全零 (避免常数因子); null% 在合理范围 (warn 阈值, 不 stop) |
| **常见失败** | cs_std 全 0 → 因子退化为常数 (e.g. dependencies 错引用 / calc 返回常数) |
| **不验** | ★ 因子值"是否高 IC / 是否符合 SPEC §4.3 锚点" — 这些归 **align(full)** 阶段, construct 不验数值 |

#### Checkpoint 3: IC / IR 结构

| 维度 | 说明 |
|------|------|
| **执行** | `FactorResult.ic` / `FactorResult.ir` (各 horizon) |
| **记录** | IC mean / std / IR / n_periods |
| **PASS** | ic_series 非全 NaN; \|IR\| ≤ 5 (warn 异常大, 提示前视偏差) |
| **常见失败** | IC 全 NaN → factor_values 与 returns 索引/列不对齐; \|IR\| > 5 → 几乎确定前视偏差 |
| **不验** | ★ IC 方向是否对 / IC 量级是否达 SPEC §4 预期 — 归 **align(full)** |

#### Checkpoint 4: 分组结构

| 维度 | 说明 |
|------|------|
| **执行** | `FactorResult.groups` (各 horizon 分组净值) |
| **记录** | 各组终端净值 + spread (top - bottom) + monotonicity (Spearman 组别×净值) |
| **PASS** | spread ≠ 0 (避免 trivial 因子 group 间无差异); monotonicity 计算成功 (warn \|<0.3\|) |
| **常见失败** | spread = 0 → 因子 group 间完全相同, group_navs 退化 |
| **不验** | ★ 多空年化 / Sharpe / spread 方向 / 单调性是否达 SPEC §4 预期 — 归 **align(full)** |

> **★ construct 边界**: 4 个 CP 全部仅验**结构性 (能跑通 + FactorResult 字段非空) + 轻量合理性 (cs_std≠0 / IC 非全 NaN / spread≠0)**. 与 SPEC §4 预期区间 + §4.3 中间锚点的**数值对账**全部归 `/auto-factor:align --mode full` 阶段 (走 `agent/skills/factor/align/scripts/spec_diff.py`). 设计依据: construct 阶段不应因数值偏离 stop, 让 align 一次性做对账归因.

### §4.3 经验辅助 (第二次修复前触发)

当 Checkpoint 自动修复 1 次仍失败时，第二次修复前触发经验检索:

1. **触发条件**: 首次自动修复后 re-run 仍 FAIL
2. **执行检索**: 引用 `skills/factor/experience/references/retrieval_protocol.md` 的 Subagent 调用模板，`phase="construct"`，`concern` 描述失败模式（如 "Checkpoint 2 shape mismatch: expected (2500, 300) got (2500, 0)"）
3. **匹配到经验** → 应用建议修复
4. **修复成功** → 摘要标注: `PASS (经验辅助: [标签] → 修复动作)`
5. **仍失败** → AskUserQuestion，附带经验检索结果
6. **记录引用**: `cite_experience.py --phase construct`

> 仅在"自动修复 1 次失败后"才触发 subagent，避免无谓开销。
> **AQH 当前状态**: experience skill 待 M2+ 迁入。

### §4.4 构建摘要

```
【构建摘要】 {factor_name}

Checkpoint 1 (数据加载):  PASS — close (2500×300) bp_mrq (2500×300), 2014-01-02~2024-12-31
Checkpoint 2 (因子计算):  PASS — mean=0.02 std=1.1 null=3.2%
Checkpoint 3 (IC / IR):   PASS — IC_1d=0.05 IR_1d=0.42 t_stat=2.8
Checkpoint 4 (分组单调):  PASS — spread=0.18 monotonicity=0.87

生成文件:
  factor/research/{user}/{name}/exploration/factor.py
  .data/cache/{user}_factor_{name}/score.parquet
  .data/cache/{user}_factor_{name}/ic.parquet
  .data/cache/{user}_factor_{name}/groups.parquet
  .data/cache/{user}_factor_{name}/meta.md     ← lineage 自动 (结果对象 联动)
  .data/cache/<user>_<module>_<name>/
```

### §4.5 ASK 触发点

- SPEC 环节实现方式有多种且影响结果 → 说明差异对表现的影响
- 数据加载后 shape 与 SPEC 偏差 >10% → 实际 vs 预期，可能原因
- 引用 ops 算子接口不完全匹配 → 覆盖率，改算子 markdown vs 因子内适配
- SPEC 未定义的边界情况 → 场景和影响，可选方案
- 计算复杂度超本机能力 (预估 > 2 小时) → 云端选项 (详见 §2.3)

### §4.6 ★ 因子值缓存机制 (逐 bar 生产 + round 内暂存)

`FactorRunner.run()` 内部用 `ReplayCache` 自动做"按 hash key 命中跳过重算"优化. agent 不需要手动管, 只需在 backtest 阶段控制 cache **scope** (全局 vs round 内):

**全局缓存** (默认, FactorRunner 内部用):
```python
# .data/cache/_replay/{sha256}.parquet
# key = hash(factor_path + factor_source_sha256 + pool + start + end + horizon + data_source)
# 跨 round / 跨 session 命中
runner.run(factor=Factor, start=..., end=..., save_cache=True)
```

**Round 内暂存** (backtest 跨 round 隔离, ★ 用户问的"round 内暂存"):
```python
from quant_core.factor import ReplayCache
from pathlib import Path

ROUND_DIR = Path("factor/research/{user}/{name}/rounds/r{N}")
round_cache = ReplayCache(root=ROUND_DIR / "factor_cache")

runner.run(
    factor=Factor,
    start=..., end=...,
    replay_cache=round_cache,  # ★ 注入 round 级 cache, 不污染全局
    replay=True,
    save_cache=True,
)
```

**何时用**:
- ✅ Round 内反复调试 (改参数 / 改 winsorize 阈值 / 不改 factor.py) — round_cache 命中加速
- ✅ Round 间隔离 (r1 跑 rank pct, r2 跑 qnorm) — 各 round 独立 cache, 避免 r1 脏数据污染 r2
- ❌ 同一 factor.py source 在多 round 跑同一 (start, end, horizon) — 应走全局 cache, round 隔离反而浪费
- ❌ Factor 源码变了 (factor_source_sha256 变) — ReplayCache 自动失效重算, 无需手动清

**逐 bar 生产**: `BaseFactor.frequency` (D/W/M/Q/Y) 由 quant_core 自动控制调用频率, **逐 output_date** 切窗口调 `calc(data)`. agent 不在 calc 内部循环日期 (calc 示例见 §4.1).

---

## §6 下一步路由

construct 完成 (Checkpoint 1-4 全 PASS) 后, 自动进入下一阶段:

| 下一步 | 条件 | 说明 |
|--------|------|------|
| `/auto-factor:backtest` | 默认 | 回测执行 (Phase 3): 走 RQAlphaPlus + 输出 IC/IR/分组等核心指标 + 业务嗅探 (单调性 / 极端指标 SUSPECT) |

> **完整流程**: construct → backtest → align → standard. construct CP1-4 仅验代码可跑通 + FactorResult 结构合规, **不构成因子有效性判断**. 前视防御由 `quant_core.factor.execute._build_window_data` 物理切片 + `validators.validate_factor` AST (.shift 负数 / bfill / merge) 保证, 不再独立 debug phase. 数值对账归 align(full), 完整回测 + 业务嗅探归 backtest.