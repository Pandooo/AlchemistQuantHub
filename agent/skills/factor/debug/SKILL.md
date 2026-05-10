---
name: debug
description: 自动验证工具。对因子代码执行7层验证（静态分析→截断测试→时间戳审计→合成基准→经济合理性→增量一致性→组合构建审计），输出 DEBUG_REPORT.md。触发词：/auto-factor:debug、验证因子、前视偏差检查
argument-hint: [factor_name] [--round rN]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 3
depends-on: ["/auto-factor:construct → 因子代码"]
produces: ["factor/research/{user}/{name}/rounds/r{N}/DEBUG_REPORT.md"]
next: /auto-factor:backtest
skip-allowed: true  # 可跳过进入 backtest, 但 /auto-factor:standard 会强制检查 debug 是否已通过 — 未验证的因子禁止标准化
---

# /auto-factor:debug — 自动验证 (Phase 3)

> **流程位置**: Phase 3 — 上一步: `/auto-factor:construct` | 下一步: `/auto-factor:backtest`
> **交互模式**: 全自动执行 L1-L7，仅在 ASK 触发点中断。

---

## §1 前置准备

### 1.1 前置条件

- 因子代码存在于 `factor/research/{user}/{name}/`（路径从 `factor/research/_path_index.yaml` 获取）
- Factor.calc 满足 construct §3.1 P0 铁律 (只读 data 字典 + 不切到未来)

### 1.2 轮次管理

DEBUG_REPORT.md 写入 `factor/research/{user}/{name}/rounds/r{N}/`，与 backtest/align 共享轮次号。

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
2. **逐项比对代码与 SPEC**: 数据粒度、窗口参数单位/数值、因子公式、横截面排序方式、中性化设置、回测区间
3. **发现偏差 → 停止**，AskUserQuestion 上报（SPEC 定义 / 代码实现 / 差异）
4. **偏差修正后才进入验证**

### 2.2 计算资源评估

从 construct Checkpoint 4 日志提取 `T_base`，结合 20% 样本池倍率估算总耗时：

| 因子特征 | T_base | L4 (20%×50) | L6 (20%×10) | 总计 |
|---------|--------|-------------|-------------|------|
| 日线 + <500品种 | ~10s | ~1.7 min | ~20s | ~3 min |
| 日线 + 全市场 | ~2 min | ~20 min | ~4 min | ~30 min |
| **分钟线** | **~15 min** | **~2.5 h** | **~30 min** | **~4 h** |
| **分钟线 + ML** | **>30 min** | **~5 h** | **~1 h** | **~8 h** |

**ASK 触发**: 当 `T_base > 10 min`（总耗时 > 2.5 小时），AskUserQuestion:

```
debug L4/L6 预估总耗时约 {N} 小时。
  [1] 云端加速 — 委托 /auto-compute:compute-featurize handoff --step debug (M2+ 待补)
  [2] 本地继续 — 预计 {N} 小时
  [3] 跳过 L4+L6 — 仅执行 L1-L3+L5+L7（快速验证）
```

选择 [3] 时，报告标注 "L4/L6: SKIPPED (用户选择跳过)"。

---

## §3 验证执行

### 3.1 样本池方案 (20% 窗口)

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

**两个信任域**: L1-L3/L6 覆盖 **因子计算层** (Factor.calc + `quant_core.factor.legacy.BaseFactor` + `quant_core.factor.execute`); L4/L5/L7 覆盖 **组合构建层** (`quant_core.scorer.grouping_test` 分组净值 / `quant_core.strategy.RQAlphaPlusRunner` 回测引擎)。两域必须同时通过。

#### L1: 静态分析 `scripts/static_scan.py` — 秒级

扫描因子代码**及其 quant_core 依赖链**中的高风险模式：T+0 前视、shift(-N)、merge 无 direction、bfill、全样本统计、`data["..."].loc[ > bar_date :]` 切到未来。调用 `scan_with_dependencies()` 自动解析 `from quant_core.factor.* import` / `from quant_core.scorer import`。

> 常见模式详见 `references/common_bugs.md` (M2+ 待补)

#### L2: 多档截断测试 `scripts/truncation_test.py` — 20% 窗口, ~0.6x

