"""cn_eq_stock_toplist_1d Recognizer — 全市场股票龙虎榜营业部明细 (v2.3 合并数据集)。

== 数据集定位 ==
SPEC v2.3 重命名后的统一龙虎榜数据集，合并两个上游源:
  1. LC_7PercentChange (tid=337) — 主板/创业板/北交所, 1997 至今
  2. LC_STIBOpTradInfo (tid=2468) LEFT JOIN LC_STIBOpTradInfoAtta (tid=2469) — 科创板, 2019 至今

本数据集**不直接查 Oracle**, 由 structurer 从两批已 import 的上游 parquet 合并产出
(v2.3 已清理持久上游目录 cn_eq_toplist_1d / cn_eq_stib_toplist_1d, 重建时用
`cli merge --main-src/--stib-src` 显式指向临时 import 路径)。

== 上游 SQL 摘要 ==

主板 (LC_7PercentChange):
  SELECT sm.SecuCode, t.TradingDay, t.SerialNum, t.StatType, t.InvestorType, ...
  FROM LC_7PercentChange t JOIN SecuMain sm ...
  -- 主键: (secu_code, trading_day, serial_num, stat_type)

科创板 (LC_STIBOpTradInfo + LC_STIBOpTradInfoAtta):
  SELECT sm.SecuCode, i.TradingDay, a.SerialNumber, a.ReportArea, ...
  FROM LC_STIBOpTradInfo i JOIN SecuMain sm
    LEFT JOIN LC_STIBOpTradInfoAtta a ...
  -- 主键: (secu_code, trading_day, serial_number→serial_num, report_area→stat_type)

== 列名差异与归一化 ==
  科创板原列名        → 统一列名
  serial_number      → serial_num
  report_area        → stat_type
  report_area_name   → stat_type_name

== board 列值 ==
  'main'  — 主板/创业板/北交所 (SecuMarket=83,90,81)
  'stib'  — 科创板 (SecuMarket=83, SecuCode LIKE '688%')

== 覆盖范围 ==
  主板: 1997-02-26 至今
  科创板: 2019-07-22 至今 (科创板开板日)

== 科创板缺失字段 (stib 行填 null) ==
  investor_type, investor_type_name — 科创板附表无此字段
  accu_buy_sum, accu_sale_sum       — 主板累计字段, 科创板无直接对应
  turnover_prop                     — 成交占比, 科创板无
  total_buy_sale_sum                — 买卖合计, 科创板无
  change_pct, change_pct_offset     — 涨跌幅偏离, 科创板无
  fluctuating_amplitude             — 振幅, 科创板无
  turnover_rate                     — 换手率, 科创板无
  buying_ratio, selling_ratio       — 买卖占比, 科创板无
  type_code                         — 完整异动类型码, 科创板无

== 主板缺失字段 (main 行填 null) ==
  abnormal_type_des  — 科创板专有文字描述 (主板用 OccurTypeDesc/AbnormalType 代码)
  abnormal_value     — 科创板异动触发值 (如涨跌幅数值)
  net_buy_sum        — 科创板净买入额 (主板可从 accu_buy_sum - accu_sale_sum 衍生)
  total_buy_sum      — 科创板主表合计买入 (主板有 accu_buy_sum 含义接近但计算口径不同)
  total_sale_sum     — 科创板主表合计卖出

主键: (board, secu_code, trading_day, serial_num, stat_type)
分区: 按年 {year}.parquet
路径: .cache/gild/cn_eq_stock_toplist_1d/{year}.parquet
"""
from __future__ import annotations

# v2.3 上游独立模块 (cn_eq_toplist_1d / cn_eq_stib_toplist_1d) 已删除,
# 此 recognizer 仅描述合并产出 schema (不再执行上游 SQL, SQL 仍存在于远端
# scripts/gild_export.py 的 toplist_1d / stib_toplist_1d 条目中)。

