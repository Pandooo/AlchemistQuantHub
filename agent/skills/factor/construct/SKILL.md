---
name: construct
description: 因子构建工具。从 SPEC.md 全自动生成因子代码 (factor.py + quant_core.factor.legacy.BaseFactor)，逐步验证 checkpoint，输出构建摘要。触发词：/auto-factor:construct、构建因子、施工
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 2
depends-on: ["/auto-factor:spec → SPEC.md"]
produces: ["factor/research/{user}/{name}/exploration/factor.py"]
next: /auto-factor:debug
skip-allowed: true
---

# /auto-factor:construct — 因子构建 (Phase 2)

> **流程位置**: Phase 2/5 — 上一步: `/auto-factor:spec` | 下一步: `/auto-factor:debug`
> **交互模式**: 全自动施工，用户触发后等结果。仅多次自动修复仍失败时才请用户决策。

---

## §1 前置准备

### 1.1 前置条件

- `factor/research/{user}/{factor_name}/SPEC.md` 存在且有确认时间戳（通过 `factor/research/_path_index.yaml` 定位）
- SPEC 已通过 `skills/factor/spec/scripts/validate_spec.py` 校验 (M2+ 待补脚本)

### 1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/scaffold.py` | 从 SPEC 生成 factor.py 骨架 | `.venv/bin/python3 agent/skills/factor/construct/scripts/scaffold.py factor/research/{path}/SPEC.md` |
| `scripts/run_checkpoints.py` | 批量运行 checkpoint | `.venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py factor/research/{path}/` |
| `scripts/spec_diff.py` | 对比因子输出与 SPEC §4.3 中间锚点 | `.venv/bin/python3 agent/skills/factor/construct/scripts/spec_diff.py --spec SPEC.md --actual <indicator>.parquet` |

---

## §2 前置检查 (施工前逐项通过)

施工前三项检查按序执行，全部 PASS 后进入 §4 施工执行。

### 2.1 数据可用性盘点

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

### 2.2 ops 算子检查

当 SPEC 引用了 `quant_core.factor.ops` 共享算子时（P8: 算子是公式文档, 不是 API）:

1. **Read `quant_core/factor/ops/catalog.yaml`** — 确认引用的算子全部存在
2. 验证算子语义与 SPEC 公式定义一致 (查 `operators/<NAME>.md` 公式描述 + 等价 pandas)
3. 缺失 → 触发 `/auto-factor:ops --action build` 创建新算子 markdown
4. 接口不匹配 → AskUserQuestion: 扩展算子还是因子内适配?
5. 输出: `[x]` 存在且匹配 / `[ ]` 缺失需创建

> **算子使用方式** (P8): agent 看 `<NAME>.md` 的公式 + 等价 pandas, **自己生成代码**, 不调用算子函数 (因为没有). 数据飞轮 = 增量更新 markdown.

### 2.3 计算策略评估

数据就绪后评估计算复杂度，选择性能策略。三级优化按序评估，能在前级解决的不升级:

```
Level 1: 向量化 (自行判断) → Level 2: 并行化 (自行判断) → Level 3: 云 GPU (AskUser)
```

#### Level 1: 向量化 (默认启用)

施工前扫描 SPEC 计算模式，规划向量化方案:

| SPEC 计算模式 | 向量化方案 | 反模式 (禁止) |
|--------------|-----------|--------------|
| 滚动窗口统计 | `rolling(N).mean/std/apply` | `for i in range(len(df))` |
| 截面排序/分组 | `groupby().rank()` / `transform()` | 嵌套 for 逐品种循环 |
| 条件赋值 | `np.where()` / `np.select()` | `iterrows()` 逐行判断 |
| 累积运算 | `cumsum()` / `cumprod()` / `expanding()` | 逐行 append 累加 |
| 多列组合 | `df.eval()` / 向量布尔索引 | `for idx, row in df.iterrows()` |
| 时序算子 | 走 `quant_core.factor.ops/operators/*.md` 等价 pandas (REF/MA/STD_TS/...) | 自实现重复 |

```python
# ✅ 向量化 — 截面因子计算 (3000 股 × 10 年, <1s)
factor = df.groupby('date')['pe'].rank(pct=True)
signal = np.where(factor < 0.2, 1, np.where(factor > 0.8, -1, 0))

# ❌ 反模式 — 同样逻辑 (3000 股 × 10 年, >30min)
for date in df['date'].unique():
    subset = df[df['date'] == date]
    for idx, row in subset.iterrows():
        df.loc[idx, 'rank'] = (subset['pe'] < row['pe']).mean()
```

