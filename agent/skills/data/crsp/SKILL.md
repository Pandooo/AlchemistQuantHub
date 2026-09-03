---
name: crsp
description: "CRSP US Stock 数据访问 skill。通过 WRDS PostgreSQL 以 MFA 安全、只读、schema-first 的方式发现并提取 CRSP CIZ 2.0 证券身份、日行情、收益、股数、复权因子、公司行为和退市数据；用于 CRSP/WRDS 权限探测、字段契约冻结、raw 接入与后续 matrix 构建。触发词：/auto-data:crsp、CRSP、WRDS、PERMNO、DLRET、CFACPR、CIZ。插件：auto-data。"
---

# auto-data:crsp

## 定位

CRSP 是美股历史研究真值源，WRDS PostgreSQL 是访问通道。正式消费必须走：

```
WRDS只读查询 → .data/raw/crsp/<dataset>/ → BaseMatrix → .data/matrix/
```

禁止因子、策略或 Web 直接查询 WRDS，也禁止直接消费 raw。当前正式格式只接受 CRSP Flat File Format 2.0（CIZ）；legacy FIZ/SIZ 已停止更新，只能作为显式兼容或对账源，不得静默回退。

## 无账号时的公共 Demo 退化路径

WRDS 公共 CRSP Demo 是固定宣传样本，查询表单的选择不会改变结果。当前数据页只给出 IBM/MSFT 的 2006 年 24 条月末记录，字段为 `PERMNO/DATE/COMNAM/TICKER/SHRCD/TSYMBOL/PRC/SHROUT/DLSTCD/DISTCD/NMSIND/vwretd`；它不提供个股 `RET/RETX/DIVAMT/CFACPR/CFACSHR`。因此：

- 允许把 Demo 用作非阻塞弱锚点：比较 FMP 月末价格相对变化、证券代码和现金分红月份；
- 禁止据此声称完成 WRDS 个股全收益金额、累计复权因子或退市收益数值对齐；
- Demo 不生成 `.data/raw/crsp`，不进入训练、回测、日更或实盘 DAG；
- FMP 现金全收益继续按 CRSP 官方公式构建，缺失字段在产物中显式标记。

审计入口：

```bash
.venv/bin/python3 agent/skills/data/crsp/scripts/wrds_demo_audit.py \
  --output logs/dq_reports/align/wrds_demo_fmp_cash_total_return.json
```

脚本只经 `MatrixAdapter` 读取 FMP close 与 adjusted cash dividend；报告状态只能是 `PASS_WEAK_ANCHOR` 或 `FAIL`，不得输出完整 WRDS 对齐 PASS。

### 多公开示例审计

CRSP 官方 `CRSPAccess Software Guide` 还公开了 IBM 的现金分红金额/除息日和日度 total-return/price-index level 示例。与 WRDS 固定 Demo 合并后，可形成 37 条数值候选：22 条 IBM/MSFT 月末价格相对变化、11 条 IBM 日度全收益水平、4 条 IBM 现金分红金额。使用固定随机种子无放回抽取至少 20 条：

```bash
.venv/bin/python3 agent/skills/data/crsp/scripts/crsp_public_examples_audit.py \
  --sample-size 20 \
  --random-seed 20260826 \
  --output logs/dq_reports/align/crsp_public_examples_fmp_cash_total_return_20_seed20260826.json
```

脚本同时检查全部 37 条候选，抽样清单必须保存随机种子、候选位置和逐条误差。CRSP 官方另说明存在 25 只证券的宣传样本库，但 SAS/ASCII 文件需要联系 CRSP 申请；在没有拿到数值文件前，这 25 只证券不得计入对齐通过。当前 20 条只表示“证券×日期×指标观测”，数值证券仍只有 IBM/MSFT，不得写成 20 只独立股票。

## 用户已确认的 US ABCM 口径

- raw 保留 CRSP 覆盖的全部证券和全部事件，不在数据准备阶段删除 ETF、ADR、基金、权证、units、优先股、penny、OTC 或退市证券。
- 普通股、penny、新股期、长期停牌等均由下游 PIT universe runner 参数化；不得把 `$5 / 150 sessions / 5 sessions` 写进抓取器、清洗器或 source matrix。
- 量价特征采用 split/share-adjusted 价格与成交量；现金和非现金分配进入 total-return 标签/结算链，不得重复计入。
- `DLRET`/终止对价是事后结算事实，不是退市前预警。实盘预警仍由 SEC、交易所和 FINRA 的 PIT 增量链承担。

## 凭证与 MFA

客户端事实源是 `data/pipeline/clients/wrds_client.py`，使用项目已有的 `psycopg3`，不要求安装 `wrds` Python 包。

只允许以下凭证来源：

1. `WRDS_USERNAME`，或本地 ignored `config/settings.yaml#data_sources.wrds.username`；
2. `WRDS_PASSWORD` 或 libpq passfile（`~/.pgpass` / `PGPASSFILE`）。

密码不得写入仓库、命令行参数、日志、manifest 或最终回复。WRDS PostgreSQL 会触发 Duo Mobile push；一次失败不得自动循环重连，以免重复 MFA 或锁号。首次连接时提醒用户在手机上批准；IP不变时WRDS可能保留MFA会话。

