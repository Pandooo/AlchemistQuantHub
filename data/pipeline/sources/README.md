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
├── ricequant/              米筐 RQData API 主源 (根四阶段代码 + config.yaml 驱动 160+ dataset)
├── gild/                   聚源 JYDB (指数成分/权重主源 + 财务衍生 cn_eq_stock_fininfo_wind/x)
├── gogoal/                 GoGoal raw 派生 temp matrix (cn_eq_stock_eps_adjust / cn_eq_stock_report_activity)
├── gangtise/               港股通开放平台 (cn_eq_brokerreport 券商研报)
├── remote_factor/          远端因子池 raw 拉取 (matrix/derived/remote_*.py 的 raw 生产者)
├── fmp/                    FMP 美股数据 (info/eod/mkt_cap + NASDAQ/NYSE/AMEX 官方 calendar)
├── style/                  平台自算风格数据 (macro_style: 六风格月末得分 + 风格指数日收益/成分权重, 研究定版口径的独立管线)
└── factor_standard/        standard factor score cache 调度 CLI (/auto-data:factor-standard 后端)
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

聚源为落地 Oracle 数据库 (非 API), 通过一键导出脚本 + 邮件传输搬运数据。当前平台选源中, GILD 仅作为指数成分/权重历史事实源；财务/估值/行业的新研究默认源已切换到 RiceQuant。`.data/raw/gild/` 下其他存量数据集不作为新策略 / 新因子的选源参考。

| 数据源 | 内容 | 缓存路径 |
|--------|------|---------|
| cn_eq_index_members | 指数成分进出记录 | `.data/raw/gild/cn_eq_index_members/` |
| cn_eq_index_weight | 指数成分权重 | `.data/raw/gild/cn_eq_index_weight/` |

使用 `/auto_data:gild` 管理搬运流程. 详见 `skills/gild/SKILL.md`.

## wind — Wind 金融终端

同样为 Oracle 落地库, 人工搬运. `.cache/wind/` 下 4 个数据集, 无 pipeline 代码.
使用 `/auto_data:wind` 管理. 详见 `skills/wind/SKILL.md` 与 `.cache/wind/README.md`.

## mysteel — 钢联大宗商品

L3 加密 API 逆向拉取, 代码不入 git (`skills/mysteel/scripts/fetch_data.py`, 本地).
`.cache/mysteel/` 下按 4 级结构组织: `cn_{spot|fut}_{variety}/{indicator}/data.parquet`.

使用 `/auto_data:mysteel` 管理. 详见 `skills/mysteel/SKILL.md` 与 `.cache/mysteel/README.md`.

## gangtise — 港股通开放平台

| 数据源 | 内容 | 存储路径 |
|--------|------|---------|
| cn_eq_brokerreport | 券商研报 (元数据+正文) | `literature/catalog/gangtise/` |

---

完整的数据源配置索引见 `data_pipeline/CATALOG.md`. 各源的字段详情见 `.cache/{source}/FIELD_INDEX.md`.
