---
matrix_schema:
  symbol_col: wind_code
  form: OV
  field_roles:
    symbol: wind_code
---

# cn_fund_basicinfo — 公募基金基本信息

> 导航: [[raw/wind/README|← Wind]] · [[raw/wind/FIELD_INDEX|字段索引]]
> 下游 matrix: [[matrix/wind_cn_fund_stock_portfolio_ootv_long|Wind 持仓长表]] · [[matrix/wind_cn_eq_industry_fund_portfolio_quarterly_t_leading_score|TEAM Wind T 行业因子]]

## 概述

- **来源**: Wind 金融终端 Oracle 落地库, 表 `ChinaMutualFundDescription`
- **内容**: 公募基金基本资料、基金类型、投资风格、设立/到期/退市日期、指数基金标记、初始份额标记等
- **主键**: `wind_code`
- **文件**: `.data/raw/wind/cn_fund_basicinfo/all.parquet`
- **覆盖**: 31,740 行, 31,740 个基金 Wind 代码, 79 列
- **TEAM 用途**: 严格复现公募主动权益基金池, 具体筛选逻辑由 TEAM SPEC/策略代码声明

## 关键字段

| 列名 | Wind 字段 | 类型 | 说明 |
|------|----------|------|------|
| wind_code | F_INFO_WINDCODE | string | 基金 Wind 代码 |
| f_info_fullname | F_INFO_FULLNAME | string | 基金全称 |
| f_info_name | F_INFO_NAME | string | 基金简称 |
| f_info_firstinvesttype | F_INFO_FIRSTINVESTTYPE | string | 一级投资类型, 如股票型/混合型/债券型 |
| f_info_firstinveststyle | F_INFO_FIRSTINVESTSTYLE | string | 一级投资风格, 如灵活配置型/偏股混合型等 |
| f_info_type | F_INFO_TYPE | string | 基金组织/开放封闭类型 |
| f_info_isinitial | F_INFO_ISINITIAL | int64 | Wind 初始份额标记, 可用于重复份额治理 |
| is_indexfund | IS_INDEXFUND | int64 | 是否指数基金 |
| f_info_setupdate | F_INFO_SETUPDATE | string | 设立日期 |
| f_info_maturitydate | F_INFO_MATURITYDATE | string | 到期日期 |
| f_info_delistdate | F_INFO_DELISTDATE | string | 退市日期 |
| f_info_status | F_INFO_STATUS | int64 | 基金状态编码 |

## 使用限制

- 本表是当前快照, 基金类型/风格迁移无法还原历史版本；若策略需要历史类型, 必须另找变更表或在 ALIGN 中标注限制。
- `f_info_isinitial` 是重复份额治理候选字段, 不能脱离策略 SPEC 直接解释为发起式基金剔除。
- 主动权益基金池的业务筛选不能写入基础 raw-state matrix；应由 TEAM 构建脚本或策略消费端显式实现。

