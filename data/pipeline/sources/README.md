# 数据源总览

数据源按提供者分组。活跃源遵循 `BaseFetcher → BaseRecognizer → BaseStructurer → BaseStorage` 四阶段管线; 聚源 JYDB / Wind / mysteel 走脚本搬运, 不建完整 pipeline.

## 目录结构

```
sources/
├── ifind/                  同花顺 iFinD HTTP API (6 sources)
│   ├── cn_eq_index/        指数行情+基本信息
│   ├── cn_eq_stock/        A股行情+基本信息
│   ├── cn_eq_stock_fininfo/    财务三张表
│   ├── cn_fund/            公募基金
│   ├── edb/                宏观经济数据库
│   └── edb_tree/           EDB 指标树
├── gild/                   聚源 JYDB (多个衍生/搬运 pipeline, 见各子目录 README)
│   ├── cn_eq_stock_fininfo_wind/  财务 wind schema 视图 (策略首选)
│   ├── cn_eq_stock_fininfo_x/     财务原字段衍生 (Q/TTM/YOY)
│   ├── cn_eq_stock_capflow_1d/    股票资金流
│   ├── cn_eq_index_capflow_1d/    指数资金流
│   ├── cn_eq_stock_blocktrade_1d/ 大宗交易
│   ├── cn_eq_stock_toplist_1d/    龙虎榜主表 + cn_eq_stock_toplist_attach (从表, BLOCKED)
│   ├── cn_eq_stock_margin_stat_1d/ 融资融券全市场日度汇总
│   ├── cn_eq_fut_quote_1d/        股指期货行情
│   ├── cn_eq_fut_member_rank/     股指期货会员持仓排名
│   ├── cn_eq_opt_quote_1d/        期权行情
│   └── cn_eq_opt_greeks_1d/       期权希腊字母 / IV
├── wind/                   Wind 落地 Oracle (人工搬运, 含若干衍生 pipeline)
│   ├── cn_eq_stock_moneyflow_1d/  Wind 资金流 (拓宽口径)
│   ├── cn_eq_strange_trade_1d/    Wind 异常交易
│   └── cn_eq_opt_valuation_1d/    Wind 期权估值
├── gangtise/               港股通开放平台 (1 source)
│   └── cn_eq_brokerreport/ 券商研报
└── internal/               内部计算 (BARRA 系列)
    ├── cn_eq_barra_cne6/           BARRA CNE6 风险因子 (国君对齐)
    ├── cn_eq_barra_cne6_jianghai/  BARRA CNE6 (江海版本)
    ├── cn_eq_universe_membership/  A 股 universe 日频 membership matrix
    └── cn_eq_stock_ms_1d/          A 股 1min → 日频微观结构 matrix
```

## 新增数据源

1. 确定数据提供者 → 对应的分组目录
2. 参考已有管线 (如 `gild/cn_eq_stock_fininfo_x/`) 创建新源
3. 实现四个基类, 在 `cli.py` 注册
4. 导入路径格式: `data_pipeline.sources.{group}.{source_name}.xxx`

详见 `../README.md`.

## ifind — 同花顺 iFinD HTTP API

通过 ths_client HTTP 接口获取数据, 使用 `/auto_data:ifind` 构建管线.

| 数据源 | 内容 | 缓存路径 |
|--------|------|---------|
| cn_eq_index | 指数基本信息 | `.cache/ifind/cn_eq_index_*` |
| cn_eq_stock | A 股基本信息 | `.cache/ifind/cn_eq_stock_*` |
| cn_eq_stock_fininfo | 财务三张表 | `.cache/ifind/cn_eq_stock_fininfo/` |
| cn_fund | 公募基金 | `.cache/ifind/cn_fund_*` |
| edb | 宏观经济数据库 | `.cache/ifind/edb_data/` |
| edb_tree | EDB 指标树 | `.cache/ifind/edb_tree/` |

## gild — 聚源 JYDB 落地数据库

聚源为落地 Oracle 数据库 (非 API), 通过一键导出脚本 + 邮件传输搬运数据. `.cache/gild/` 下有 52 个已搬运数据集, 但 `sources/gild/` 仅 2 个自动化衍生管线; 其余数据集通过 `/auto_data:gild` skill 手动搬运, 无管线代码.

| 数据源 | 内容 | 缓存路径 |
|--------|------|---------|
| cn_eq_stock_fininfo_wind | 财务 wind schema 视图 (⭐ 策略首选, 含 MRQ/Q/TTM/YOY 全口径) | `.cache/gild/cn_eq_stock_fininfo_wind/` |
| cn_eq_stock_fininfo_x | 财务原字段衍生 (Q/TTM/YOY) | `.cache/gild/cn_eq_stock_fininfo/{is,cf,bs}/{Q,TTM,YOY}/` |

使用 `/auto_data:gild` 管理搬运流程. 详见 `skills/gild/SKILL.md`.

## wind — Wind 金融终端

同样为 Oracle 落地库, 人工搬运. `.cache/wind/` 下 4 个数据集, 无 pipeline 代码.
使用 `/auto_data:wind` 管理. 详见 `skills/wind/SKILL.md` 与 `.cache/wind/README.md`.

## mysteel — 钢联大宗商品

L3 加密 API 逆向拉取, 代码不入 git (`skills/mysteel/scripts/fetch_data.py`, 本地).
`.cache/mysteel/` 下按 4 级结构组织: `cn_{spot|fut}_{variety}/{indicator}/data.parquet`.

使用 `/auto_data:mysteel` 管理. 详见 `skills/mysteel/SKILL.md` 与 `.cache/mysteel/README.md`.

## internal — 内部计算

| 数据源 | 内容 | 缓存路径 |
|--------|------|---------|
| cn_eq_barra_cne6 | BARRA CNE6 风险因子 | `.cache/internal/cn_eq_barra_cne6/` |
| cn_eq_universe_membership | all_market / 中证全指 / 沪深300 / 中证500 / 中证1000 日频成分矩阵 | `.data/matrix/*_cn_eq_stock_universe_1d_*_member.parquet` |
| cn_eq_stock_ms_1d | manual 1min raw 派生的 22 个日频微观结构 matrix | `.data/matrix/manual_cn_eq_stock_ms_1d_*.parquet` |

## gangtise — 港股通开放平台

| 数据源 | 内容 | 存储路径 |
|--------|------|---------|
| cn_eq_brokerreport | 券商研报 (元数据+正文) | `literature/catalog/gangtise/` |

---

完整的数据源配置索引见 `data_pipeline/CATALOG.md`. 各源的字段详情见 `.cache/{source}/FIELD_INDEX.md`.
