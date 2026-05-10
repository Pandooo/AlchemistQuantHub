---
name: debug
description: 自动验证工具。对策略代码执行7层验证（静态分析→截断测试→时间戳审计→合成基准→经济合理性→增量一致性→组合构建审计），输出 DEBUG_REPORT.md。触发词：/auto-strategy:debug、验证策略、前视偏差检查
argument-hint: [strategy_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-strategy:strategy) ──
phase: 3
depends-on: ["/auto-strategy:construct → 策略代码"]
produces: ["strategy/research/{user}/{name}/rounds/r{N}/DEBUG_REPORT.md"]
next: /auto-strategy:backtest
skip-allowed: true  # 可跳过进入 backtest, 但 /archive 会强制检查 debug 是否已通过 — 未验证的策略禁止归档
---

# /auto-strategy:debug — 自动验证 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-strategy:construct` | 下一步: `/auto-strategy:backtest`
> **交互模式**: 全自动执行 L1-L7，仅在 ASK 触发点中断。

---

## §1 前置准备

### 1.1 前置条件

- 策略代码存在于 `strategy/research/{user}/{name}/`（路径从 `_path_index.yaml` 获取）
- 信号函数已加 `@no_lookahead` 装饰器

### 1.2 轮次管理

DEBUG_REPORT.md 写入 `strategy/research/{user}/{name}/rounds/r{N}/`，与 backtest/align 共享轮次号。

| 场景 | 处理 |
|------|------|
| 当前轮次不存在 | `next_round_dir()` 创建新轮次 |
| 当前轮次无 DEBUG_REPORT.md | 复用当前轮次 |
| 当前轮次已有 DEBUG_REPORT.md | 创建新轮次 |

使用 `save_round_metadata()` 更新 phases: `{"debug": "passed|failed", "debug_layers": "7/7"}`。

---

## §2 前置检查

### 2.1 SPEC 一致性核查

在运行任何验证前，必须完成：

1. **Read SPEC.md 全文**
2. **逐项比对代码与 SPEC**: 数据粒度、窗口参数单位/数值、信号逻辑、执行价格、成本、仓位公式
3. **发现偏差 → 停止**，AskUserQuestion 上报（SPEC 定义 / 代码实现 / 差异）
4. **偏差修正后才进入验证**

### 2.2 计算资源评估

从 construct Checkpoint 4 日志提取 `T_base`，结合 20% 样本池倍率估算总耗时：

| 策略特征 | T_base | L4 (20%×50) | L6 (20%×10) | 总计 |
|---------|--------|-------------|-------------|------|
| 日线 + <500品种 | ~10s | ~1.7 min | ~20s | ~3 min |
| 日线 + 全市场 | ~2 min | ~20 min | ~4 min | ~30 min |
| **分钟线** | **~15 min** | **~2.5 h** | **~30 min** | **~4 h** |
| **分钟线 + ML** | **>30 min** | **~5 h** | **~1 h** | **~8 h** |

**ASK 触发**: 当 `T_base > 10 min`（总耗时 > 2.5 小时），AskUserQuestion:

```
debug L4/L6 预估总耗时约 {N} 小时。
  [1] 云端加速 — 委托 /auto-compute:featurize handoff --step debug
  [2] 本地继续 — 预计 {N} 小时
  [3] 跳过 L4+L6 — 仅执行 L1-L3+L5+L7（快速验证）
```

选择 [3] 时，报告标注 "L4/L6: SKIPPED (用户选择跳过)"。

---

## §3 验证执行

### 3.1 样本池策略 (20% 窗口)

L2/L4/L6 是计算密集层，采用 **20% 样本池** 降低耗时同时保留检测能力。

**原理**: 取时间序列**最新 20%** 作为验证窗口（数据加载仍包含全量用于 warmup）。前视偏差是系统性的——如果存在，在任意子区间都会显现；最新窗口还覆盖最活跃的市场状态。

| 层 | 全量耗时倍数 | 20% 窗口倍数 | 降幅 |
|----|------------|-------------|------|
| L2 截断测试 | ~3x | ~0.6x | 5× |
| L4 合成基准 | ~100x | ~10x | 10× |
| L6 增量一致性 | ~10x | ~2x | 5× |
| **总计** (含其他层) | **~118x** | **~16x** | **~7×** |

> **不适用 20% 的层**: L1 静态分析 (秒级)、L3 时间戳审计 (全量线性扫描)、L5 经济合理性 (单次)、L7 组合构建审计 (单次)。

### 3.2 七层验证

按顺序执行，某层失败不阻塞后续层（全部跑完再汇总）。

**两个信任域**: L1-L3/L6 覆盖 **因子计算层**（策略代码 + 代码组件依赖）; L4/L5分组/L7 覆盖 **组合构建层**（compute_layered_nav 等共享库）。两域必须同时通过。

#### L1: 静态分析 `scripts/static_scan.py` — 秒级

扫描策略代码**及其 代码组件依赖链**中的高风险模式：T+0 前视、shift(-N)、merge 无 direction、bfill、全样本统计。调用 `scan_with_dependencies()` 自动解析 `from quant_core.factor.ops.xxx import`。

> 常见模式详见 `references/common_bugs.md`

#### L2: 多档截断测试 `scripts/truncation_test.py` — 20% 窗口, ~0.6x

在 20% 样本窗口内，用 50%/70%/90% 三档截断数据重跑信号，对比重叠期一致性。调用 `@no_lookahead` 装饰器内置截断逻辑。

