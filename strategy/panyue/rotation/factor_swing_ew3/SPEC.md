# SPEC — factor_swing_ew3

> **用途**: 三策略等权组合的定版合约 (组合策略, 成员来自 factor_swing_reversal 与 factor_momentum_tracking 研究线)。
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `FSR_300_EW3_K15_W20`
> - **strategy_name**: `三策略等权组合-沪深300`
> - **author**: `panyue`
> - **version**: `1.0.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `stock`
> - **turnover**: `high`
> - **description**: `动量×反转×相位切换三腿持仓层等权月末再平衡 (hs300)`
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_designed`
> - **策略族**: `standard_factor_pool`

## 1. 来源

自研组合策略 (2026-07-07 用户确认入库)。依据: factor_swing_reversal r4 期 NAV 层等权分析 — 三腿 (EXNAV_RGM / RAWNAV_XS / R12 动量) 等权月末再平衡: 38.9% / 夏普 1.81 / MDD **-17.2%** / Calmar **2.25**, 全维优于任意单腿; 三腿超额相关 0.39~0.72, 回撤错峰。成员策略详细规约见 `strategy/panyue/rotation/factor_swing_reversal/SPEC.md` (v0.5.0) 与 `factor_momentum_tracking/SPEC.md` (R12 口径)。

## 2. 策略逻辑

因子动量 (拥挤形成期延续溢价) 与因子反转 (拥挤出清期回归溢价) 是同一拥挤周期的两个相位; 三腿分别收割: R12 纯动量 / RAWNAV_XS 纯反转 / EXNAV_RGM 相位自适应切换。组合 = 对相位的分散化, 超额回撤错峰使组合回撤显著低于收益同量级的单腿。失效条件: 三腿同源 (43 AI 池) 的池级 alpha 整体衰减不可分散。

## 3. 参数词汇表

全部冻结沿用成员策略 (factor_swing_reversal SPEC.3 / R12): K=15, N=30, LB=12, RWPD_W=20, BLEND_ALPHA=0.3, BUFFER_MULT=1.5, WEEKLY_N_PCT=0.10, TOP_I=30, REGIME_THETA=0.5, MIN_SWING_HISTORY=4。组合参数: 腿数 3, 腿权重 = 等权 1/3, 再平衡 = 月末 (与腿内月度调仓同时点)。

## 4. 信号定义 + 调仓

- 月末 T: 三腿各自独立选因子 (R12=ICCALMAR / XS=rawnav swing top15 / RGM=frac_down≥0.5 切 exnav swing 否则 ICCALMAR) → 各腿 IC 加权 MKTZ 共识 → hs300 top30 SW+BM1.5 (腿内归一) → **持仓层合并: w(股) = Σ腿内权重 × 1/3** (月末再平衡等权预算);
- 周末: 各腿独立 W10 缓冲带微调 (cap N×10%); RGM 腿先做 H 确认 veto (剔除新确认 H 的持有因子);
- T0 信号 → T+1 close 执行 (P13); 持仓层合并与 NAV 层等权的差异仅换手净额 (同股对冲, 方向有利)。
- 前视清单: 沿用成员策略全部条款 (RWPD confirmed_at ≤ T / IC score[t]×ret[t+1] / expanding 统计量 / T+1 执行)。

## 5. 数据合约

与 factor_swing_reversal SPEC.5 完全一致 (43 AI 槽位 result 域 score + close_adj + 000300 成分 + 指数 close + dividend/split 事件流), 无新增。

## 6. 回测约束

沿用系列: dividend/split = matrix, 其余 off, slippage 5bps, P13 千1.5 (`use_flat_rate_cost=True`)。

### 6.1-6.3 price_limit / suspension / st / delist / volume

- price_limit mode: `off`; suspension mode: `off`; st mode: `off`; delist mode: `off`; volume_limit_pct: `None`; slippage_bps: `5.0` [沿用系列值]

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)

- dividend mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_dividend_event`
- split mode: `matrix`, matrix_name: `ricequant_cn_eq_stock_split_event`

### 6.6 extra_mods

```python
extra_mods = {
    "matrix_data": {
        "listed_date_mapping": {
            "matrix_name": "ricequant_cn_cs_basicinfo_listed_date",
            "encoding": "iso",
        }
    }
}
```

## 7. rqalpha 集成

单文件单类 `Strategy(StrategyBase)` (P5 standalone 全链路内联, prepare 现算面板 ~1-2 分钟); handle_bar 自判调仓时点; `order_target_percent`; run() 参数: `start_date=2020-01-01`, `end_date=2026-06-12`, `initial_cash=100000000`, frequency=1d, matching_type=current_bar。

## 9. 回测区间与预期

- 起止时间: 2020-01-01 ~ 2026-06-12 (`start_date`: 2020-01-01, `end_date`: 2026-06-12); universe hs300; benchmark `000300.SH`;
- 预期 (NAV 层等权分析锚点): 年化 ~38.9%, 夏普 ~1.8, MDD ~-17.2%, Calmar ~2.25; 持仓层合并版允许小幅偏离 (换手净额效应);
- ⚠ 池构成事后性偏差沿用声明 (score 回填, 绝对收益系统性高估; 组合的相对优势可信)。

## 10. 前视偏差清单

| # | 前视点 | 防御 |
|---|---|---|
| 1 | RWPD 确认滞后泄露 | confirmed_at ≤ T 过滤 (成员策略同款) |
| 2 | IC/序列未来耦合 | score[t]×ret[t+1]; 名单月末刷新持有次月 |
| 3 | expanding 统计量全样本化 | amp_norm / frac_down 逐 T 计算 |
| 4 | T+1 持仓时序 | 信号日不成交, T+1 close 递延 |

## 版本记录

- 2026-07-07 (v1.0.0 补记, standard v1 入库) — r1 回测 39.9%/夏普 2.117/MDD -16.9%/**Calmar 2.36 (全研究线新高)**, 对齐并小幅优于 NAV 层锚点 (38.9%/-17.2%/2.25, 持仓层同股对冲换手净额效应, 方向符合预期); 单腿等价性验证 trades 1092/1092, nav Δ0.06%。构建期修复三个实现偏差: ① 周度全量 reconcile → 增量 diff (漂移保持); ② swap 后腿内归一 → 研究版 freed=n_swap/N 不归一; ③ **diff 执行先买后卖 → 先卖后买 (先买因现金不足被拒单, 02-10 案例 3卖1买)**。verify 7/7 PASS → `.data/strategy/code/rotation/factor_swing_ew3/v1/`。tags origin 标签缺口同 factor_swing_reversal v1 (实际 self_designed 以 SPEC header 为准)。
- 2026-07-07 (v1.0.0) — 用户指令定版入库: NAV 层等权分析 (r4 期) 的可交易实现 (持仓层三腿等权), 与 TRI_VOTE2 并列为 factor_swing_reversal 研究线的两个 standard 产物。
