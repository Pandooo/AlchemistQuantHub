# cn_eq_stock_toplist_1d — 全市场股票龙虎榜营业部明细 (v2.3 合并数据集)

## 概述

SPEC v2.3 重命名后的统一龙虎榜数据集。从两批远端 import 的原始 parquet **本地合并**产出（不直接查 Oracle）：

| 聚源表 | tid | 范围 | board 值 |
|-------|----|------|---------|
| `LC_7PercentChange` | 337 | 1997至今, 主板/创业板/北交所 | `main` |
| `LC_STIBOpTradInfo` LEFT JOIN `LC_STIBOpTradInfoAtta` | 2468 / 2469 | 2019至今, 科创板 688xxx | `stib` |

- **缓存路径**: `.cache/gild/cn_eq_stock_toplist_1d/{year}.parquet`
- **主键**: (board, secu_code, trading_day, serial_num, stat_type)
- **分区**: 按年

## 合并流程

v2.3 已不再持久化上游目录, 重建合并表时需显式传入两批 import 后的临时目录:

```bash
# 1. 远端导出 (聚源环境, 分别两次)
python3 gild_export.py --only toplist_1d --year-start 1997        # 主板 LC_7PercentChange
python3 gild_export.py --only stib_toplist_1d --year-start 2019   # 科创 LC_STIBOpTradInfo

# 2. 本地 import 到两个临时目录 (举例)
.venv/bin/python3 skills/gild/scripts/gild_import.py --dest /tmp/toplist_main  /path/to/main_received/
.venv/bin/python3 skills/gild/scripts/gild_import.py --dest /tmp/toplist_stib  /path/to/stib_received/

# 3. 合并 → 写入 .cache/gild/cn_eq_stock_toplist_1d/
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli merge \
    --main-src /tmp/toplist_main --stib-src /tmp/toplist_stib

# 状态 / 校验 (不需要传源)
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli status
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_toplist_1d.cli validate
```

## board 列说明

| board | 含义 | 触发条件 LB |
|-------|------|------------|
| `main` | 主板/创业板/北交所 | LB=1346, DM=316+ |
| `stib` | 科创板 (688xxx) | LB=1099, DM=216-229 |

**注意**: `abnormal_type` 字段跨 board 不可直接比较，解读时必须先按 board 路由到对应常量表。

## 字段 null 规则

### stib 行为 null 的字段 (科创板附表无对应)
- `investor_type`, `investor_type_name`
- `type_code` (完整异动类型码)
- `accu_buy_sum`, `accu_sale_sum` (累计买卖)
- `turnover_prop`, `total_buy_sale_sum`
- `change_pct`, `change_pct_offset`, `fluctuating_amplitude`
- `turnover_rate`, `buying_ratio`, `selling_ratio`

### main 行为 null 的字段 (主板表无对应)
- `abnormal_type_des` (科创板专有文字描述)
- `abnormal_value` (异动触发值)
- `net_buy_sum`, `total_buy_sum`, `total_sale_sum` (科创板主表汇总级字段)

## 下游用途 (multidim_timing dim2)

| 因子 | 字段依赖 | board 限制 |
|------|---------|------------|
| `jg_buy_ratio` | investor_type=4 的 buy_sum | main only (stib 无 investor_type) |
| `wz_net_inflow_ratio` | 游资营业部 buy_sum / sale_sum | main+stib (按 sales_dept_name fuzzy match 游资清单) |
| `wz_trade_ratio` | 游资营业部 buy_sum + sale_sum | main+stib |
| `wz_buy_ratio` | 游资营业部 buy_sum | main+stib |
| `yz_net_inflow_ratio` | 主力 (bo_code 匹配) 净流入 | main+stib |

**skipna 说明**: `investor_type` 在 stib 行为 null，因子计算时需 `.dropna()` 或 `.fillna()` 明确处理。

## 字段详情

见 `FIELD_INDEX.md`