#### Level 2: 并行化 (无依赖循环必须启用)

当循环各迭代互相独立（无共享可变状态）时，**必须**使用 `common.parallel`:

```python
from common.parallel import pmap, pstarmap, papply

# 多因子独立测试
results = pmap(test_single_factor, factor_names)
# 多品种因子计算
results = pstarmap(compute_factor_value, [(sym, cfg) for sym, cfg in pairs])
# 按日期截面计算
result = papply(df, "date", compute_cross_section)
```

- 自动检测 CPU 核心数分配 worker，单任务零开销
- 目标函数必须是模块级 top-level 函数（非 lambda/闭包），因为进程池需 pickle 序列化
- **不适用**: 迭代间有状态传递（滚动累积、前一步→后一步）

#### Level 3: 云 GPU (AskUser → 路由到 `/auto-compute:featurize`)

从 SPEC 提取复杂度信号后对照判定矩阵:

| 复杂度信号 | 低 | 高 |
|-----------|---|---|
| 数据频率 | 日线 | 分钟线 |
| 品种规模 | <500 | >3000 (全市场) |
| 模型类型 | 纯因子/规则 | ML/DL |
| 回测时长 | <3年 | >5年 |

| 条件组合 | 预估本地耗时 | 行动 |
|---------|------------|------|
| 日线 + <500品种 + 纯因子 | <5 min | 本地 |
| 日线 + 全市场 + 纯因子/ML | 5-120 min | 本地 (提示较慢) |
| **分钟线 + 任意规模** | **1-8 小时** | **→ AskUser → `/auto-compute:featurize`** |
| **ML/DL + 无本地 GPU** | **数小时-天** | **→ AskUser → `/auto-compute:featurize`** |
| **分钟线 + 全市场 + ML/DL** | **>1 天** | **→ AskUser → `/auto-compute:featurize`** |

**路由前提 (Phase 0 GPU 必要性硬门槛, 详见 `/auto-compute:featurize` SKILL §Phase 0)**:

1. 因子代码必须含 `import torch / cupy / tensorflow / jax / mlx` (grep 自检)
2. 真正瓶颈必须是 GPU 可加速 (排除纯 numpy/pandas Python 循环 — 这种用 Level 2 `common.parallel` 而不是上 GPU)

任一不满足 → **不要路由 auto-compute, 改回 Level 2 多进程并行**.

AskUser 告知: 预估耗时 + 路由 `/auto-compute:featurize` + 用户需自行 Featurize 平台开机提供 SSH 信息.

```
{因子名} 预估本地 {N} 小时 (复杂度: {分钟线/全市场/ML}).
[1] 路由到 /auto-compute:featurize 云 GPU (推荐) — 用户在 Featurize 平台开机后提供 SSH
[2] 本地继续 — 预计 {N} 小时
[3] 退化到 Level 2 多进程 — 仅 CPU 瓶颈适用
```

本机能力速查:
```bash
sysctl -n hw.ncpu && sysctl -n hw.memsize | awk '{printf "%.0f GB\n", $0/1024/1024/1024}'
python3 -c "import torch; print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO GPU')" 2>/dev/null
```

---

## §3 施工规则 (P0/P1 两级)

### 3.1 P0 铁律 — 违反即停工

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

财报 `report_date` 是会计期间 (会早于真正可获取的 `announce_date`), 此场景**调用方负责** PIT 切片 (传 `data["fundamentals"]` 时已用 `PointInTimeView.panel()` 按 announce 切到 bar 之前可见数据)。Factor.calc 仍只读 data 即可。

如果因子作者**自行从外部读财报 long-form** (绕开 data 字典), 必须显式走 PIT:

```python
# ✅ 极端场景 — Factor.calc 内部从 raw 直接读财报 (不推荐, 但需要时这么做)
from quant_core.data.views import PointInTimeView
pit = PointInTimeView(raw_financials, ...)
visible = pit.latest_visible(bar_date, "net_profit")

# ❌ 反模式 — 因子内直接读全局 frame
factor = global_close.iloc[-1]   # global_close 是模块级变量, 可能含未来日
```

#### 其他 (可不做, 但建议)

- `rolling/expanding` 指定 `min_periods=window` 避免首期虚高 (window 内不足数据时返 NaN)
- 横截面计算用 `axis=1` (同 bar 内 cross-section)

