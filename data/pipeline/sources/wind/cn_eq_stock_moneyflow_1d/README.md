# Wind cn_eq_stock_moneyflow_1d — A股资金流向

## 数据定位

**来源**: Wind AShareMoneyFlow (A股资金流向)
**定位**: multidim_timing dim2 `inst_full_ratio` 因子口径 C 对比实验数据源
**SPEC 引用**: multidim_timing r7 dim2 Checkpoint -1 口径 C 补齐需求

## 缓存路径

```
.cache/wind/cn_eq_stock_moneyflow_1d/{year}.parquet
```

按 `trade_dt` 年度分区, wind_export.py 已分年导出, structurer 直接归档。

## 字段字典

### 主键字段

| 列名 (parquet) | Wind 原始字段 | 类型 | 说明 |
|---------------|--------------|------|------|
| wind_code | S_INFO_WINDCODE | string | Wind 代码 (600519.SH) |
| trade_dt | TRADE_DT | datetime64 | 交易日 (YYYYMMDD → datetime) |

### 基础买卖金额 (万元) — 口径 A/B 使用

| 列名 | Wind 字段 | 说明 |
|------|----------|------|
| buy_value_exlarge_order | BUY_VALUE_EXLARGE_ORDER | 超大单买入金额 (机构, >100万/笔) |
| sell_value_exlarge_order | SELL_VALUE_EXLARGE_ORDER | 超大单卖出金额 |
| buy_value_large_order | BUY_VALUE_LARGE_ORDER | 大单买入金额 (大户, 20-100万/笔) |
| sell_value_large_order | SELL_VALUE_LARGE_ORDER | 大单卖出金额 |
| buy_value_med_order | BUY_VALUE_MED_ORDER | 中单买入金额 (4-20万/笔) |
| sell_value_med_order | SELL_VALUE_MED_ORDER | 中单卖出金额 |
| buy_value_small_order | BUY_VALUE_SMALL_ORDER | 小单买入金额 (<4万/笔) |
| sell_value_small_order | SELL_VALUE_SMALL_ORDER | 小单卖出金额 |

### 主动买卖金额 (万元) — 口径 C 核心字段

| 列名 | Wind 字段 | 有值率 | 说明 |
|------|----------|--------|------|
| buy_value_exlarge_order_act | BUY_VALUE_EXLARGE_ORDER_ACT | ~95% | 机构买入金额 (仅主动) |
| sell_value_exlarge_order_act | SELL_VALUE_EXLARGE_ORDER_ACT | ~95% | 机构卖出金额 (仅主动) |
| buy_value_large_order_act | BUY_VALUE_LARGE_ORDER_ACT | ~95% | 大户买入金额 (仅主动) |
| sell_value_large_order_act | SELL_VALUE_LARGE_ORDER_ACT | ~95% | 大户卖出金额 (仅主动) |
| buy_value_med_order_act | BUY_VALUE_MED_ORDER_ACT | ~95% | 中户买入金额 (仅主动) |
| sell_value_med_order_act | SELL_VALUE_MED_ORDER_ACT | ~95% | 中户卖出金额 (仅主动) |
| buy_value_small_order_act | BUY_VALUE_SMALL_ORDER_ACT | ~95% | 散户买入金额 (仅主动) |
| sell_value_small_order_act | SELL_VALUE_SMALL_ORDER_ACT | ~95% | 散户卖出金额 (仅主动) |

### 主动买卖成交量 (万股) — 注意单位

