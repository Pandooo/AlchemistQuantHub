---
name: construct
description: 策略构建工具。从 SPEC.md 全自动生成策略代码，逐步验证 checkpoint，输出构建摘要。触发词：/auto-strategy:construct、构建策略、施工
argument-hint: [strategy_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: 2
depends-on: ["/auto-strategy:spec → SPEC.md"]
produces: ["strategy/research/{user}/{name}/exploration/*.py"]
next: /auto-strategy:debug
skip-allowed: true
---

# /auto-strategy:construct — 策略构建 (Phase 2)

> **流程位置**: Phase 2/6 — 上一步: `/auto-strategy:spec` | 下一步: `/auto-strategy:debug`
> **交互模式**: 全自动施工，用户触发后等结果。仅多次自动修复仍失败时才请用户决策。

---

## §1 前置准备

### 1.1 前置条件

- `strategy/research/{user}/{name}/SPEC.md` 存在且有确认时间戳（通过 `strategy/research/_path_index.yaml` 定位）
- SPEC 已通过 `agent/skills/strategy/spec/scripts/validate_spec.py` 校验

### 1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| `scripts/scaffold.py` | 从 SPEC 生成代码骨架 | `.venv/bin/python3 agent/skills/strategy/construct/scripts/scaffold.py strategy/research/{user}/{name}/SPEC.md` |
| `scripts/run_checkpoints.py` | 批量运行 checkpoint | `.venv/bin/python3 agent/skills/strategy/construct/scripts/run_checkpoints.py strategy/research/{user}/{name}/` |
| `scripts/spec_diff.py` | 对比实际输出与 SPEC 预期 | `.venv/bin/python3 agent/skills/strategy/construct/scripts/spec_diff.py --spec SPEC.md --actual output.csv` |

---

## §2 前置检查 (施工前逐项通过)

施工前三项检查按序执行，全部 PASS 后进入 §4 施工执行。

### 2.1 数据可用性盘点

检查策略所需数据是否已在本地缓存中可用。

**数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单、缓存路径结构、字段分区方式、源间分工规则。

**默认路径 — 主 agent 直接调 matrix-build skill 盘点** (适合 ≤ 5 项数据需求):

读 `agent/skills/data/matrix-build/SKILL.md` §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点.

**可选: 委派 auto-data-ops subagent** (仅 SPEC §5 数据需求 ≥ 6 项 / 上下文压力大):

**步骤**:

1. 从 SPEC §5 数据合约逐项提取需求（资产范围 / 字段 / 频率 / 年份 / 特殊口径）
2. 用 **Agent 工具** + `subagent_type="auto-data-ops"` 发起 **read-only 盘点** (模板见下) — subagent 只返结构化 HIT/MISS 列表, 不执行 fetch/build
3. 消化 subagent 返回:
   - **HIT** → 记录路径 / 主键 / 覆盖年份 / 字段要点，原样带入施工代码
   - **PARTIAL** → AskUserQuestion: 接受现状 / 补齐 / 替代口径
   - **MISS** → AskUserQuestion: 请用户决定补数据及源（**不预列固定源选项**，照搬 subagent 建议源 + "其他"/"跳过"）
4. 用户选定补源后 → 路由到 `/auto-data:{源}` 落数据 → 再次委派 subagent 复验

**subagent 调用模板**（不要贴具体路径/源名示例，会锚定 subagent 产生偏差）:

```
任务: 为策略 {策略名} (strategy/research/{user}/{name}/) 做本地数据可用性盘点 (read-only, 不拉取新数据)。

SPEC §5 数据合约的数据需求:
  - 需求 A: {资产范围 / 字段 / 频率 / 特殊口径}
  - 需求 B: ...
回测区间: {start}~{end}

对每项需求独立判断:
  (a) 本地缓存是否有可直接消费的数据? 如有, 给出完整访问信息
  (b) 若缺失或部分覆盖, 说明缺什么并建议补齐方案

每项需求回答 HIT / PARTIAL / MISS 三选一 + 可执行的下一步。
禁止 Write/Edit; 禁止调用 /auto-data 拉数据。
```

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明。内容一律来自 subagent 返回，不编造。

**资产列表交叉验证**: 涉及资产筛选时可用 iFinD `smart_stock_picking` 验证（详见 `skills/ifind/references/smart_stock_picking.md`）:
```python
from data_pipeline.clients.ths_client import create_ths_client
result = create_ths_client()._post('/smart_stock_picking', {"searchstring": "沪深300成分股", "searchtype": "stock"})
```

### 2.2 共享组件检查

当 SPEC 引用了 公式 markdown 算子时:

1. **Read `quant_core/factor/ops/CATALOG.md`** — 确认引用的组件全部存在
2. 验证接口签名与 SPEC 参数匹配
3. 缺失 → 触发 `/auto-factor:ops --action build` 创建
4. 接口不匹配 → AskUserQuestion: 扩展组件还是策略中适配?
5. 输出: `[x]` 存在且匹配 / `[ ]` 缺失需创建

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
| 有状态逻辑 (止损/加仓) | `numba.njit` 编译 | 纯 Python for 循环 |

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
# 多品种回测
results = pstarmap(run_backtest, [(sym, cfg) for sym, cfg in pairs])
# 按日期截面计算
result = papply(df, "date", compute_cross_section)
```

- 自动检测 CPU 核心数分配 worker，单任务零开销
- 目标函数必须是模块级 top-level 函数（非 lambda/闭包），因为进程池需 pickle 序列化
- **不适用**: 迭代间有状态传递（滚动累积、前一步→后一步）

```python
# ✅ 并行 — 50 品种独立回测 (14核, 12并行, ~4x 加速)
results = pstarmap(run_backtest, [(sym, cfg) for sym, cfg in pairs])

# ❌ 串行 — 同样 50 品种 (单核, 4x 更慢)
results = [run_backtest(sym, cfg) for sym, cfg in pairs]

# ❌ 误用 — 有状态依赖不可并行
# 每步 position 依赖上一步 portfolio, 必须串行
for i in range(1, len(dates)):
    portfolio[i] = rebalance(portfolio[i-1], signals[i])
```

#### Level 3: 云 GPU (AskUser)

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
| **分钟线 + 任意规模** | **1-8 小时** | **→ AskUser** |
| **ML/DL + 无本地 GPU** | **数小时-天** | **→ AskUser** |
| **分钟线 + 全市场 + ML/DL** | **>1 天** | **→ AskUser** |

AskUser 告知: 预估耗时 + Featurize GPU 云平台 (featurize.cn) 按时计费 + 用户需自行开机提供 SSH 信息。选择上云后委托 `/auto-compute:featurize handoff --step factors`。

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
2. 将实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 窗口大小 / 数据粒度 / 回测区间 / 信号逻辑 / 执行价格 / 成本 / 仓位
3. 发现偏差 → **停止施工** → AskUserQuestion 说明: SPEC 定义 / 实现意图 / 差异影响
4. 确认后先更新 SPEC（含版本记录），再写代码

#### 前视偏差防护

| 规则 | 原因 | Good Practice |
|------|------|---------------|
| `merge`/`join` 必须 `direction="backward"` | 防止使用未来数据 | `pd.merge_asof(signals, prices, on='date', direction='backward')` |
| 信号函数必须 `@no_lookahead` | 自动截断测试 | 装饰器置于信号计算入口 |
| `rolling`/`expanding` 必须指定 `min_periods` | 避免用不足窗口数据 | `df['ret'].rolling(20, min_periods=20).std()` |

```python
# ✅ P0 合规
df = pd.merge_asof(signals, prices, on='date', direction='backward')

@no_lookahead
def compute_signal(df):
    vol = df['ret'].rolling(20, min_periods=20).std()
    return vol

# ❌ P0 违规 — 三条铁律全部触犯
df = df.merge(future_data, on='date')    # 无 direction → 前视
vol = df['ret'].rolling(20).std()         # 无 min_periods → 首行虚高
```

### 3.2 P1 工程规范 — 必须遵守

#### 算子复用 (先扫描后写)

1. Read `quant_core/factor/ops/CATALOG.md` 了解所有可用组件（必做）
2. 按需 Read 子模块 `__init__.py` 获取接口详情
3. 找到可用 → 直接 import，**禁止拷贝到策略目录**
4. 不存在但可复用 → `/auto-factor:ops --action build` 创建后 import

```python
# ✅ Good — quant_core 导入
from quant_core.factor.ops.factors import compute_atr
from quant_core.factor.ops.risk import compute_atr_leverage, compute_vol_multiplier
from quant_core.factor.ops.universe import select_universe

# ❌ Bad — research/ 下重复实现
def my_atr(df, period): ...  # 禁止
```

#### 其他 P1 规范

| 规范 | 说明 |
|------|------|
| SignalFrame 输出 | 输出必须通过 `quant_core.strategy.weight_frame` 验证 |
| SPEC 同步更新 | 代码改动涉及公式/参数时立即更新 SPEC（参数表、公式、数值示例三处对齐） |
| 参数命名一致性 | SPEC 词汇表标注"统一名称"的参数，代码必须用该名称 |
| 跨策略共享逻辑 | ATR / Turtle杠杆 / Vol目标 / 品种筛选 等必须走 算子，禁止 research/ 下重复实现 |
| `@trace_io` | 公共组件函数加装饰器，`TRACE_IO=1` 打印 I/O 摘要，方便 debug 阶段排查 |

#### signals.py 时间参数化 (增量扩展支持)

**强制**: `signals.py` 的日期范围常量必须支持环境变量覆盖，使 data_pipeline 管线能在归档后扩展因子信号到任意时间范围。

```python
import os

# SPEC §4 默认值, 环境变量可覆盖 (data_pipeline 增量扩展时使用)
START_YEAR = int(os.environ.get("STRAT_START_YEAR", "2014"))
END_YEAR = int(os.environ.get("STRAT_END_YEAR", "2024"))
EVAL_START = os.environ.get("STRAT_EVAL_START", "2014-01-01")
EVAL_END = os.environ.get("STRAT_EVAL_END", "2024-12-31")
```

**规则**:
- 所有加载数据的年份范围必须使用 `START_YEAR` / `END_YEAR`
- 所有输出截断的日期范围必须使用 `EVAL_START` / `EVAL_END`
- 默认值从 SPEC §4 回测区间取
- `main()` 的 factor.parquet 输出路径从环境变量 `STRAT_OUTPUT_DIR` 读取, 默认为当前目录:
  ```python
  output_dir = Path(os.environ.get("STRAT_OUTPUT_DIR", str(Path(__file__).parent)))
  factor_df.to_parquet(output_dir / "factor.parquet")
  ```
- 此规范是策略被标记为 `incremental_ready: true` 的前提条件 (详见 archive SKILL.md)

```python
# ✅ 参数命名 — 与 SPEC 词汇表统一
risk_per_atr = config['risk_per_atr']  # SPEC 统一名称
leverage = compute_atr_leverage(atr, risk_per_atr=risk_per_atr)

# ❌ 命名冲突 — 语义相同但名称不同
turtle_risk = 0.01   # SPEC 里叫 risk_per_atr
unit_size = capital * turtle_risk / atr  # 自造参数名
```

---

## §4 施工执行

### 4.1 Checkpoint 协议 (1-4)

全自动运行，不暂停。失败时 AI 自行修复后重跑。结果写入日志文件。

#### Checkpoint 1: 数据加载

| 维度 | 说明 |
|------|------|
| **执行** | 加载 SPEC §5 数据合约声明的全部数据源 |
| **记录** | shape、日期范围、列名、dtypes |
| **PASS** | shape 与 SPEC 预期偏差 <10%；日期覆盖 SPEC 回测区间；无全 NaN 列 |
| **常见失败** | 列名映射错误 → 检查数据源 README 的字段命名；日期格式不一致 → 统一 parse；数据缺口 → 回查 §2.1 盘点结果 |

#### Checkpoint 2: 特征计算

| 维度 | 说明 |
|------|------|
| **执行** | 计算 SPEC §2 定义的全部特征/因子 |
| **记录** | 每特征分布统计 (mean / std / null% / min / max) |
| **PASS** | 无全 NaN 特征；null% 在合理范围；数值量级与 SPEC 预期一致 |
| **常见失败** | 全 NaN → 公式引用了不存在的列；极端值 → 单位/量纲错误；shape 不匹配 → groupby 键或 merge 键错误 |
| **锚点验证** | 若 SPEC §4.3 有此阶段锚点 (如 IC 统计表)，与锚点数值比对，超出容忍范围 → **立即停止** (详见 `agent/skills/strategy/spec/references/intermediate_anchors.md`) |

#### Checkpoint 3: 信号生成

| 维度 | 说明 |
|------|------|
| **执行** | 基于特征生成交易信号 |
| **记录** | 换手率、自相关系数、信号分布 (多/空/平仓占比) |
| **PASS** | 非全零/常量信号；换手率与策略类型匹配 (日频因子 <0.3, CTA 择时可更高)；信号变化频率合理 |
| **常见失败** | 全零信号 → 阈值/边界条件逻辑错误；换手率过高 → 信号震荡检查平滑逻辑；信号延迟 → 检查 shift/lag 方向 |
| **锚点验证** | 若 SPEC §4.3 有此阶段锚点 (如分组收益表)，与锚点比对 |

#### Checkpoint 4: 回测执行

| 维度 | 说明 |
|------|------|
| **执行** | 用信号驱动回测引擎，生成净值曲线 |
| **记录** | NAV 起止值、最大回撤点、关键转折日期 |
| **PASS** | NAV 非平坦（有正常波动）；无 NaN/Inf；无单日 >50% 的异常跳变 |
| **常见失败** | 平坦 NAV → 信号未转化为仓位，检查 position sizing；异常跳变 → 杠杆/合约乘数错误；全程亏损 → 先排除代码 bug 再考虑策略本身 |
| **边界** | 此处**仅验证回测可运行**，Sharpe/Calmar 等指标评估属于 Phase 4 backtest 职责 |

### 4.2 经验辅助 (第二次修复前触发)

当 Checkpoint 自动修复 1 次仍失败时，第二次修复前触发经验检索:

1. **触发条件**: 首次自动修复后 re-run 仍 FAIL
2. **执行检索**: 引用 `agent/skills/strategy/experience/references/retrieval_protocol.md` 的 Subagent 调用模板，`phase="construct"`，`concern` 描述失败模式（如 "Checkpoint 2 shape mismatch: expected (2500, 384) got (2500, 200)"）
3. **匹配到经验** → 应用建议修复
4. **修复成功** → 摘要标注: `PASS (经验辅助: [标签] → 修复动作)`
5. **仍失败** → AskUserQuestion，附带经验检索结果
6. **记录引用**: `cite_experience.py --phase construct`

> 仅在"自动修复 1 次失败后"才触发 subagent，避免无谓开销。

### 4.3 构建摘要

```
【构建摘要】 {strategy_name}

Checkpoint 1 (数据加载):  PASS — (2500×384) 2015-01-02~2025-12-31
Checkpoint 2 (特征计算):  PASS — mean=0.02 std=1.1 null=3.2%
Checkpoint 3 (信号生成):  PASS — 换手率=0.15 自相关=0.72
Checkpoint 4 (回测执行):  PASS — Calmar=0.82 Sharpe=0.67

生成文件:
  strategy/research/{user}/{name}/exploration/signals.py   — 信号计算
  strategy/research/{user}/{name}/exploration/strategy.py  — 策略主逻辑
  strategy/research/{user}/{name}/exploration/verify_no_lookahead.py — 验证脚本
```

### 4.4 冒烟测试 (Smoke Test)

> **定位**: 施工阶段的代码可运行性验证，**不替代** Phase 3 (debug) 和 Phase 4 (backtest)。

Checkpoint 1-4 逐步验证各环节输出，冒烟测试在全部 Checkpoint PASS 后执行一次**端到端全流程运行**:

1. **执行**: 从数据加载到最终净值，单次完整运行全部代码
2. **验证项** (仅检查代码健康度，不做策略评估):

| 检查项 | PASS 标准 | FAIL 行动 |
|--------|----------|----------|
| 无运行时异常 | 全流程零 Exception | 定位报错行修复 |
| 输出完整性 | SignalFrame / NAV 文件均已生成 | 检查缺失环节 |
| 数值合理性 | 无 NaN/Inf 传播、收益率 ∈ [-100%, +100%] | 追踪异常值来源 |
| 日期连续性 | 输出日期范围覆盖 SPEC 回测区间 | 检查数据加载 / 信号截断 |

3. **产物**: 冒烟测试不生成独立报告，结果记录在构建摘要的末行:
   ```
   冒烟测试: PASS — 端到端 {T}s, 输出 {N} 行 × {M} 列, 日期 {start}~{end}
   ```

4. **边界**:
   - 冒烟测试**不评估**策略表现 (Sharpe/Calmar/回撤等指标仅在 backtest 阶段计算和评判)
   - 冒烟测试**不做**参数敏感性、鲁棒性、前视偏差深度检验 (属于 debug 阶段)
   - 冒烟测试**不做**分年度/分品种细粒度归因 (属于 backtest 阶段)

### 4.5 ASK 触发点

- SPEC 环节实现方式有多种且影响结果 → 说明差异对表现的影响
- 数据加载后 shape 与 SPEC 偏差 >10% → 实际 vs 预期，可能原因
- 复用组件接口不完全匹配 → 覆盖率，改现有 vs 新写
- SPEC 未定义的边界情况 → 场景和影响，可选方案
- 计算复杂度超出本机能力 → 预估耗时、云端选项（详见 §2.3 Level 3）

---

## §5 下一步路由

construct 完成（构建摘要 + 冒烟测试 PASS）后，自动进入下一阶段:

| 下一步 | 条件 | 说明 |
|--------|------|------|
| `/auto-strategy:debug` | 默认 | 代码验证: 前视偏差深度检验、参数敏感性、边界条件 |
| `/auto-strategy:backtest` | 用户跳过 debug | 构建摘要标注"未经 debug 验证" |

> **重要**: construct 的 Checkpoint 4 和冒烟测试仅验证代码可运行且输出合理，**不构成策略有效性的判断依据**。策略表现评估必须经过 debug 验证 + backtest 完整回测。
