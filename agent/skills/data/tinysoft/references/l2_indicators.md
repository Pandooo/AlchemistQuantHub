# 天软 Level-2 指标字典

> 来源: `2026-04-22-深圳天软科技-Level2指标-接口说明.pdf` (51 页) +
> `2026-07-06-...沪深Level2行情数据.pdf` §3.8。本文件是提炼后的机读版, 日常查这里即可。
> 上游: [[tinysoft/SKILL.md|/auto-data:tinysoft]]

所有指标函数都**依赖系统参数** (证券代码 / 时间 / 周期 / 复权), 调用前必须先设:

```
SetSysParam(pn_stock(), "SZ000002");
setsysparam(pn_cycle(), cy_1m());
SetSysParam(pn_date(), strtodatetime("2026-3-25 14:00:00"));
return BuyOrderCancellVol();
```

---

## 1. 撤单指标 ★

**撤单率的分子和分母天软都直接给**, 无需自己配对逐笔委托:

| 函数 | 含义 |
|---|---|
| `TotalCancellVol()` | 撤单总量 |
| `BuyOrderCancellVol()` | 买撤单量 |
| `SellOrderCancellVol()` | 卖撤单量 |
| `BuyOrderCancellNum()` | 买撤单笔数 |
| `SellOrderCancellNum()` | 卖撤单笔数 |
| `TotalBidVol()` | **委买总量** ← 撤单率分母 |
| `TotalAskVol()` | **委卖总量** ← 撤单率分母 |
| `BidAskRatio()` | 委比 |

返回的都是"指定时间点**累计**"值。

### 通用逐笔委托指标 `GetOrderBookData_Cache`

比上面的独立函数更灵活 —— 可直接返回**占比**, 一步得到撤单率:

```
GetOrderBookData_Cache(截止时点, 字段名, 统计类型, 订单类别, 买卖方向, 返回类型)
```

| 参数 | 取值 |
|---|---|
| 统计类型 | `0`=当日累计 · `1`=周期累计 · `2`=最新值 |
| 订单类别 | 上交所 `A`=新增 / `D`=删除(**撤单**); 深交所 `1`=市价 / `2`=限价 / `U`=本方最优 / `D`=删除(**撤单**) |
| 买卖方向 | `B` / `S` |
| 返回类型 | `0`=值 · **`1`=占比(%)** · `2`=笔数 · `5`=委买/卖总量 · `6`=委比 |

范例 — 当日累计买撤单量:

```
GetOrderBookData_Cache(EndT, "委托数量", 0, "D", "B", 0)
```

把最后一位换成 `1` 即得**买撤单量占比**。

> ⚠ 订单类别的取值**两个交易所不同**: 上交所用 `A`/`D`, 深交所用 `1`/`2`/`U`/`D`。
> 撤单在两所都是 `D`, 但如果要区分"限价单撤单"就必须分市场写。

---

## 2. 主动成交与大中小单

| 函数 | 含义 |
|---|---|
| `ActiveBuyVol()` / `ActiveSellVol()` | 主买 / 主卖成交量 |
| `ActiveBuyAmount()` / `ActiveSellAmount()` | 主买 / 主卖成交金额 |
| `SectionalInitialtiveBuyVol_L2()` 等 | 当天截止累计主买/主卖量与金额 |
| `largeOrderVol_L2` / `Count` / `Amount` | 大单成交量 / 笔数 / 金额 |
| `MediumOrder*_L2` / `SmallOrder*_L2` | 中单 / 小单同上 |
| `LargeOrderVolRatio_L2` 等 | 大中小单成交量与金额**占比(%)** |
| `LargeOrderNetFlow` / `Medium` / `Small` | 大中小单净流入 |
| `LargeBuyAmount` / `LargeSellAmount` 等 | 大中小单主买 / 主卖成交金额 |
| `LargeOFI` / `MediumOFI` / `SmallOFI` | **大 / 中 / 小单订单流不平衡** |

大中小单阈值可自定义, 见 `GetOrderFlowBySize_Cache(截止时点, 阈值串, 阈值类型, 大小单标识, ...)`,
阈值串形如 `"10000;25000"`, 阈值类型 `0`=成交金额 / `1`=成交量。

---

## 3. 盘口与均价

| 函数 | 含义 |
|---|---|
| `Buy1()`…`Buy10()` / `Sale1()`…`Sale10()` | 买 1–10 价 / 卖 1–10 价 |
| `Buyvol1()`…`Buyvol10()` / `Salevol1()`…`Salevol10()` | 买 1–10 量 / 卖 1–10 量 |
| `stockPjCj_L2()` | 平均成交 |
| `RD_Submit_BAAvgPrice(0\|1, 10\|5, 3)` | 加权平均委买(0)/委卖(1)价格, 10 档或 5 档 |

---

## 4. 批量取数性能纪律 (必须遵守)

天软文档 §4 明确要求。跑全市场时不照做会吃爆内存:

```
setsysparam("LV2TradeDataIsCache", 1);      // ① 开缓存, 同一票同一天多时点复用中间结果
for 每只票:
    setsysparam(pn_stock(), 代码);
    ... 取指标 ...
    SetTickCacheNil();                       // ② 每票算完立即释放
```

缓存键的构成 (知道这个才明白为什么按"票+日"释放):

| 函数 | 缓存键 |
|---|---|
| `TradeDetails2_Cache` | `"LV2_TradeDetails2"` + 证券代码 + 日期 + 周期 |
| `GetTickDataByDirection_Cache` | `"LV2_GetTickDataByDirection"` + 证券代码 + 日期 |
| `GetOrderFlowBySize_Cache` | `"LV2_GetOrderFlowBySize"` + 代码 + 日期 + 阈值范围 + 阈值类型 + 大中小单标识 |
| `GetOrderBookData_Cache` | `"LV2_GetOrderBookData"` + 证券代码 + 日期 |

缓存里存的是**逐笔明细**, 单票单日就可能上百万行 —— 这是必须逐票释放的原因。

`tinysoft_client.py` 的 `symbol_scope()` 上下文管理器已强制这一点, 走它就不会漏。

---

## 5. 批量多日取数范例 (官方 §4)

```
stocks := array("SZ000002","SH600000");
EndT := 20260320T;
setsysparam(pn_cycle(), cy_1m());
setsysparam(pn_date(), EndT + 0.99);
days := markettradedays(EndT, EndT + 0.99);
setsysparam("LV2TradeDataIsCache", 1);          // 开缓存
r := array();
for i := 0 to length(stocks)-1 do
begin
    id := stocks[i];
    setsysparam(pn_stock(), id);
    t := Nday(days, "代码", ID, "时间", datetimetostr(sp_time()),
              "主买成交量", ActiveBuyVol(), "主卖成交量", ActiveSellVol(),
              "大单成交量", largeOrderVol_L2(25000,0),
              "买撤单量", BuyOrderCancellVol(), "卖撤单量", SellOrderCancellVol());
    SetTickCacheNil();                           // 释放
    r &= t;
end
return r;
```

`Nday(天数, 字段名, 值, ...)` 是批量取多日多字段的标准写法。