> **总结**: AQH 因子层 P0 不再过度防前视 — 调用方 (`execute_factor`) 已保证 data 字典是 bar 之前的切片. 因子作者只需"老实地基于 data 算", 不引外部 frame, 不切到未来, 即合规.

### 3.2 P1 工程规范 — 必须遵守

#### quant_core 接口复用 (先扫描后写)

1. Read `quant_core/README.md` 顶部 Public Interfaces 章节, 了解所有可用模块
2. 按需 Read 子模块 `__init__.py` 获取接口详情
3. 找到可用 → 直接 import，**禁止拷贝到因子目录**
4. 算子缺失但可复用 → `/auto-factor:ops --action build` 创建公式 markdown 后让 agent 看公式生成代码

```python
# ✅ Good — quant_core 导入
from quant_core.factor.legacy import BaseFactor, Dependency
from quant_core.factor.execute import execute_factor
from quant_core.data.adapter import MatrixAdapter, CacheWriter
from quant_core.data.field_registry import get_data_field_spec
from quant_core.data.universe import Universe
from quant_core.data.views import PointInTimeView
from quant_core.scorer import ic_score, ir_score, grouping_test
from quant_core.runtime import RunRecord, TaskState

# ❌ Bad — factor/research/ 下重复实现
class MyAdapter: ...           # 禁止 (走 MatrixAdapter)
def my_pit_panel(...): ...      # 禁止 (走 PointInTimeView)
```

#### 其他 P1 规范

| 规范 | 说明 |
|------|------|
| factor.py 输出 | `Factor.calc(data)` 返回 pd.DataFrame (date×symbol) 或 pd.Series (单期 cross-section); 列与 universe 对齐 |
| SPEC 同步更新 | 代码改动涉及公式/参数时立即更新 SPEC（参数表、公式、数值示例三处对齐） |
| 参数命名一致性 | SPEC 词汇表标注"统一名称"的参数，代码必须用该名称 |
| 跨因子共享逻辑 | TTM / QFA / IndustryNeutralize / WINSORIZE 等必须走 `quant_core.factor.ops/operators/*.md` 公式 (agent 看公式生成代码), 禁止 factor/research/ 下重复实现 |
| RunRecord lineage | 因子计算需 emit RunRecord, lineage 含 data_sources (matrix 名) + parent_factors (上游因子 cache) |

#### factor.py 时间参数化 (增量扩展支持)

**强制**: `factor.py` 的日期范围常量必须支持环境变量覆盖，使 data_pipeline 管线能在归档后扩展因子值到任意时间范围。

```python
import os

# SPEC §4 默认值, 环境变量可覆盖 (data_pipeline 增量扩展时使用)
START_YEAR = int(os.environ.get("AQH_FACTOR_START_YEAR", "2014"))
END_YEAR = int(os.environ.get("AQH_FACTOR_END_YEAR", "2024"))
EVAL_START = os.environ.get("AQH_FACTOR_EVAL_START", "2014-01-01")
EVAL_END = os.environ.get("AQH_FACTOR_EVAL_END", "2024-12-31")
```

**规则**:
- 所有加载数据的年份范围必须使用 `START_YEAR` / `END_YEAR`
- 所有输出截断的日期范围必须使用 `EVAL_START` / `EVAL_END`
- 默认值从 SPEC §4 回测区间取
- `main()` 输出走 `CacheWriter`, 不直接 to_parquet:
  ```python
  from quant_core.data.adapter import CacheWriter
  cw = CacheWriter(user="{user}", module="factor", name="{factor_name}", run_record=record)
  cw.write_indicator("score", factor_values)
  cw.finalize()  # 自动从 RunRecord 提取 lineage 落 meta.md
  ```
- 此规范是因子被标记为 `incremental_ready: true` 的前提条件 (详见 standard SKILL.md)

```python
# ✅ 参数命名 — 与 SPEC 词汇表统一
lookback = config['lookback']  # SPEC 统一名称
ma = close.rolling(lookback, min_periods=lookback).mean()  # 走 quant_core.factor.ops/operators/MA.md 公式

# ❌ 命名冲突 — 语义相同但名称不同
window = 20   # SPEC 里叫 lookback
ma = close.rolling(window).mean()  # 自造参数名
```

---

## §4 施工执行

### 4.1 因子代码骨架

每个因子的 `exploration/factor.py` 含一个 BaseFactor 子类:

```python
# factor/research/{user}/{name}/exploration/factor.py
"""
Factor: {factor_code}
SPEC: factor/research/{user}/{name}/SPEC.md (v{N})
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pandas as pd

from quant_core.factor.legacy import BaseFactor, Dependency
from quant_core.data.adapter import MatrixAdapter, CacheWriter
from quant_core.data.field_registry import get_data_field_spec
from quant_core.data.universe import Universe
from quant_core.runtime import RunRecord, TaskState

# ── SPEC §4 默认 + 环境变量覆盖 ──
START_YEAR = int(os.environ.get("AQH_FACTOR_START_YEAR", "2014"))
END_YEAR = int(os.environ.get("AQH_FACTOR_END_YEAR", "2024"))
EVAL_START = os.environ.get("AQH_FACTOR_EVAL_START", "2014-01-01")
EVAL_END = os.environ.get("AQH_FACTOR_EVAL_END", "2024-12-31")


class Factor(BaseFactor):
    factor_code = "{FACTOR_CODE}"
    factor_name = "{中文名}"
    author = "{user}"
    version = "0.1.0"
    category = "{value | profit | momentum | liquidity | growth | other}"
    market = "CN_STOCK"
    frequency = "D"
    description = "{一句话描述, 与 SPEC §1 经济逻辑对齐}"

    # 直接 matrix 字段依赖 (P3 三层: 经 MatrixAdapter)
    dependencies = (
        Dependency("close", window=21),       # field_code → matrix 名走 field_registry
        Dependency("bp_mrq", window=1),
        # ...
    )

    def calc(self, data: dict) -> pd.DataFrame:
        """计算因子值。

        Args:
            data: dict[field_code -> pd.DataFrame], 每个 DataFrame 是 date × symbol matrix
                  由 execute_factor 自动从 MatrixAdapter 加载并切片到 SPEC 期间 + universe

        Returns:
            pd.DataFrame: date × symbol 因子值矩阵 (或 Series 单期截面)
        """
        # P0 铁律: 走 ops 算子的公式描述 (P8 — agent 看 markdown 生成代码, 不调用)
        # 例: 20 日动量 (公式见 quant_core/factor/ops/operators/PCT_CHANGE.md)
        close = data["close"]
        momentum = close / close.shift(20) - 1

        # 例: 截面排名 (公式见 quant_core/factor/ops/operators/CSRANK.md)
        return momentum.rank(axis=1, pct=True)


def main():
    """端到端跑一遍: 加载 → 计算 → 落 cache + RunRecord."""
    record = RunRecord(
        runner="factor_construct",
        version="2.0",
        core_version="1.0.0a6",
        inputs_hash="...",   # SPEC 内容 hash
        outputs_path=str(Path(__file__).parent),
        status=TaskState.RUNNING,
    )
    record.lineage["data_sources"] = [
        get_data_field_spec(d.field).matrix_name
        for d in Factor.dependencies if get_data_field_spec(d.field)
    ]

    universe = Universe.hs300()  # 或 SPEC §5 指定的池
    from quant_core.factor.execute import execute_factor

    factor_values = execute_factor(
        Factor,
        ids=universe.members_for_date(EVAL_END),
        start=EVAL_START,
        end=EVAL_END,
        emit_record=False,  # 由本函数 emit
    )

    # 落 cache (CacheWriter ↔ RunRecord 联动)
    cw = CacheWriter(
        user=Factor.author,
        module="factor",
        name=Path(__file__).parent.parent.name,
        run_record=record,
    )
    cw.write_indicator("score", factor_values)

    # IC / 分组 (走 scorer)
    from quant_core.scorer import ic_score, grouping_test

    adapter = MatrixAdapter()
    close_df = adapter.get_matrix("gild_cn_eq_index_quote_1d_close",
                                    start=EVAL_START, end=EVAL_END,
                                    universe=universe.members_for_date(EVAL_END))
    returns = close_df.pct_change()
    ic_result = ic_score(factor_values, returns, periods=(1, 5, 20))
    cw.write_indicator("ic", ic_result[1]["ic_series"])

    grouping = grouping_test(factor_values, returns, n_groups=5)
    cw.write_indicator("groups", grouping["group_navs"])

    record.status = TaskState.SUCCEEDED
    cw.finalize()
    record.write(".platform")


if __name__ == "__main__":
    main()
```