# 统一字段映射 (合并后 schema)
FIELD_MAPPING: dict[str, str] = {
    # 共有字段
    "board":              "板块标识 ('main'=主板/创业板/北交所 | 'stib'=科创板)",
    "secu_code":          "证券代码 (如 600519/688001)",
    "secu_abbr":          "证券简称",
    "exchange":           "交易所 (SH/SZ/BJ)",
    "trading_day":        "交易(截止)日期",
    "trading_start_date": "交易起始日期 (连续异动场景)",
    "serial_num":         "营业部席位序号 (0=汇总 1-5=各营业部排名; stib 附表为 NULL 时表示无明细)",
    "abnormal_type":      "异动类型代码 (main: LB=1346 DM 316+ | stib: LB=1099 DM 216+; 不可跨 board 比较)",
    "sales_dept_name":    "营业部名称",
    "bo_code":            "营业部编号 (关联 LC_InstiArchive.CompanyCode)",
    "broker_code":        "所属券商编号",
    "broker_name":        "所属券商名称",
    "buy_sum":            "营业部买入金额(元)",
    "sale_sum":           "营业部卖出金额(元)",
    "turnover_value":     "成交金额(元)",
    "turnover_volume":    "成交量(股)",
    "stat_type":          "统计方式代码 (10=买卖金额 11=买入金额 13=卖出金额; main=StatType stib=ReportArea)",
    "stat_type_name":     "统计方式名称",
    # main 独有 (stib 填 null)
    "type_code":              "完整异动类型代码 [main only]",
    "accu_buy_sum":           "累计买入金额(元) [main only]",
    "accu_sale_sum":          "累计卖出金额(元) [main only]",
    "turnover_prop":          "成交占比(%) [main only]",
    "total_buy_sale_sum":     "买卖合计金额(元) [main only]",
    "change_pct":             "涨跌幅 [main only]",
    "change_pct_offset":      "涨跌幅偏离值 [main only]",
    "fluctuating_amplitude":  "振幅 [main only]",
    "turnover_rate":          "换手率 [main only]",
    "buying_ratio":           "买入占比(%) [main only]",
    "selling_ratio":          "卖出占比(%) [main only]",
    "investor_type":          "投资者类型代码 (1=自然人 4=机构 100=中小投资者) [main only]",
    "investor_type_name":     "投资者类型名称 [main only]",
    # stib 独有 (main 填 null)
    "abnormal_type_des":  "异动类型文字描述 (科创板专有, 主板无此字段) [stib only]",
    "abnormal_value":     "异动触发值 (如涨跌幅百分比) [stib only]",
    "net_buy_sum":        "净买入金额(元) (TotalBuySum - TotalSaleSum) [stib only]",
    "total_buy_sum":      "期间合计买入金额(元) (科创板主表级汇总) [stib only]",
    "total_sale_sum":     "期间合计卖出金额(元) (科创板主表级汇总) [stib only]",
}

# 统一 schema 列顺序 (parquet 列序)
UNIFIED_COLUMNS: list[str] = [
    # 主键
    "board", "secu_code", "secu_abbr", "exchange",
    "trading_day", "trading_start_date",
    "serial_num", "abnormal_type", "stat_type",
    # 共有交易字段
    "sales_dept_name", "bo_code", "broker_code", "broker_name",
    "buy_sum", "sale_sum",
    "turnover_value", "turnover_volume",
    "stat_type_name",
    # main only
    "type_code",
    "accu_buy_sum", "accu_sale_sum",
    "turnover_prop", "total_buy_sale_sum",
    "change_pct", "change_pct_offset", "fluctuating_amplitude",
    "turnover_rate", "buying_ratio", "selling_ratio",
    "investor_type", "investor_type_name",
    # stib only
    "abnormal_type_des", "abnormal_value",
    "net_buy_sum", "total_buy_sum", "total_sale_sum",
]

DATASET_CONFIG = {
    "name": "cn_eq_stock_toplist_1d",
    "desc": (
        "全市场股票龙虎榜营业部明细 v2.3 — 主板/创业板/北交所 (1997至今) + 科创板 (2019至今), "
        "board 列区分 main/stib, 由 LC_7PercentChange 与 LC_STIBOpTradInfo 两批上游 parquet 本地合并产出"
    ),
    "type": "by_year",
    "year_start": 1997,
    "cache_path": "cn_eq_stock_toplist_1d/{year}",
    "primary_keys": ["board", "secu_code", "trading_day", "serial_num", "stat_type"],
    "partition_col": "trading_day",
    "upstream_tables": ["LC_7PercentChange", "LC_STIBOpTradInfo", "LC_STIBOpTradInfoAtta"],
}