在 20% 样本窗口内，用 50%/70%/90% 三档截断数据重跑因子, 对比重叠期一致性。截断逻辑由 debug 脚本驱动 (传入预切片 data 字典), 利用 `Factor.calc(data)` 是逐 bar 调用模型, 截断不同长度后该日因子值应不变.

| 不一致起始档 | 含义 | 风险 |
|-------------|------|------|
| 仅 90% | 边界效应 | 低 |
| 70% 起 | 可能前视偏差 | 中 |
| 50% 起 | 几乎确定前视偏差 | 高 |

#### L3: 时间戳审计 `scripts/timestamp_audit.py` — 全量, O(n)

遍历所有 merge/join 结果，验证右表时间戳 ≤ 左表。调用 `validate_no_future_merge()`。

#### L4: 合成基准对比 `scripts/benchmark_test.py` — 20% 窗口, ~10x

在 20% 样本窗口上执行：

1. **原始运行**: 因子在窗口上单次执行（或复用 construct 已缓存的因子值），生成真实因子序列
2. **随机基准 (下界)**: 合成 50 组随机因子值, 在同一窗口走 `quant_core.scorer.grouping_test` 算分层净值分布
3. **前移基准 (上界)**: 将真实因子值前移 1 期，在同一窗口算分层净值
4. **判定**: 真实分层净值 spread 应在随机(下界)和前视(上界)之间

**分组净值层面对比**: 通过 `run_layered_benchmark()` (走 `quant_core.scorer.grouping_test`) 在分层净值层面对比 — 检测组合构建层 (分组 + nav 累乘) 是否引入前视。

> **禁止跳过**: 不得以"已有 IC/分层"为由跳过 L4。IC 验证选股能力，L4 验证净值计算的时序合规性，不可替代。

#### L5: 经济合理性检查 `scripts/sanity_check.py` — 全量, 1x

检查因子换手频率、横截面波动响应、IC 时序自相关是否与因子类型匹配 (动量/价值/质量等的典型行为)。

**分组单调性检查** (`--groups groups_10.csv`):
- **分组单调性**: 检测中间组紊乱（头尾正确但中间无序 → 前视偏差特征）和 G1-G2 跳跃异常
- **分组方向**: G_last > G1 (方向倒转) → 因子方向写反 / 前视偏差强信号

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

在 20% 样本窗口内随机抽样时间点 T_n，分别用 `[T0, T_n]` 和 `[T0, T_n+1]` 运行因子计算，比较 T_n 时刻因子值是否一致。增加一天未来数据导致历史值改变 → 依赖未来信息。

**子区间一致性** (复用同一脚本): 在窗口内随机抽取子区间，截断后 vs 完整运行对比，检测长程信息泄露和滚动窗口边界问题。调用 `run_subperiod_consistency()`。

**判定**: 任一抽样点/子区间出现变化 → FAIL。

> **AQH 因子层简化**: construct §3.1 已声明 Factor.calc 是逐 bar 调用 + data 由 execute_factor 预切片. L6 是对该承诺的**端到端验证** — 若 Factor.calc 老实地只读 data 字典, L6 应全 PASS.

#### L7: 组合构建层审计 `scripts/portfolio_audit.py` — 全量, 1x

验证 "因子值 → 分组持仓 → 日度收益" 链路的时序合规性 (走 `quant_core.scorer.grouping_test` + `quant_core.strategy.RQAlphaPlusRunner`):
- **T+1 执行验证**: 换仓日分组变化是否从下一交易日才生效 (RQAlphaPlus handle_bar 默认 T+1)
- **持仓-因子时序对齐**: 每天持仓只依赖当天之前已知的因子值

> L2/L6 验证因子计算层, 本层覆盖**组合构建层** (`quant_core.scorer` 分组 + `quant_core.strategy` 引擎). 两域互相独立, 必须分别校验.

### 3.3 经验辅助

验证失败时，调用经验检索 (详见 `agent/skills/factor/experience/references/retrieval_protocol.md`, M2+ 待补)，检索同类因子的历史 debug 经验，辅助定位问题。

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
| 7/7 PASS | `/auto-factor:backtest` | 正常流转 |
| 有 FAIL，用户确认修复 | 修复代码 → `/auto-factor:debug` (新轮次) | 迭代验证 |
| 有 FAIL，用户选择跳过 | `/auto-factor:backtest` | 报告标注未通过层 |
| SUSPECT_UNRESOLVED | **阻止**进入 backtest | 必须先解决极端指标问题 |