> **注意**: 因子 skill 不写策略代码 (`strategy.py`) 和回测代码 (`run_backtest.py`)。这些属于 strategy 模块职责。construct 阶段只验证因子值计算 + IC/分组评估。

### 4.2 Checkpoint 协议 (1-4)

全自动运行，不暂停。失败时 AI 自行修复后重跑。结果写入日志文件。

#### Checkpoint 1: 数据加载 (matrix → DataFrame)

| 维度 | 说明 |
|------|------|
| **执行** | 通过 `MatrixAdapter.get_matrix()` 加载 SPEC §5 数据合约声明的全部 matrix |
| **记录** | shape、日期范围、列名、dtypes、universe 覆盖率 |
| **PASS** | shape 与 SPEC 预期偏差 <10%；日期覆盖 SPEC 回测区间；无全 NaN 列；universe 覆盖率 >95% |
| **常见失败** | matrix 名错误 → 主 agent 直接调 `MatrixCatalog.suggest()` / `get_by_field()`; 日期空白段 → 检查 `time_consistency.check`; 缺字段 → 主 agent 调 matrix-build skill (大批量盘点可委派 auto-data-ops) |

#### Checkpoint 2: 因子值计算

| 维度 | 说明 |
|------|------|
| **执行** | `execute_factor(Factor, ...)` 跑出 date × symbol 因子值 |
| **记录** | 每日横截面分布统计 (mean / std / null% / min / max) |
| **PASS** | 无全 NaN 日期；null% 在合理范围；横截面 std 非零 (避免常数因子) |
| **常见失败** | 全 NaN → 公式引用了不存在的字段 (`get_data_field_spec(code)` 返 None); 极端值 → 单位/量纲错误; shape 不匹配 → groupby 键或 axis 错误 |
| **锚点验证** | 若 SPEC §4.3 有此阶段锚点 (如 IC 统计表)，与锚点数值比对，超出容忍范围 → **立即停止** (详见 `skills/factor/spec/references/intermediate_anchors.md`, M2+ 待补) |

#### Checkpoint 3: IC / IR 评估

| 维度 | 说明 |
|------|------|
| **执行** | `ic_score(factor_values, returns, periods=(1, 5, 20))` + `ir_score()` |
| **记录** | 各 horizon 的 IC mean / std / IR / t_stat / n_valid |
| **PASS** | IC 序列非全 NaN; \|IR\| 与 SPEC §4 预期方向一致; t_stat 统计显著 |
| **常见失败** | IC 全 NaN → factor_values 与 returns 索引/列不对齐; IR 反向 → 因子方向写反 (检查正负号); 量级远超合理 → 前视偏差 (回查 §3.1 P0 铁律) |
| **锚点验证** | 若 SPEC §4.3 有 IC 锚点表，与锚点比对 |

#### Checkpoint 4: 分组净值 + 单调性

| 维度 | 说明 |
|------|------|
| **执行** | `grouping_test(factor_values, returns, n_groups=5)` 做分位分组 |
| **记录** | 各组累计净值 + spread (top - bottom) + monotonicity (Spearman 组别×净值) |
| **PASS** | spread 方向与 IC 一致; monotonicity \|>0.6\| (单调因子); 各组净值非平坦 |
| **常见失败** | spread 反向 → 因子方向错; monotonicity 弱 → 因子非线性, 考虑 quantile_cut; 平坦 → returns 加载错误 |
| **边界** | 此处**仅评估因子单调性**, 完整策略回测 (含组合优化 / 交易成本 / 换手率) 属于 strategy 模块职责, 不在 construct 范围内 |

### 4.3 经验辅助 (第二次修复前触发)

当 Checkpoint 自动修复 1 次仍失败时，第二次修复前触发经验检索:

1. **触发条件**: 首次自动修复后 re-run 仍 FAIL
2. **执行检索**: 引用 `skills/factor/experience/references/retrieval_protocol.md` 的 Subagent 调用模板，`phase="construct"`，`concern` 描述失败模式（如 "Checkpoint 2 shape mismatch: expected (2500, 300) got (2500, 0)"）
3. **匹配到经验** → 应用建议修复
4. **修复成功** → 摘要标注: `PASS (经验辅助: [标签] → 修复动作)`
5. **仍失败** → AskUserQuestion，附带经验检索结果
6. **记录引用**: `cite_experience.py --phase construct`

> 仅在"自动修复 1 次失败后"才触发 subagent，避免无谓开销。
> **AQH 当前状态**: experience skill 待 M2+ 迁入。