| 列名 | Wind 字段 | 有值率 | 说明 |
|------|----------|--------|------|
| buy_volume_exlarge_order_act | BUY_VOLUME_EXLARGE_ORDER_ACT | ~95% | 机构买入总量 (仅主动, **万股**) |
| sell_volume_exlarge_order_act | SELL_VOLUME_EXLARGE_ORDER_ACT | ~95% | 机构卖出总量 (仅主动, **万股**) |
| buy_volume_large_order_act | BUY_VOLUME_LARGE_ORDER_ACT | ~95% | 大户买入总量 (仅主动, **万股**) |
| sell_volume_large_order_act | SELL_VOLUME_LARGE_ORDER_ACT | ~95% | 大户卖出总量 (仅主动, **万股**) |
| buy_volume_med_order_act | BUY_VOLUME_MED_ORDER_ACT | ~95% | 中户买入总量 (仅主动, **万股**) |
| sell_volume_med_order_act | SELL_VOLUME_MED_ORDER_ACT | ~95% | 中户卖出总量 (仅主动, **万股**) |
| buy_volume_small_order_act | BUY_VOLUME_SMALL_ORDER_ACT | ~95% | 散户买入总量 (仅主动, **万股**) |
| sell_volume_small_order_act | SELL_VOLUME_SMALL_ORDER_ACT | ~95% | 散户卖出总量 (仅主动, **万股**) |

### 基础成交量 (手) — 注意单位与 *_ACT 不同

| 列名 | Wind 字段 | 说明 |
|------|----------|------|
| buy_volume_exlarge_order | BUY_VOLUME_EXLARGE_ORDER | 超大单买入总量 (**手**) |
| sell_volume_exlarge_order | SELL_VOLUME_EXLARGE_ORDER | 超大单卖出总量 (**手**) |
| buy_volume_large_order | BUY_VOLUME_LARGE_ORDER | 大单买入总量 (**手**) |
| sell_volume_large_order | SELL_VOLUME_LARGE_ORDER | 大单卖出总量 (**手**) |
| buy_volume_med_order | BUY_VOLUME_MED_ORDER | 中单买入总量 (**手**) |
| sell_volume_med_order | SELL_VOLUME_MED_ORDER | 中单卖出总量 (**手**) |
| buy_volume_small_order | BUY_VOLUME_SMALL_ORDER | 小单买入总量 (**手**) |
| sell_volume_small_order | SELL_VOLUME_SMALL_ORDER | 小单卖出总量 (**手**) |

### 单笔数量

| 列名 | 说明 |
|------|------|
| trades_count | 成交笔数 (笔) |
| buy_trades_exlarge_order | 买入超大单单数 |
| sell_trades_exlarge_order | 卖出超大单单数 |
| buy_trades_large_order | 买入大单单数 |
| sell_trades_large_order | 卖出大单单数 |
| buy_trades_med_order | 买入中单单数 |
| sell_trades_med_order | 卖出中单单数 |
| buy_trades_small_order | 买入小单单数 |
| sell_trades_small_order | 卖出小单单数 |

### 量差与金额差 (含主动/仅主动)

| 列名 | 说明 |
|------|------|
| volume_diff_small_trader | 散户量差 (含主动被动, 手) |
| volume_diff_small_trader_act | 散户量差 (仅主动, 手) |
| volume_diff_med_trader | 中户量差 (含主动被动) |
| volume_diff_med_trader_act | 中户量差 (仅主动) |
| volume_diff_large_trader | 大户量差 (含主动被动) |
| volume_diff_large_trader_act | 大户量差 (仅主动) |
| volume_diff_institute | 机构量差 (含主动被动) |
| volume_diff_institute_act | 机构量差 (仅主动) |
| value_diff_small_trader | 散户金额差 (含主动被动, 万元) |
| value_diff_small_trader_act | 散户金额差 (仅主动) |
| value_diff_med_trader | 中户金额差 (含主动被动) |
| value_diff_med_trader_act | 中户金额差 (仅主动) |
| value_diff_large_trader | 大户金额差 (含主动被动) |
| value_diff_large_trader_act | 大户金额差 (仅主动) |
| value_diff_institute | 机构金额差 (含主动被动) |
| value_diff_institute_act | 机构金额差 (仅主动) |

### 净流入汇总 (仅主动口径)

