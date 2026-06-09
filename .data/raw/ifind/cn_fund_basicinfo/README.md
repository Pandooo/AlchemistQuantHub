---
matrix_schema:
  symbol_col: thscode
  form: OV
  field_roles:
    symbol: thscode
---

# cn_fund_basicinfo — iFinD 公募基金基本信息

> 导航: [[raw/ifind/README|← 同花顺]] · [[raw/ifind/FIELD_INDEX|字段索引]]

| 项目 | 说明 |
|------|------|
| 来源 | 同花顺 iFinD THS_BD (basic_data_service) |
| 范围 | 全量公募基金，~24,631 只 |
| 类型 | 快照型 (OV)，全量覆盖 |
| 更新 | `python -m data_pipeline.sources.ifind.cn_fund.cli run --force` |

## 字段说明

| 列名 | iFinD 指标 | 说明 |
|------|-----------|------|
| thscode | — | 基金代码 (如 000001.OF) |
| fund_short_name | ths_fund_short_name_fund | 基金简称 |
| fund_full_name | ths_fund_full_name_fund | 基金全称 |
| fund_code | ths_fund_code_fund | 基金代码 (数字部分) |
| establishment_date | ths_fund_establishment_date_fund | 基金成立日 (YYYYMMDD) |
| expiry_date | ths_fund_expiry_date_fund | 基金到期日 (多数为空) |
| supervisor | ths_fund_supervisor_fund | 基金管理人 |
| mandator | ths_fund_mandator_fund | 基金托管人 |
| invest_type_first | ths_invest_type_first_classi_fund | 投资类型(一级) |
| invest_type_second | ths_invest_type_second_classi_fund | 投资类型(二级) |
| invest_type_third | ths_tzlxsjfl_fund | 投资类型(三级) |
| is_original | ths_is_original_fund_fund | 是否初始基金 (是/否) |
| is_index | ths_isindexfund_fund | 是否指数基金 (是/否) |
| is_grylj | ths_is_grylj_fund | 是否个人养老金基金 (是/否) |
| invest_area | ths_invest_area_fund | 投资区域 (仅QDII) |
| original_code | ths_fund_original_code_fund | 基金初始代码 |
| perf_benchmark | ths_perf_comparative_benchmark_fund | 业绩比较基准 |

## 已知限制

- [matrix-build 注意 2026-05-29] 本数据集为静态/当前快照或冻结快照。可转 OV/字典 matrix，但不得作为历史回测中的历史状态、历史归属或历史资格直接回填；需要历史状态时应寻找事件/区间源或重新按历史日期拉取。
(暂无)
