# SPEC — sector_rotation

> **用途**: 人与助理在动代码之前对齐逻辑的"合约文件".
>
> **★ StrategyBase 注册字段**:
> - **strategy_code**: `SECTOR_ROTATION_V1`
> - **strategy_name**: `行业轮动策略`
> - **author**: `panyue`
> - **version**: `0.1.0`
> - **category**: `rotation`
> - **horizon**: `M`
> - **asset**: `sector`
> - **turnover**: `mid`
> - **description**: 月末按近 60 日动量挑前 3 个行业等权持有
>
> **★ SPEC 独有字段**:
> - **来源类型**: `self_designed`
> - **来源报告**: —
> - **文献ID**: —
> - **策略族**: —
> - **研究类型**: exploration

## 1. 来源
- 自研, 无原始研报.
- **暂停推进**: 否
- **暂停原因**: —
- **是否废弃**: 否
- **废弃原因**: —

## 2. 策略逻辑
行业层面动量效应在月度尺度持续, 来源于机构调仓的同向性和信息扩散的滞后. 在牛熊切换急的市场失效.

## 3. 参数词汇表

| 参数 | 单位 | 含义 | 值 | 约束 | 来源 |
|---|---|---|---|---|---|
| `lookback` | 交易日 | 动量回看窗口 | 60 | >0 | [假设] |
| `top_n` | 个 | 持有行业数 | 3 | >0 | [假设] |
| `rebal_period` | 月 | 调仓周期 | 月末 | — | [假设] |
| `start_date` | — | 回测起始 | 2018-01-01 | — | [假设] |
| `end_date` | — | 回测截止 | 2024-12-31 | — | [假设] |

## 4. 信号定义+调仓

每根 bar 触发 handle_bar, 用 context.now 判断是否为月末交易日; 月末时计算 momentum 排名:

```python
score[i] = close[i, t] / close[i, t - lookback] - 1
target = top top_n by score (descending)
for ind in target: order_target_percent(ind, 1/top_n)
for ind not in target: order_target_percent(ind, 0)
```

### 4.1 代码方向声明
- 排名方向: SPEC 排名 1 = 动量最高 (多头); pandas rank 默认相反, 实现需 `rank(ascending=False)`.
- 买卖方向: rank 前 top_n 调 `order_target_percent(obid, 1/top_n)`; 否则清仓 (`order_target_percent(obid, 0)`).
- 调仓时点: handle_bar 内自判 `context.now.month != context.last_rebal_month`, 不依赖 scheduler mod.

## 5. 数据合约
- `gild_cn_eq_index_quote_1d_close_price` (date×secucode, 行业指数收盘)
- universe: 中信一级行业指数 (29 个)

## 6. 回测约束

**目标模式**: realistic

### 6.1 价格约束 (PriceLimitConfig)
- mode: derived
- board_pcts: 默认

### 6.2 撮合约束 (SuspensionConfig + volume_limit_pct + slippage_bps)
- suspension.mode: derived_zero_volume
- volume_limit_pct: 0.05
- slippage_bps: 2.0

### 6.3 universe 过滤 (STConfig + DelistConfig)
- st.mode: off
- delist.mode: off

### 6.4 分红 / 拆股 (DividendConfig + SplitConfig)
- dividend.mode: off
- split.mode: off

## 7. rqalpha 集成

### 7.1 Strategy 类骨架

```python
class Strategy(StrategyBase):
    strategy_code = "SECTOR_ROTATION_V1"
    tags = {"category": "rotation", "horizon": "M", "asset": "sector", "turnover": "mid"}
    def init(self, context):
        context.last_rebal_month = None
    def handle_bar(self, context, bar_dict):
        if context.now.month == context.last_rebal_month:
            return
        from rqalpha.apis import order_target_percent, history_bars
        # 信号计算 + 下单 ...
        context.last_rebal_month = context.now.month
```

### 7.2 handle_bar 频率
- frequency: 1d
- 调 history_bars: 是 — `history_bars(obid, lookback+1, "1d", "close")`

### 7.3 调仓时点
handle_bar 内自判 `context.now.month`, 不用 scheduler.

### 7.4 下单 API
order_target_percent — 月末按目标权重重置.

### 7.5 RQAlphaPlusRunner.run() 参数

```python
result = Strategy().run(
    start_date="2018-01-01",
    end_date="2024-12-31",
    initial_cash=10_000_000,
    benchmark="000300.XSHG",
    universe=[...],
    constraints=BacktestConstraints.realistic(),
)
```

## 9. 回测区间与预期
- 起止时间: 2018-01-01 ~ 2024-12-31
- 初始资金: 10_000_000
- benchmark: 000300.XSHG
- 预期 Sharpe: 0.8 ~ 1.5
- 预期 maxdd: 15% ~ 25%
- 预期 turnover: 5 ~ 10
- 预期 annualized_return: 8% ~ 15%

## 10. 前视偏差清单
- [ ] T+1 持仓时序: 月末计算信号后, 信号生效时点必须是次月首根 bar, 不能用月末当日开盘价撮合.
- [ ] 调仓时点: 用 `context.now` 判断月末, 不能用 future month info.
- [ ] 未来收益对齐: lookback 计算 close[t-60] 到 close[t], 不包含 close[t+1].