| 列名 | 说明 |
|------|------|
| s_mfd_inflowvolume | 净流入量 (手, 全市场主动) |
| s_mfd_inflow | 净流入金额 (万元, 全市场主动) |
| s_mfd_inflowvolume_large_order | 大单净流入量 (手, 主力=超大+大单) |
| s_mfd_inflow_large_order | 大单净流入金额 (万元, 主力) |
| s_mfd_inflow_open | 开盘资金流入金额 (万元, 10点前, 仅主动) |
| s_mfd_inflow_close | 尾盘资金流入金额 (万元, 14:30后, 仅主动) |
| net_inflow_rate_volume | 净流入率 (量, %) |
| net_inflow_rate_value | 净流入率 (金额) |
| moneyflow_pct_volume | 资金流向占比 (量, %) |
| moneyflow_pct_value | 资金流向占比 (金额) |

**已剔除字段** (wind_export.py 的 WIND_DROP_COLS):
- `OBJECT_ID` — Wind 内部物理主键
- `OPDATE` — 写入时间戳
- `OPMODE` — 操作模式标志
- `SEC_ID` — Wind 内部证券 ID

## 口径对比说明

| 口径 | 计算公式 | 数据来源 | 备注 |
|------|---------|---------|------|
| 口径 A (基础) | buy_value_exlarge + buy_value_large | gild cn_eq_stock_capflow_1d | 含主动+被动 |
| 口径 B (基础Wind) | buy_value_exlarge_order + buy_value_large_order | 本表 (无ACT) | 含主动+被动 |
| 口径 C (主动Wind) | buy_value_exlarge_order_act + buy_value_large_order_act | **本表 (ACT字段)** | 仅主动委买 |

口径 C 的 `inst_full_ratio` = (buy_value_exlarge_order_act + buy_value_large_order_act) / total_amount

## 单位陷阱

**WARNING**: `*_volume_*_order_act` (量字段主动版) 单位为**万股**, 而非手。
Wind 字典第 91-98 条明确标注单位为"万股"。
- 基础量字段 `*_volume_*_order` 单位为手 (1手=100股)
- 主动量字段 `*_volume_*_order_act` 单位为万股

换算: 1万股 = 100手。下游对比时须统一单位。

## 覆盖范围

- 历史长度: 15+ 年 (Wind 字典标注)
- 有值率约 95% (主动字段), 早期年份可能全空
- 预计数据量: ~120万行/年 (Wind 标注 124.82万/年)
- 拉取范围建议: 2005~2026 (覆盖回测起始年 2009-12-31)

## SQL

源端 SELECT 语句定义在 `scripts/wind_export.py` 的 `_sql_stock_moneyflow()` 函数,
覆盖以上字段字典中所有列, 按 `TRADE_DT` 年度过滤. 字段完整清单见 `FIELD_INDEX.md`.

## 搬运命令

```bash
# 远端 (Wind Oracle 环境): 按年导出
python3 wind_export.py --only stock_moneyflow_1d --year-start 2005 --year-end 2026

# 本地: 导入 (将收到的分片放在同一目录)
.venv/bin/python3 skills/wind/scripts/wind_import.py /path/to/received/

# 本地: structurer 批量后处理 (目录模式)
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_stock_moneyflow_1d.cli run-all \
    --src-dir .cache/wind/cn_eq_stock_moneyflow_1d/

# 本地: 查看分区状态
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_stock_moneyflow_1d.cli status

# 本地: recognizer 诊断 (搬运后先运行)
.venv/bin/python3 -m data_pipeline.sources.wind.cn_eq_stock_moneyflow_1d.cli recognize \
    .cache/wind/cn_eq_stock_moneyflow_1d/2025.parquet
```

## 已知限制

- **委买/委卖总量**: `tot_volume_bid` / `tot_volume_ask` 有值率 0% (Wind 字典标注), 全空列, 导出时已排除
- **早期年份 *_ACT 空值**: Wind 字典标注有值率约 95%, 2005-2008 年的 *_ACT 字段可能全为空
  (Level-2 高频数据覆盖受历史数据可用性限制)
- **主动量字段单位**: *_ACT 量字段 (buy/sell_volume_*_order_act) 单位为万股, 与基础量字段 (手) 不同
