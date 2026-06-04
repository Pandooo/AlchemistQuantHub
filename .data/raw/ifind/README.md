---
matrix_schema:
  ann_date_col: tradingday
  biz_date_col: tradingday
  symbol_col: thscode
  form: OTV
  field_roles:
    ann_date: tradingday
    biz_date: tradingday
    symbol: thscode
---

# 同花顺 iFinD 数据源

> 导航: [[MOC|← 数据总览]] · [[raw/ifind/FIELD_INDEX|字段索引]]

同花顺 iFinD HTTP API — **在多源矩阵中作为 RiceQuant/GILD/Wind 的兜底**，主要承担两类职责：

1. **EDB 宏观经济指标** (49 万+ 指标, 非 RiceQuant 常规覆盖或需要树形探索的宏观指标走 iFinD)
2. **RiceQuant/GILD/Wind 都缺的 A 股/基金/指数快照型基础信息** (thscode 口径)

## 选源定位 (⭐ 核心)

项目的数据源优先级: **RiceQuant 主 → GILD 指数成分/权重主 → Wind 字段映射/一致预期参考 → iFinD 宏观与缺口兜底**。

| 维度 | RiceQuant | GILD | Wind | iFinD |
|------|------|------|------|-------|
| A 股行情/估值/财务 | ✅ 默认主源 | 存量审计参考 | 字段映射参考 | ❌ 月/周额度限制, 不适合 |
| 指数成分/权重历史 | 可用 | ✅ 默认主事实源 | — | 兜底 |
| 宏观经济 (利率/汇率/PMI/LPR/进出口/货币供应等) | 部分可用 | 不作为默认主源 | — | ✅ **iFinD 主力** |
| 卖方一致预期 | 可探索 | — | ✅ 字段参考 | — |
| 基础信息 (带 thscode) | 需转码 | 需转码 | ✅ thscode 原生 |

### 什么时候应该用 ifind?

1. **宏观指标 (除 GDP/CPI/PPI 外的所有指标)** — `edb_tree/` + `edb_data/`
   - 典型场景: 中债 10Y 国债收益率、LPR、美元兑人民币汇率、SHIBOR、PMI、社融、M2、出口、PPI 分行业等
   - 路由: 查 `edb_tree/` JSON → 找到指标代码 → 走 `edb_data/{根分类}.parquet`
2. **需要 thscode 原生标识的基础信息** — `cn_eq_stock_basicinfo`, `cn_fund_basicinfo`
   - 场景: 跨源 JOIN 研究 (如 ifind 研报评级 + RiceQuant 财务), thscode 和 wind_code 格式相同, 免去代码转换
3. **RiceQuant/Wind 都缺的 A 股基础字段** — 如 GICS 细分行业、ESG 评级等 (部分待扩展)

### 什么时候禁止用 ifind?

1. **高频日频数据 (行情/估值)** — iFinD 有月/周 BasicDataStat 额度限制, 批量拉取会迅速触达上限
   → 用 RiceQuant `cn_cs_quote_1d` + `cn_cs_factor_valuation_1d`
2. **财务报表做策略** — 优先用 RiceQuant 财务三表或财务因子 matrix；`ifind_cn_eq_stock_fininfo` 仅作实验性兜底
3. **商品/基本面时序** — 大宗商品现货走 mysteel, 不用 iFinD

## 接入方式

- **类型**: HTTP API (THS_DS / THS_EDB 等接口，需额度)
- **管线**: `data_pipeline/sources/ifind/` 下 pipeline 拉取
- **额度限制**: 月/周双层额度，THS_DS 消耗 BasicDataStat，大指标集需 chunk 模式
- **Skill**: `/auto-data:ifind`

## 数据集清单 (5 个到位)

| 数据集 | 说明 | 分区 | 状态 |
|--------|------|------|------|
| [[raw/ifind/cn_eq_stock_basicinfo/README|cn_eq_stock_basicinfo]] | A 股基础信息 (thscode 原生, 5,194 只) | snapshot | ✅ 已到位 |
| [[raw/ifind/cn_fund_basicinfo/README|cn_fund_basicinfo]] | 基金基础信息 (thscode 原生, 24,631 只) | snapshot | ✅ 已到位 |
| [[raw/ifind/edb_tree/README|edb_tree]] | EDB 指标分类树 (49 万+ 指标) | 根分类 JSON | ✅ 已到位 |
| [[raw/ifind/edb_data/README|edb_data]] | EDB 宏观时序数据 (按根分类, 全球宏观完成) | 根分类 parquet | ✅ 部分到位 (全球宏观 495K 指标完成; 行业经济 1/23 一级, 其余待额度恢复) |
| [cn_eq_index_valuation](cn_eq_index_valuation/) | 指数层日频 total_mv / float_mv (000985.CSI 中证全指) | 年度 | ⏳ 分年落盘中 (multidim_timing dim2 分母源) |

## 典型使用案例

```python
import pandas as pd
from pathlib import Path
import json

# ✅ 场景 1: 取中债 10Y 国债收益率 (用 ifind)
# 流程: 查 edb_tree → 用代码查 edb_data
tree_fp = Path(".cache/ifind/edb_tree/global_macro.json")
tree = json.loads(tree_fp.read_text())
# 找到 M002839975 = 中债国债10Y
yc = pd.read_parquet(".cache/ifind/edb_data/global_macro.parquet")
y10 = yc[yc["code"] == "M002839975"].sort_values("date")

# ✅ 场景 2: 取 LPR (用 ifind, gild 无)
lpr = yc[yc["code"].str.startswith("M00279")]

# ✅ 场景 3: thscode ↔ wind_code 免转换做跨源 JOIN (用 ifind basicinfo 做锚)
basic = pd.read_parquet(".cache/ifind/cn_eq_stock_basicinfo/all.parquet")
# thscode 格式即 600519.SH, 与 wind_code / tushare ts_code 格式一致

# ❌ 反例 1: 取 A 股日线行情 (不要用 ifind)
# 错: iFinD THS_DS 额度消耗快; 5000 股×250 天 = 125 万行, 远超日额度
# 对: .data/raw/ricequant/cn_cs_quote_1d/2024.parquet

# ❌ 反例 2: 取 GDP 时默认回到 GILD
# 对: 先查 iFinD EDB 或 RiceQuant 宏观可用性; GILD 宏观仅保留为存量审计参考
```

## 字段索引

详见 [[raw/ifind/FIELD_INDEX|FIELD_INDEX]]

## 约定

- **编码**: `thscode` (如 `600519.SH`), 与 `wind_code` / tushare `ts_code` 格式一致, 免转换
- **日期**: 字符串或 datetime，视接口而定
- **字段名**: 全小写英文 + 下划线
- **指标名**: 禁止猜测，必须通过 `explore_indicators.py` 或 `references/` 发现