| 不一致起始档 | 含义 | 风险 |
|-------------|------|------|
| 仅 90% | 边界效应 | 低 |
| 70% 起 | 可能前视偏差 | 中 |
| 50% 起 | 几乎确定前视偏差 | 高 |

#### L3: 时间戳审计 `scripts/timestamp_audit.py` — 全量, O(n)

遍历所有 merge/join 结果，验证右表时间戳 ≤ 左表。调用 `validate_no_future_merge()`。

#### L4: 合成基准对比 `scripts/benchmark_test.py` — 20% 窗口, ~10x

在 20% 样本窗口上执行：

1. **原始运行**: 策略在窗口上单次执行（或复用 construct 已缓存的信号），生成真实收益
2. **随机基准 (下界)**: 合成 50 组随机信号，在同一窗口计算收益分布
3. **前移基准 (上界)**: 将真实信号前移 1 期，在同一窗口计算收益
4. **判定**: 真实收益应在随机(下界)和前视(上界)之间

**因子策略**: 使用 `run_layered_benchmark()` 在分层净值层面对比——唯一能检测 `compute_layered_nav` 前视偏差的测试。

> **禁止跳过**: 因子策略不得以"已有 IC/分层"为由跳过 L4。IC 验证选股能力，L4 验证净值计算的时序合规性，不可替代。

#### L5: 经济合理性检查 `scripts/sanity_check.py` — 全量, 1x

检查换手频率、波动率响应、仓位自相关是否与策略类型匹配。

**因子策略额外检查** (`--groups groups_10.csv`):
- **分组单调性**: 检测中间组紊乱（头尾正确但中间无序 → 前视偏差特征）和 G1-G2 跳跃异常
- **分组方向**: G_last > G1 (方向倒转) → 前视偏差强信号

**极端指标回检** (`--metrics-json` + `--ic-series`): 任一指标超标 → SUSPECT，L4+L7 强制。

| 指标 | 阈值 | 依据 |
|------|------|------|
| rank_ic_mean | >10% | 典型好因子 3-8% |
| rank_icir | >2.5 | 非日频/高频几乎不可能 |
| ls_annual | >25% | 月频截面因子天花板 |
| ls_sharpe / ls_calmar | >3.0 | 同上 |
| long_annual | >30% | 超全市场均值+30% |
| ic_cumulative_slope | >0.50 | 正常组 ~0.3 |

退出码: `0`=PASS, `1`=FAIL, `2`=SUSPECT

#### L6: 增量一致性测试 `scripts/incremental_test.py` — 20% 窗口, ~2x

在 20% 样本窗口内随机抽样时间点 T_n，分别用 `[T0, T_n]` 和 `[T0, T_n+1]` 运行信号函数，比较 T_n 时刻值是否一致。增加一天未来数据导致历史值改变 → 依赖未来信息。

**子区间一致性** (复用同一脚本): 在窗口内随机抽取子区间，截断后 vs 完整运行对比，检测长程信息泄露和滚动窗口边界问题。调用 `run_subperiod_consistency()`。

**判定**: 任一抽样点/子区间出现变化 → FAIL。

#### L7: 组合构建层审计 `scripts/portfolio_audit.py` — 因子策略, 全量, 1x

验证 "因子值 → 分组持仓 → 日度收益" 链路的时序合规性:
- **T+1 执行验证**: 换仓日分组变化是否从下一交易日才生效
- **持仓-因子时序对齐**: 每天持仓只依赖当天之前已知的因子值

> L2/L6 的 `@no_lookahead` 只保护因子计算函数，不覆盖组合构建 (quant_core.optimizer / quant_core.scorer 等共享库)。本层弥补信任域盲区。

### 3.3 经验辅助

验证失败时，调用经验检索 (详见 `agent/skills/strategy/experience/references/retrieval_protocol.md`)，检索同类策略的历史 debug 经验，辅助定位问题。

---

## §4 报告与路由

### 4.1 ASK 触发点

| 触发条件 | 行为 |
|---------|------|
| L2 截断不一致但原因不确定 | 说明异常/位置/影响，提供忽略/修复/深入调查选项 |
| L4 基准测试表现异常好 | 可能原因 + 建议检查方向 |
| L5 经济合理性不匹配 | 偏差描述 + 可能含义 |
| L5 极端指标触发 SUSPECT | 列出超标指标 + 同类正常范围；L4+L7 完成前不可继续；跳过则标注 SUSPECT_UNRESOLVED 阻止归档 |
| L6 增量一致性失败 | 具体时间点/资产 + 前视来源分析 + 修复建议 |
| 预估总耗时 > 2.5 小时 | 云端 / 本地 / 跳过 L4+L6 三选一 (§2.2) |

### 4.2 报告

使用 `templates/debug_report.md` 模板输出 `rounds/r{N}/DEBUG_REPORT.md`。

### 4.3 下一步路由

| 条件 | 路由 | 说明 |
|------|------|------|
| 7/7 PASS | `/auto-strategy:backtest` | 正常流转 |
| 有 FAIL，用户确认修复 | 修复代码 → `/auto-strategy:debug` (新轮次) | 迭代验证 |
| 有 FAIL，用户选择跳过 | `/auto-strategy:backtest` | 报告标注未通过层 |
| SUSPECT_UNRESOLVED | **阻止**进入 backtest | 必须先解决极端指标问题 |