### 4.4 构建摘要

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
  .data/cache/{user}_factor_{name}/meta.md     ← lineage 自动 (RunRecord 联动)
  .platform/run_records/<yyyy-mm>/<run_id>.json
```

### 4.5 冒烟测试 (Smoke Test)

> **定位**: 施工阶段的代码可运行性验证，**不替代** Phase 3 (debug) 阶段。

Checkpoint 1-4 逐步验证各环节输出，冒烟测试在全部 Checkpoint PASS 后执行一次**端到端全流程运行**:

1. **执行**: `python factor/research/{path}/exploration/factor.py` (跑 `main()` 一遍)
2. **验证项** (仅检查代码健康度，不做因子有效性评估):

| 检查项 | PASS 标准 | FAIL 行动 |
|--------|----------|----------|
| 无运行时异常 | 全流程零 Exception | 定位报错行修复 |
| 输出完整性 | factor/score/ic/groups/meta.md 五件齐 | 检查缺失环节 |
| 数值合理性 | 无 NaN/Inf 传播、IC 在 ±0.5 内 | 追踪异常值来源 |
| 日期连续性 | 输出日期范围覆盖 SPEC 回测区间 | 检查数据加载 / 因子截断 |
| RunRecord 落地 | `.platform/run_records/` 含本次 run | 检查 emit_record 调用 |

3. **产物**: 冒烟测试不生成独立报告，结果记录在构建摘要的末行:
   ```
   冒烟测试: PASS — 端到端 {T}s, score 形状 ({D} 行 × {N} 列), IC 期数 {K}, 日期 {start}~{end}
   ```

4. **边界**:
   - 冒烟测试**不评估**因子稳健性 (跨期/跨市场/参数敏感等仅在 debug 阶段验证)
   - 冒烟测试**不做**前视偏差深度检验 (属于 debug 阶段)
   - 冒烟测试**不做**多因子组合归因 (属于 strategy 模块)

### 4.6 ASK 触发点

- SPEC 环节实现方式有多种且影响结果 → 说明差异对表现的影响
- 数据加载后 shape 与 SPEC 偏差 >10% → 实际 vs 预期，可能原因
- 引用 ops 算子接口不完全匹配 → 覆盖率，改算子 markdown vs 因子内适配
- SPEC 未定义的边界情况 → 场景和影响，可选方案
- 计算复杂度超出本机能力 → 预估耗时、云端选项（详见 §2.3 Level 3）

---

## §5 matrix 衍生子因子管理

> **何时使用**: 主因子的某一中间量本身具备**通用性**或**计算成本高**, 拆为独立 sub-factor 持久化, 主因子通过 `cache_inputs` 引用. 否则保持单文件 calc 即可, 不拆.

### 5.1 适用判定 (满足任一)

| 触发条件 | 例子 |
|---------|------|
| 中间量计算成本高 (滚动 60d 协方差等) | `cov_ts_60d` (主因子用作 risk decomposition 的输入) |
| 中间量被多个父因子复用 | 行业中性化后的 `momentum_neutralized` 被多个 alpha 复用 |
| 中间量本身是合法因子 (有独立 IC/IR 意义) | `quality_composite` = ROE × GrossMargin × NetMargin |
| 中间量来自 matrix 之外的衍生计算 (非直接字段) | TTM 化净利润 (raw 是季度, matrix 没有 TTM 视图) |

**反例 — 不要拆**:
- 单步 pandas 运算 (`close.pct_change(20)`) — 直接写在主 factor.calc 内
- 仅本因子使用且计算<1s 的中间量 — 不必拆

### 5.2 研究阶段目录结构

```
factor/research/{user}/{main_name}/
├── SPEC.md                                # 主因子 SPEC, 必含 §3 子因子清单
├── exploration/
│   ├── factor.py                          # 主因子 (calc 内通过 cache_inputs 读子因子)
│   └── sub_factors/                       # ★ 子因子独立脚本目录
│       ├── {sub_name_1}/
│       │   ├── SPEC.md                    # 子因子轻量 SPEC (公式 + 依赖)
│       │   └── factor.py                  # BaseFactor 子类 + main() 落 cache
│       └── {sub_name_2}/
│           └── ...
└── rounds/                                # backtest/debug 共享
```

**铁律**:
- 每个子因子目录是**完整自包含**的迷你研究单元 (SPEC + factor.py + 单独 main()), 可独立跑
- 子因子产物落 `.data/cache/<user>_factor_<main_name>__<sub_name>/score.parquet` (双下划线分隔, 表示从属)
- 子因子的 `factor_code` 命名 `{MAIN_CODE}__{SUB_NAME}` (如 `MOMENTUM_1M__cov_60d`)
- 子因子也走 `BaseFactor` + `Dependency` + `main()` + `CacheWriter` (与主因子完全同构)

### 5.3 主因子引用子因子 (FactorDependencyGraph)

主因子在 `Factor` 类中通过 `cache_inputs` 显式声明对子因子缓存的依赖:

```python
# factor/research/{user}/{main_name}/exploration/factor.py
from quant_core.factor.legacy import BaseFactor, Dependency
from quant_core.factor.dependency_graph import CacheRef