## 首次接入：必须 schema-first

当前 WRDS 暴露的 schema/table 会随订阅与 CIZ 发布变化，禁止凭记忆直接写 SQL。先运行：

```bash
export WRDS_USERNAME="<wrds-user>"
# 密码使用 WRDS_PASSWORD 或 libpq passfile；不要放进命令行
.venv/bin/python3 agent/skills/data/crsp/scripts/crsp_probe.py probe
```

然后冻结实际 CIZ 元数据：

```bash
.venv/bin/python3 agent/skills/data/crsp/scripts/crsp_probe.py schema \
  --output /tmp/crsp_ciz_schema.json
```

需要查看单表时：

```bash
.venv/bin/python3 agent/skills/data/crsp/scripts/crsp_probe.py table \
  stksecurityinfohist
```

`schema` 只读取 `information_schema`，生成 canonical SHA-256 指纹，且禁止写入 `.data`。读取结果后再看 [CIZ数据合约](references/ciz_contract.md)，把本账号实际表名、字段和水位冻结进 CRSP source pipeline；未通过这一门不得创建正式 raw。

## 计划中的 raw datasets

source 固定为 `crsp`。连接探测通过后，按实际 CIZ schema 建立下列全量事实集：

| dataset | 主要事实 | 推荐CIZ表族 |
|---|---|---|
| `us_stock_security_info_hist` | PERMNO/PERMCO、证券/发行人身份、ticker/CUSIP、证券类型与主交易所有效区间 | `StkSecurityInfoHist`、`StkIssuerInfoHist` |
| `us_stock_daily` | 日价格、OHLC、成交量、RET/RETX、市值、SHROUT/float及交易状态 | `StkDlySecurityData`、`StkDlySecurityPrimaryData` |
| `us_stock_cumulative_adjustment` | `DlyCumFacPr/DlyCumFacShr` | `StkDlyCumulativeAdjFactor` |
| `us_stock_distribution` | 现金、拆股、送股、rights及其他distribution | `StkDistributions` |
| `us_stock_delist` | 退市日期/原因/状态/对价、successor、`DelRet`及missing type | `StkDelists` |

这些表名只是官方 CIZ 候选；实际 PostgreSQL 名称和字段必须由 schema snapshot 确认。若订阅只暴露 `dsf_v2` 等便利视图，应记录其来源和字段覆盖，不能冒充完整事件表。

## 稳定提取约束

正式 raw pipeline 必须满足：

- 只读连接、SSL、连接/语句超时和 TCP keepalive 由统一客户端设置。
- SQL 的日期、PERMNO范围等全部参数化；schema/table/column 必须从已冻结白名单用安全 identifier 生成。
- 禁止 `SELECT *`。字段清单、schema fingerprint、查询窗口、行数、水位、空值计数和查询SHA写入manifest。
- 大表按业务日期年度分区并使用服务端游标/分块读取；每个已提交分区原子写入，失败后按manifest断点恢复。
- CIZ修订会改历史；增量更新必须重拉可配置overlap窗口并记录release watermark，不能假定旧分区永不修订。
- PERMNO是证券主键，PERMCO是公司主键；ticker只作展示和跨源映射候选。
- CRSP特殊缺失码必须保留原始码和标准化缺失列，`DLRET`缺失不得填0。
- 原始字段名和provider值先完整落raw；类型归一化、PIT状态和复权恒等式在source-normalized matrix中完成。
- 数据只用于已授权内部研究，不提交仓库、不对外分发。

## 工作流

1. 查 `.data/raw/crsp/FIELD_INDEX.md` 和 StateIndex；不存在时进入首次接入。
2. 运行 `probe`，由用户批准Duo；确认 `has_schema_usage=true`。
3. 运行 `schema` 并审阅所有 contract；任何 `MISSING_TABLE/MISSING_REQUIRED_COLUMNS` 都停止，不用legacy表静默替代。
4. 根据 snapshot 完成 `data/pipeline/sources/crsp` 的注册、分区抓取与manifest门。
5. raw发布后更新 `.data/raw/crsp/README.md`、`FIELD_INDEX.md`及dataset README；文档遵循Obsidian wiki-link规范。
6. 通过 `/auto-data:matrix` 在 `matrix/crsp/*.py` 创建BaseMatrix类；禁止在source pipeline直接写matrix。
7. 执行 `/auto-data:align`、`/auto-data:dq`、复权恒等式、RET/RETX/DelRet勾稽和StateIndex drift。
8. US ABCM只消费通过上述门禁的matrix；实盘日度状态另与SEC/交易所/FINRA PIT链合成。

## 输出

- 连接探测：脱敏JSON到stdout。
- schema snapshot：建议 `/tmp/crsp_ciz_schema.json`，包含表、字段、contract状态及SHA-256。
- 正式raw：`.data/raw/crsp/<dataset>/`，只能由后续CRSP source pipeline生成。
- 正式matrix：`.data/matrix/crsp_us_acs_*.parquet`及同名四节元数据文档。
