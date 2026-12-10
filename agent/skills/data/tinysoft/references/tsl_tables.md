# 天软 TSL 取数契约 — 表名、函数、周期常量

> 来源: `2026-07-06-深圳天软科技-数据更新-行情数据：沪深Level2行情数据.pdf` §3。
> 上游: [[tinysoft/SKILL.md|/auto-data:tinysoft]] · 姊妹: [[l2_indicators|L2 指标字典]]

## 1. ★ 表名后缀 — 最容易踩的坑

Level-2 的四种数据类型**都存在 `tradetable` 里**, 靠**证券代码后缀**区分。
后缀写错不会报错, 只会取到另一种数据:

| 数据类型 | 表 | 代码写法 | 取数函数 |
|---|---|---|---|
| L2 快照 (10 档) | `tradetable` | `"SH600000"` | `TradeDetails2(起,止,返回类型,期货标志)` |
| 逐笔委托 | `tradetable` | **`"SH600000.c"`** | `GetOrderBookData(起,止)` |
| 逐笔成交 | `tradetable` | **`"SH600000.t"`** | `GetTickByTickData(起,止)` |
| 最优价前 50 笔 | `tradetable` | **`"SH600000.o2"`** | `GetTop50AtBestPrice(起,止,买卖方向)` |
| 分钟/秒线 | **`markettable`** | `"SH600000"` | `TradeDetails2(起,止,周期,期货标志)` |

两种等价写法 —— 调函数, 或直接查表:

```
// 函数式
setsysparam(pn_stock(), 'SH600000');
return GetOrderBookData(20260205T, 20260205T);

// 查表式 (可自选字段并重命名)
return select FormatDateTime("YYYY-MM-DD HH:NN:SS.ZZZ", ['date']) as '时间',
              ['orderno'] as '订单号', chr(['kind']) as '订单类别',
              chr(['fcode']) as '买卖方向', ['price'] as '委托价格', ['volume'] as '委托数量'
       from tradetable datekey 20260205T to 20260205T + 18/24 of "SH600000.c" end;
```

> 时间上界 `+18/24` = 当日 18:00。`datekey 起 to 止` 的止点若不加小时数, 只到当日 00:00, 会取空。
>
> `chr()` 用于把订单类别/买卖方向的 ASCII 码还原成字符 —— 天软把 `'A'`/`'D'`/`'B'`/`'S'`
> 自动转成了 65/68/66/83。

## 2. 周期常量

`TradeDetails2` 的第三参数, 也是 `setsysparam(pn_cycle(), ...)` 的取值:

| 类别 | 常量 |
|---|---|
| 交易明细 | `0` |
| 秒线 | `cy_1s()` `cy_2s()` `cy_3s()` `cy_4s()` `cy_5s()` `cy_6s()` `cy_10s()` `cy_12s()` `cy_15s()` `cy_20s()` `cy_30s()` |
| 分钟线 | `cy_1m()` `cy_2m()` `cy_3m()` `cy_5m()` `cy_10m()` `cy_15m()` `cy_30m()` `cy_60m()` `cy_120m()` |

## 3. 取数函数签名

```
TradeDetails2(BegT:Date, EndT:Date, ReturnType:String, FutureTradeType:Bool): Real
GetOrderBookData(BegT:Date, EndT:Date): Real
GetTickByTickData(BegT:Date, EndT:Date): Real
GetTop50AtBestPrice(BegT:Date, EndT:Date, BorS:Integer): Real     // 0=全部 1=最优买 2=最优卖
```

历史 N 日: `Nday(N, 字段名, 值, ...)`, 配合 `SetSysParam(pn_date(), 基准日)` 往前取。

## 4. 数据字段

### 逐笔委托 (`.c`)

| 字段 | 含义 |
|---|---|
| `date` | 委托时间 |
| `orderno` | 订单序号 |
| `kind` | 订单类别。上交所 `A`=新增 / `D`=删除(撤单); 深交所 `1`=市价 / `2`=限价 / `U`=本方最优 / `D`=删除(撤单) |
| `fcode` | 买卖方向 `B` / `S` |
| `price` | 委托价格 |
| `volume` | 委托数量 |

> **两所语义差异 (重要)**: 上交所在连续竞价阶段, 委托数量是"订单**即时成交后的剩余**委托量",
> 且下单即全部成交的订单**不发布委托信息**; 深交所每笔都是**原始委托**。
> 做跨市场对比时这条会造成系统性偏差。期货与指数无逐笔委托数据。

### 逐笔成交 (`.t`)

`date` 成交时间 · `index` 订单序号 · `bsflag` 买卖标识 (`B`=主买 / `S`=主卖 / `N`=未知(集合竞价)) ·
`tradetype` (`T`=成交) · `askno` 卖方订单号 · `bidno` 买方订单号 · `price` · `volume` · `amount`

> `askno`/`bidno` 可与逐笔委托的 `orderno` 关联 —— **这是自建订单全生命周期的钥匙**
> (下单 → 部分成交 → 撤单)。期货与指数无逐笔成交数据。

### 最优价前 50 笔 (`.o2`)

`date` · `side` 买卖方向 · `price` 委托价格 · `vol` 委托数量 · `ordercount` 委托笔数 ·
`items` 最优价笔数 · `volumes` **最优价队列 (50 元素一维数组)**

> 最优价数量 = `sum(最优价队列)`。

### L2 快照

73 字段 (股票/ETF) — 10 档买卖价量 (`buy1`–`buy10` / `sale1`–`sale10` / `bc1`–`bc10` / `sc1`–`sc10`)、
委比 `wb`、量比 `lb`、买卖标识 `zmm`、主买主卖量额 (`buy_vol` / `buy_amount` / `sale_vol` / `sale_amount`)、
委买委卖 (`w_buy` / `w_sale`), 以及 `sectional_*` 系列 (时点当日累计值)。

## 5. 覆盖与更新

- **起始**: 2014-01-02 (中金所同; 上期所/郑商所/大商所/广期所 2025-10-28 起, 仅快照+高频)
- **交易所**: 上交所、深交所、中金所、上期所、郑商所、大商所、广期所、能源中心
- **证券**: A股、B股、ETF/LOF、期货、指数
- **更新时点**: **每日盘后 22:00**, 一般 **T+1 日可提取 T 日行情** ← 定时任务按此排

| 品种 | 快照 | 逐笔委托 | 逐笔成交 | 最优价50 | 高频行情 |
|---|:-:|:-:|:-:|:-:|:-:|
| A股 / B股 / ETF·LOF | ● | ● | ● | ● | ● |
| 指数 | ● | | | | ● |
| 期货 | ● | | | | ● |