class Factor(BaseFactor):
    factor_code = "MOMENTUM_RISK_ADJ"
    factor_name = "风险调整动量"
    # ...

    # 直接 matrix 字段 (走 MatrixAdapter)
    dependencies = (
        Dependency("close", window=21),
    )

    # ★ 子因子缓存依赖 (走 CacheReader, 由 execute_factor 自动加载)
    cache_inputs = (
        CacheRef(user="{user}", factor_name="MOMENTUM_RISK_ADJ__cov_60d", indicator="score"),
        CacheRef(user="{user}", factor_name="MOMENTUM_RISK_ADJ__industry_neutral", indicator="score"),
    )

    def calc(self, data):
        # data 字典自动注入: data["close"] (matrix) + data["MOMENTUM_RISK_ADJ__cov_60d"] (sub cache)
        close = data["close"]
        cov_60d = data["MOMENTUM_RISK_ADJ__cov_60d"]
        # ...
```

**FactorDependencyGraph 校验** (`quant_core.factor.dependency_graph`):
- ✅ 自环检测: 主因子 cache_inputs 不能引用自己 (防 `MOMENTUM__sub` 引用 `MOMENTUM__sub`)
- ✅ 循环检测: A → B → A 链路 raise CycleError
- ✅ 输出冲突: 两个不同因子声明 `outputs = (CacheRef(..., indicator="score"),)` 写入同一 cache_path → raise ConflictError
- ✅ 拓扑序: `graph.topo_order()` 返回构建顺序 (sub_factors 先于 main)

### 5.4 主因子 main() 调度子因子 (research 阶段)

主因子的 `main()` 需先跑子因子 (生成 cache), 再跑主因子. 推荐两种模式:

**模式 A — 显式按拓扑序跑 (推荐)**:

```python
# factor/research/{user}/{main_name}/exploration/factor.py main()
def main():
    from quant_core.factor.dependency_graph import FactorDependencyGraph
    from importlib.util import spec_from_file_location, module_from_spec
    from pathlib import Path

    here = Path(__file__).parent
    sub_dir = here / "sub_factors"

    # 1) 收集所有子因子 Factor 类
    sub_factors = []
    for sub_path in sub_dir.iterdir():
        if not (sub_path / "factor.py").exists():
            continue
        spec = spec_from_file_location(f"sub_{sub_path.name}", sub_path / "factor.py")
        mod = module_from_spec(spec); spec.loader.exec_module(mod)
        sub_factors.append(mod.Factor)

    # 2) 主因子 + 子因子建图, 拓扑排序
    graph = FactorDependencyGraph()
    graph.add_factors([Factor, *sub_factors])
    order = graph.topo_order()

    # 3) 按拓扑序逐个跑 main() (子因子先, 主因子最后)
    for cls in order:
        cls.run_pipeline()  # 等价于该 Factor 自己 main() 的核心
```

**模式 B — 子因子手动单跑** (适合开发调试期):

```bash
# 子因子先单跑 (落 cache)
.venv/bin/python3 factor/research/{user}/{main}/exploration/sub_factors/cov_60d/factor.py
.venv/bin/python3 factor/research/{user}/{main}/exploration/sub_factors/industry_neutral/factor.py

