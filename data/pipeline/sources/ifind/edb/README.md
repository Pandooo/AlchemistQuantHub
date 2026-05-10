# EDB 宏观经济数据管线

## 概述

EDB (Economic Database) 管线由两部分组成:

| 管线 | 用途 | 缓存路径 |
|------|------|---------|
| `edb_tree` | 指标分类树 (离线搜索) | `.cache/ifind/edb_tree/` |
| `edb` | 指标时序数据 | `.cache/ifind/edb_data/` |

## 按需查询模式

EDB 包含数万个宏观经济指标，**不适合全量拉取**。采用按需查询模式:

```
1. 需要某类宏观数据 (如 CPI、利率、PMI)
   ↓
2. 在指标树中搜索目标指标
   .venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "国债收益率"
   ↓
3. 找到指标代码后，添加到 edb/config.yaml 对应的根分类组
   ↓
4. 运行数据管线获取并缓存数据
   .venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --group interest_rate
   ↓
5. 后续增量更新 (自动只获取新数据)
   .venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run
```

## 目录结构

```
data_pipeline/sources/ifind/edb/
├── __init__.py
├── README.md          # 本说明
├── cli.py             # CLI: run / status / --group / --force
├── config.yaml        # 指标组配置 (indicator_groups)
└── pipeline.py        # Pipeline 组装 (BasePipeline 子类)
```

## 缓存结构

```
.cache/ifind/edb_data/
├── china_macro.parquet        M-prefix 中国宏观 (14 指标)
├── interest_rate.parquet      L-prefix 利率走势 (31 指标)
├── global_macro.parquet       G-prefix 全球宏观 (52 指标)
├── industry_economy.parquet   S-prefix 行业经济 (73 指标)
└── README.md
```

**严格按 7 根分类组织，禁止创建自定义组。** 指标 code 前缀决定归属:
M→china_macro, L→interest_rate, G→global_macro, S→industry_economy, W→world_economy, Q→regional_macro。

Pipeline 启动时自动校验前缀匹配，不匹配会 raise ValueError。

## 指标树管线 (edb_tree)

需要 Chrome CDP (浏览器已登录 iFinD)。

```bash
# 抓取全部根分类的指标树 (需 Chrome 在线)
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run

# 只抓取某个分类 (如 利率走势分析)
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli run --category 2134031

# 查看缓存状态
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli status

# 搜索指标
.venv/bin/python3 -m data_pipeline.sources.ifind.edb_tree.cli search "CPI"
```

根分类:

| ID | 名称 | dir_name |
|----|------|----------|
| 2136504 | 中国宏观数据 | china_macro |
| 2078812 | 行业经济数据 | industry_economy |
| 2560088 | 全球宏观数据 | global_macro |
| 2134031 | 利率走势分析 | interest_rate |
| 3994481 | 世界经济数据 | world_economy |
| 3573325 | 区域宏观数据 | regional_macro |
| 4 | 公司数据 | company |

## 数据管线 (edb)

使用 THS_EDB API，需要 iFinD access_token。

```bash
# 运行全部启用的指标组 (增量更新)
.venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run

# 强制全量重跑
.venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --force

# 只运行某个指标组
.venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli run --group interest_rate

# 查看数据状态
.venv/bin/python3 -m data_pipeline.sources.ifind.edb.cli status
```

## 添加新指标

编辑 `config.yaml`，在对应根分类的 `indicator_groups` 下添加指标:

```yaml
indicator_groups:
  china_macro:                    # 组名 = 根分类 dir_name
    name: 中国宏观数据
    enabled: true
    startdate: "2000-01-01"
    indicators:
      - code: M002826730
        name: "居民消费价格指数(CPI):当月同比"
      - code: M002826732
        name: "居民消费价格指数(CPI):当月环比"
```

指标代码前缀规则: M(中国宏观) L(利率走势) G(全球宏观) S(行业经济) W(世界经济) Q(区域宏观)。

新增指标时必须加 `tags: [策略名]` 追踪来源。可用 `locate_edb.py --from-config` 验证所有指标分类正确。

## 已配置指标组

| 组名 | 名称 | 前缀 | 指标数 | 主要内容 |
|------|------|------|--------|---------|
| china_macro | 中国宏观数据 | M | 14 | PMI/PPI/Shibor/银行间/社融 |
| interest_rate | 利率走势分析 | L | 31 | 国债曲线/国开债/企债AAA/TIPS |
| global_macro | 全球宏观数据 | G | 52 | 美元指数/全球股指/海外国债/外汇/GSCI |
| industry_economy | 行业经济数据 | S | 73 | CRB/南华/商品现货/CFTC/融资融券 |

## API 差异提醒

EDB API 与其他 iFinD API 有重要差异:
- **不需要 `codes` 参数** — 指标代码通过 `indicators` 字段传递
- **响应格式特殊** — `id` 是单元素列表 (不能用 `tables_to_dataframe`)
- **额度共享** — 消耗 BasicDataStat 池 (与 THS_DS/THS_BD 共用)
