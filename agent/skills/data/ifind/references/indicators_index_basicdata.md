# 指数基础数据指标映射 (THS_BD)

> 来源: API 逐个探测验证
> 验证日期: 2026-04-01
> Pipeline: `data/pipeline/sources/ifind/cn_eq_index/`

## API 接口

- **端点**: POST `/basic_data_service`
- **请求格式**: `indipara` 数组格式
- **指标树根节点**: seq=660325, type=index

## 已验证指标 (7个)

| # | iFinD 指标名 | 列名 | 中文名 | 参数 |
|---|-------------|---------|--------|------|
| 1 | ths_index_short_name_index | index_name | 指数简称 | 无 |
| 2 | ths_index_code_index | index_code | 指数代码 | 无 |
| 3 | ths_index_full_name_index | fullname | 指数全称 | 无 |
| 4 | ths_index_base_period_index | base_period | 基期 | 无 |
| 5 | ths_index_base_point_index | base_point | 基点 | 无 |
| 6 | ths_index_category_index | category | 指数类别 | 无 |
| 7 | ths_publish_org_index | publisher | 发布机构 | 无 |

## 验证失败的指标名 (不存在或返回 -4210)

以下命名模式已测试但均不可用:
- `ths_index_base_date_index` / `ths_base_date_index` — 基日 (用 base_period 替代)
- `ths_index_publish_date_index` / `ths_index_release_date_index` — 发布日期
- `ths_index_publisher_index` — 发布机构 (用 `ths_publish_org_index` 替代)

## 港股+国证港股通指数 thscode 后缀约定 (2026-04-27 实测沉淀)

港股相关指数的 thscode 后缀**视发布机构而异**, 必须按机构选对后缀, 否则全部返回 `-4210`:

| 发布机构 | 系列示例 | 后缀 | 验证状态 |
|---------|---------|------|---------|
| 港交所 / 恒生指数公司 | HSI / HSTECH / HSTECHT / HSCI | `.HK` | ✅ 已验证 |
| 中证指数公司 (国证港股通系列) | 931722 / 931722HKD210 / 931722CNY100 | `.CSI` | ✅ 已验证 |

**国证港股通系列后缀编码**:
- 价格版: `.CSI` (无中间标识, 如 `931722.CSI`)
- 港币全收益: `.CSI` 中间带 `HKD210` (如 `931722HKD210.CSI`)
- 港币净收益: `.CSI` 中间带 `HKD220`
- 人民币 CPR (全收益): `.CSI` 中间带 `CNY100` 或 `CNY110`
- 美元: `.CSI` 中间带 `USD200` / `USD210`

**反模式**:
- ❌ 国证港股通系列试 `.HK` / `.SH` / `.SZ` / `.CNI` / `.CSI1` 全部 `-4210`
- ❌ 港交所/恒生系列试 `.CSI` 也是 `-4210`
- ❌ 全收益版用 R 后缀 (如 `HSCIR.HK`) 不可用, 必须用 T 后缀 (如 `HSTECHT.HK`)
- `ths_listing_exchange_index` / `ths_index_exchange_index` / `ths_exchange_index` — 上市交易所
- `ths_index_short_name_en_index` / `ths_en_short_name_index` — 英文简称
- `ths_index_component_num_index` / `ths_component_num_index` / `ths_index_cons_num_index` — 成分股数量
- `ths_index_weight_type_index` / `ths_index_weighting_method_index` — 加权方式
- `ths_market_type_index` / `ths_index_market_type_index` — 市场类型
- `ths_listed_status_index` / `ths_index_listed_status_index` — 上市状态
- `ths_index_currency_index` — 币种

## 指标命名规律

指数指标命名模式: `ths_{field}_index`（注意不是 `ths_index_{field}_index`）

已确认的不规则命名:
- `ths_publish_org_index` — 不含 "index_" 中缀
- `ths_index_base_period_index` — 用 period 而非 date

## 指数代码来源

iFinD 无直接获取全量指数列表的板块接口。采用本地缓存的 `cn_eq_index_basicinfo` 数据集作为代码来源（具体路径从 `data/pipeline/registry.yaml` 查询）。代码格式与 iFinD 兼容 (000001.SH, 399001.SZ, 930050.CSI)。

## 指数类别分布 (待补充)

运行 pipeline 后可通过 `cli.py status` 查看 category 字段分布。

---

## 港股指数代码后缀 (THS_HQ 行情)

> 验证日期: 2026-04-22，基于 hk_value_growth 策略基准数据拉取需求

港股指数在 iFinD `THS_HQ` 使用 **`.HK`** 后缀（**非 `.HI`**，后者会返回 -4210）:

| thscode | 中文名 | 类型 | 2020-07-27 close 参考值 |
|---------|--------|------|------------------------|
| HSI.HK | 恒生指数 | 价格版 | 24603.26 |
| HSTECH.HK | 恒生科技指数 | 价格版 | 6774.78 |
| **HSTECHT.HK** | **恒生科技全收益指数** | 全收益版 | **7280.19** |
| HSCI.HK | 恒生综合指数 | 价格版 | 3676.16 |

### 已测试失败的代码

- `HSTECH.HI` / `HSTECHT.HI` / `HSTECHR.HI` — 全部返回 -4210（后缀 .HI 不支持）
- `HSTECHR.HK` / `HSTECHTR.HK` — 返回 -4210
- `HSIR.HK` / `HSCIR.HK` — 返回 -4210（全收益版价格指数命名约定不一致）

### 全收益（TR）代码命名约定

iFinD 港股指数**全收益版**的命名约定不统一:
- 恒生科技: `HSTECHT.HK` = **Total Return**（T 结尾）
- 恒生指数: 全收益版代码待验证（`HSIR.HK` 失败）
- 恒生综指: 全收益版代码待验证（`HSCIR.HK` 失败）

**使用前必须微批量试取验证**，优先尝试带 `T` 后缀（Total Return），再尝试 `TR`/`TRI`/`NR`（Net Return）。

### THS_HQ 港股指数注意事项

- `time` 字段位于 `tables[0]['time']` 层级（**不在** `tables[0]['table']` 内）—与 THS_DS 返回结构不同
- 港股指数的 `volume`/`amount` 可能为 NaN（指数非实物交易）
- CPS=1 不复权（指数无复权概念）
- 已落地示例: `.data/raw/ifind/hk_eq_index_quote_1d/HSTECHT.parquet`（1410 日）
