---
matrix_schema:
  symbol_col: stock_code
  form: OV
  field_roles:
    symbol: stock_code
---

# cn_eq_stock_basicinfo — iFinD A股基本信息

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

| 项目 | 说明 |
|------|------|
| 来源 | 同花顺 iFinD THS_BD (basic_data_service) |
| 范围 | 沪深A股（不含北交所），~5,194 只 |
| 类型 | 快照型 (OV)，全量覆盖 |
| 更新 | `python -m data_pipeline.sources.ifind.cn_eq_stock.cli run --force` |

## 字段说明

| 列名 | iFinD 指标 | 说明 |
|------|-----------|------|
| thscode | — | 同花顺代码 (如 600519.SH) |
| stock_name | ths_stock_short_name_stock | 股票简称 |
| stock_code | ths_stock_code_stock | 股票代码 (纯数字) |
| ipo_date | ths_ipo_date_stock | 首发上市日期 (YYYYMMDD) |
| delist_date | ths_delist_date_stock | 摘牌日期 |
| exchange | ths_listing_exchange_stock | 上市交易所 |
| listed_sector | ths_listedsector_stock | 上市板块 (主板/创业板/科创板) |
| list_status | ths_listed_status_stock | 上市状态 (在市/ST/*ST/退市整理) |
| stock_varieties | ths_stock_varieties_stock | 股票种类 |
| province | ths_province_stock | 省份 |
| fullname | ths_corp_cn_name_stock | 公司中文全称 |
| enname | ths_en_short_name_stock | 英文简称 |
| corp_nature | ths_corp_nature_stock | 公司性质 |
| actual_controller | ths_actual_controller_stock | 实际控制人 |
| setup_date | ths_established_date_stock | 成立日期 (YYYYMMDD) |
| is_risk_warning | ths_is_risk_warning_board_stock | 是否风险警示板 |
| is_margin_trading | ths_is_mt_ss_underlying_stock | 是否融资融券标的 |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
- 行业分类 (申万/中信) 因账户权限不可用，需从 tushare `cn_eq_stock_basicinfo` 获取
- 不含北交所 (.BJ) 股票
