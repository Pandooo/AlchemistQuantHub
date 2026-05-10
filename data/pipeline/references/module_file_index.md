# 管线代码详细文件索引

> 本文件记录每个数据源管线模块的逐文件清单.
> 概览和快速查找回到 [CATALOG.md](../CATALOG.md).

---

## ifind (6 个模块)

### ifind_cn_eq_stock — A 股基本信息 (iFinD)

目录: `sources/ifind/cn_eq_stock/` | CLI: `python -m data_pipeline.sources.ifind.cn_eq_stock.cli run`
来源: 同花顺 iFinD | 存储: `.cache/ifind/cn_eq_stock_basicinfo/` (parquet)
Datasets: basicinfo (16 个指标, 沪深 A 股 ~5,194 只, 快照型, 不含北交所)

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |

### ifind_cn_eq_index — 指数基本信息 (iFinD)

目录: `sources/ifind/cn_eq_index/` | CLI: `python -m data_pipeline.sources.ifind.cn_eq_index.cli run`
来源: 同花顺 iFinD | 存储: `.cache/ifind/cn_eq_index_basicinfo/` (parquet)
状态: **pending** — THS_BD 月额度已满, 待刷新后运行

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |

### ifind_cn_eq_stock_fininfo — A 股财务报表 (iFinD)

目录: `sources/ifind/cn_eq_stock_fininfo/` | CLI: `python -m data_pipeline.sources.ifind.cn_eq_stock_fininfo.cli run`
来源: 同花顺 iFinD THS_DS | 存储: `.cache/ifind/cn_eq_stock_fininfo/` (parquet)
Datasets: bs (资产负债表, 186 指标), is (利润表, 105 指标), cf (现金流量表, 123 指标), notes (报表附注, 1193 指标, 待获取)
状态: **partial** — 三张表已获取 2025Q3-Q4, 受周额度限制暂停

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `fetcher.py` | 数据拉取 |
| `pipeline.py` | 管线编排 |
| `recognizer.py` | 数据解析 |
| `storage.py` | 存储落库 |
| `structurer.py` | 字段结构化 |

### ifind_cn_fund — 公募基金 (iFinD)

目录: `sources/ifind/cn_fund/` | CLI: `python -m data_pipeline.sources.ifind.cn_fund.cli run`
来源: 同花顺 iFinD | 存储: `.cache/ifind/` (parquet)
Datasets: basicinfo (16 个基础指标, 全量 24,631 只基金, 快照型)

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |

### ifind_edb — EDB 宏观经济数据 (iFinD)

目录: `sources/ifind/edb/` | CLI: `python -m data_pipeline.sources.ifind.edb.cli run`
来源: 同花顺 iFinD THS_EDB | 存储: `.cache/ifind/edb_data/` (parquet)
模式: **按需查询** — 指标组在 config.yaml 中定义, 按需添加新组

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |

### ifind_edb_tree — EDB 指标树 (iFinD)

目录: `sources/ifind/edb_tree/` | CLI: `python -m data_pipeline.sources.ifind.edb_tree.cli run`
来源: 同花顺 iFinD BFF API (get_zb_node, 需 Chrome CDP) | 存储: `.cache/ifind/edb_tree/` (JSON)
用途: EDB 指标发现/搜索, 为 edb 数据管线提供指标代码字典

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |

---

## gild (2 个衍生管线 + 脚本搬运)

### gild_cn_eq_stock_fininfo_wind — A 股财务 wind schema 视图 (⭐ 策略首选)

目录: `sources/gild/cn_eq_stock_fininfo_wind/` | CLI: `PYTHONPATH=. python cli.py run`
来源: 内部衍生 (聚源 LC_* → wind schema 字段名) | 存储: `.cache/gild/cn_eq_stock_fininfo_wind/{bs,is,cf}/{MRQ,Q,TTM,MRQ_YOY,Q_YOY,TTM_YOY}/`
字段映射: `mapping.yaml` (已验证 BS 99.89%/IS 99.70%/CF 99.87% 一致率)
Datasets: bs MRQ/MRQ_YOY + is/cf × 6 口径 = 14 数据集
主键: (secucode, enddate, infopubldate) — 保留 bulletintype 4 类事件 PIT

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |
| `storage.py` | 存储落库 |
| `transformer.py` | gild→wind 字段映射 + Q/TTM/YOY 衍生 |
| `mapping.yaml` | 字段映射配置 |

### gild_cn_eq_stock_fininfo_x — A 股财务原字段衍生 (聚源 Q/TTM)

目录: `sources/gild/cn_eq_stock_fininfo_x/` | CLI: `PYTHONPATH=. python cli.py run`
来源: 内部衍生 (依赖 gild IS/CF MRQ) | 存储: `.cache/gild/cn_eq_stock_fininfo/` (parquet)
Datasets: fininfo_is_q, fininfo_cf_q (单季度差分), fininfo_is_ttm, fininfo_cf_ttm (滚动 12 月) + YOY 变体
执行顺序: 先确认 gild IS/CF MRQ 已导入 → 再运行本管道 (Q → TTM)

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `pipeline.py` | 管线编排 |
| `storage.py` | 存储落库 |
| `transformer.py` | MRQ→Q/TTM 转换逻辑 |

> 其余 gild 数据集 (52 个) 通过 `/auto_data:gild` skill 手动搬运, 无 pipeline 代码. 详见 `.cache/gild/README.md`.

---

## internal (1 个模块)

### cn_eq_barra_cne6 — BARRA CNE6 风险模型

目录: `sources/internal/cn_eq_barra_cne6/` | CLI: `python cli.py cn_eq_barra_cne6 run`
来源: 国君归档 (barra_cne6_guojun) | 存储: `.cache/internal/cn_eq_barra_cne6/`
Datasets: factor_exposure (20 风格因子), factor_returns, residuals, factor_covariance, specific_risk, regression_stats

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `fetcher.py` | 归档目录扫描 |
| `pipeline.py` | 管线编排 |
| `recognizer.py` | 缓存状态检查 + 同步计划 |
| `storage.py` | 文件复制到 .cache/ |
| `structurer.py` | parquet/npz 验证 |

---

## gangtise (1 个模块)

### cn_eq_brokerreport — A 股券商研究报告

目录: `sources/gangtise/cn_eq_brokerreport/` | CLI: `python data_pipeline/sources/gangtise/cn_eq_brokerreport/cli.py run`
来源: gangtise 开放平台 | 存储: `literature/catalog/gangtise/` (parquet 元数据 + Markdown 正文)
Datasets: metadata (年度 parquet), docs (Markdown 正文)

| 文件 | 说明 |
|------|------|
| `cli.py` | 命令行入口 |
| `fetcher.py` | 数据拉取 |
| `pipeline.py` | 管线编排 |
| `recognizer.py` | 数据解析 |
| `storage.py` | 存储落库 |
| `structurer.py` | 字段结构化 |

---

## mysteel (skill 脚本, 不在 sources/ 下)

代码: `skills/mysteel/scripts/` (本地, 不入 git)
存储: `.cache/mysteel/cn_{spot|fut}_{variety}/{indicator}/data.parquet`
Datasets: cn_spot_{i,rb,ma,l,pg,sa,ta} 下的 price/freight/basis/inventory/margin 共 11 个子目录

详见 `.cache/mysteel/README.md` 与 `skills/mysteel/SKILL.md`.