# 主因子后跑 (从 cache 读子因子)
.venv/bin/python3 factor/research/{user}/{main}/exploration/factor.py
```

### 5.5 standard 阶段处理 (子因子随主因子打包)

子因子是主因子的**计算资产**, 标准化时**不独立成因子**, 而是随主因子一起标准化:

```
factor/standard/{category}/{main_name}/v{N}/
├── factor.py                          # 主因子 (P11 改造后)
├── SPEC.md                            # 主因子 SPEC
├── tags.yaml                          # 含 sub_factors: [sub_1, sub_2] 字段
├── sub_factors/                       # ★ 子因子整体复制
│   ├── {sub_name_1}/
│   │   ├── factor.py
│   │   └── SPEC.md
│   └── {sub_name_2}/
│       └── ...
├── MANIFEST.json                      # 含 sub_factors 章节 + 各自 sha256
└── tests/                             # 主 + 子的契约测试
```

**standard SKILL 的处理规则** (M2+ standard skill 落地时遵循):
- `tags.yaml` 加 `sub_factors: [name_1, name_2]` 字段 (无则不加)
- `MANIFEST.json` 在 `files` 段对每个 `sub_factors/<name>/factor.py` 单独算 sha256
- 子因子**不**在 `factor/standard/{category}/` 下独立目录, 不发布独立版本
- 子因子升级 → 主因子版本号 +1 (整体打包升级)

### 5.6 backtest 阶段处理 (子因子结果作为 round 中间产物)

回测时, 子因子结果**不**走 `.data/cache/` 全局缓存 (避免污染), 而是作为本轮 round 的中间产物:

```
factor/research/{user}/{main_name}/rounds/r{N}/
├── strategy_for_factor.py
├── pre_backtest.py
├── post_backtest.py
├── sub_factors/                       # ★ 本轮子因子计算结果
│   ├── {sub_name_1}/
│   │   ├── score.parquet
│   │   └── _meta.json                 # 含本轮 SPEC hash + 引用 main 因子
│   └── {sub_name_2}/
│       └── ...
└── ...
```

**为什么不走全局 cache**:
- 回测窗口可能与 research 阶段不同 (回测可能跑特定子区间)
- 多 round 并行调参时, 全局 cache 会被互相覆盖
- round 级目录天然带"本轮一致性"语义, 与 RQAlphaPlus NAV/IC 同位

**调用方式** (`pre_backtest.py` 调度子因子):

```python
# rounds/r{N}/pre_backtest.py [CUSTOMIZE 段]
from pathlib import Path
import pandas as pd

ROUND_DIR = Path(__file__).parent
SUB_DIR = ROUND_DIR / "sub_factors"

def compute_sub_factors():
    """本轮子因子计算 → 落 round 中间产物."""
    SUB_DIR.mkdir(exist_ok=True)
    # 调用各子因子的 calc, 输出落 SUB_DIR/{sub_name}/score.parquet
    # ... 引用 sub_factors/<name>/factor.py 的 Factor 类 + execute_factor
    pass

def load_factor_score():
    """主因子 score 计算时, data 字典自动注入子因子 score (从 SUB_DIR 读)."""
    # ... 读 SUB_DIR/{sub_name}/score.parquet 注入 data 字典
    # ... 再调主因子 Factor.calc(data)
    pass
```

### 5.7 子因子 SPEC 轻量化

子因子 SPEC 是**简化版**, 不必含完整 §1-§7 章节 (那些在主因子 SPEC 已声明). 子因子 SPEC 只需:

| 必需章节 | 内容 |
|---------|------|
| §1 用途 | 一句话: 在哪个主因子里、扮演什么中间量 |
| §2 公式 | 完整公式 + 引用的 ops 算子 |
| §3 数据合约 | matrix 字段清单 + 是否依赖其他 sub-factor |
| §4 输出 | indicator 名 + 形态 (date×symbol DataFrame 默认) |

**禁止**: 子因子 SPEC 内不写回测区间、不写 IC 锚点、不写归因 — 这些归主因子.

---

## §6 下一步路由

construct 完成（构建摘要 + 冒烟测试 PASS）后，自动进入下一阶段:

| 下一步 | 条件 | 说明 |
|--------|------|------|
| `/auto-factor:debug` | 默认 | 因子验证: 前视偏差深度检验、参数敏感性、跨期稳健性、边界条件 |
| `/auto-factor:backtest` | 用户跳过 debug | 回测执行: 走 RQAlphaPlus + 输出 IC/IR/分组等因子核心指标 (构建摘要标注"未经 debug 验证") |

> **完整流程**: construct → debug → backtest → standard. construct 的 Checkpoint 4 和冒烟测试仅验证代码可运行且因子单调，**不构成因子有效性的判断依据**。因子稳健性必须经过 debug 验证 + backtest 完整回测 + (可选) align 对齐研报。
