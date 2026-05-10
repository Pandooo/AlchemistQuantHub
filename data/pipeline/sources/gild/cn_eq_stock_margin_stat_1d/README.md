# cn_eq_stock_margin_stat_1d — 融资融券全市场日度汇总

## 数据概述

| 属性 | 值 |
|------|---|
| 数据源 | gild (聚源 JYDB Oracle, MT_TradingStat, tid=946) |
| 覆盖范围 | 2010-03-31 至今 (融资融券开通日) |
| 频率 | 日更新 |
| 搬运模式 | 半自动 (gild_export.py → 邮件 → gild_import.py) |
| 缓存路径 | `.cache/gild/cn_eq_stock_margin_stat_1d/{year}.parquet` |
| 主键 | `trading_day` |

## SPEC 用途

multidim_timing §2.3.2.2 dim2：融资买入额信号  
字段 `finance_buy_value` 等价 Wind `S_MARGIN_PURCHWITHBORROWMONEY`

## 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| trading_day | date | 交易日期 |
| finance_value | float | 融资余额(元) — 期末未偿还融资总额 |
| finance_buy_value | float | **融资买入额(元)** — 当日融资购买股票金额 [SPEC目标字段] |
| finance_refund_value | float | 融资偿还额(元) |
| security_volume | float | 融券余量(股) |
| security_value | float | 融券余额(元) |
| security_sell_volume | float | 融券卖出量(股) |
| trading_value | float | 融资融券余额(元) = finance_value + security_value |
| negotiable_mv | float | A股流通市值(万元) — 三所最大值近似 |
| turnover_value | float | A股成交金额(万元) — 三所最大值近似 |

## 数据搬运流程

```bash
# 1. 在聚源内网授权环境执行
python3 gild_export.py --only margin_stat_1d --year-start 2010

# 2. 邮件搬运 gild_packages/ 压缩包到本地

# 3. 本地导入
.venv/bin/python3 skills/gild/scripts/gild_import.py /path/to/received/

# 4. 验证
.venv/bin/python3 -m data_pipeline.sources.gild.cn_eq_stock_margin_stat_1d.cli validate
```

## 已知限制

- 2010-03-31 之前无数据（融资融券制度未开通）
- negotiable_mv / turnover_value 为三所各自数据取 MAX 的近似值，非真实全市场合计
- 不含港股通融资数据（仅 A 股两融）

## 替代数据说明

iFinD EDB 有等价宏观指标（融资买入额, M-code 待探索），但需要手动登录 super-command-web 获取 BFF session 后才能运行 search_edb.py 发现 M-code。当前 BFF session 已失效（captcha 阻止自动恢复），故改走 gild MT_TradingStat 路线。

## 模块代码

| 文件 | 职责 |
|------|------|
| `to_edb_format.py` | 衍生导出: 把 gild 落地数据转成 iFinD EDB parquet 格式, 写到 `.cache/ifind/edb_data/margin_finance.parquet` 供 EDB 通用消费方复用 |
| `cli.py` / `recognizer.py` / `structurer.py` | 标准管线三件套  |
