# Data Pipeline

数据获取与落库管线，支持多数据源、可扩展架构。

## 项目逻辑

```
fetch（拉取） → recognize（解析） → structure（结构化） → store（落库）
```

- **Fetcher**：从数据源（API、网页、文件）拉取原始内容
- **Recognizer**：解析原始内容（HTML/PDF/XLS 等）为半结构化数据
- **Structurer**：映射为标准字段，添加 capture_date 等
- **Storage**：持久化到本地文件或数据库

每个数据源实现上述四个环节，通过 `BasePipeline` 串联为完整流程。

## CLI 使用方式

```bash
python cli.py --help                    # 查看所有命令
python cli.py <source_name> --help      # 查看某数据源命令
```

### 通用命令

| 命令 | 说明 |
|------|------|
| `fetch` | 执行数据获取 |
| `recognize` | 执行数据识别（解析） |
| `structure` | 执行数据结构化 |
| `run` | 执行完整 Pipeline |
| `schedule` | 定时任务模式 |
| `log` | 查看执行日志 |

### 示例

```bash
python cli.py cn_eq_stock run           # A股行情完整流程
python cli.py cn_eq_stock_fininfo run   # A股财务数据完整流程

# iFinD 数据源使用 module 方式运行
python -m data_pipeline.sources.ifind.cn_fund.cli run
python -m data_pipeline.sources.ifind.edb.cli run
```

## 目录结构

```
data_pipeline/
├── README.md               # 本说明
├── CATALOG.md              # 数据源索引（字段/缓存路径/文件清单）
├── base/                   # 管线基类 + 数据接入基础设施
│   ├── fetcher.py          #   Fetcher 基类
│   ├── recognizer.py       #   Recognizer 基类
│   ├── structurer.py       #   Structurer 基类
│   ├── storage.py          #   Storage 基类
│   ├── pipeline.py         #   Pipeline 基类
│   ├── logger.py           #   Pipeline 执行日志
│   ├── config.py           #   settings.yaml 统一配置 (AppConfig)
│   ├── cache_path.py       #   raw 数据源路径常量
│   ├── constants.py        #   TaskStatus / PipelineStep 常量
│   ├── db_connection.py    #   SQLAlchemy Engine/Session
│   └── raw_incremental.py  #   raw 数据年度增量合并
├── clients/                # API 客户端
│   ├── ths_client.py       #   同花顺 iFinD 客户端
│   ├── mysteel_client.py   #   钢联 Mysteel 客户端
│   └── gangtise_client.py  #   gangtise 开放平台客户端
└── sources/                # 各数据源实现（按提供者分组）
    ├── ifind/              # 同花顺 iFinD (cn_eq_stock/cn_eq_index/cn_eq_stock_fininfo/cn_fund/edb/edb_tree)
    ├── ricequant/          # 米筐 RQData 主源 (根四阶段代码 + config.yaml 驱动 160+ dataset)
    ├── gild/               # 聚源 JYDB 财务衍生 (cn_eq_stock_fininfo_wind/x) + 指数成分 README
    ├── gogoal/             # GoGoal raw 派生 temp matrix (cn_eq_stock_eps_adjust / cn_eq_stock_report_activity)
    ├── gangtise/           # gangtise 开放平台 (cn_eq_brokerreport 券商研报 → literature/catalog)
    ├── remote_factor/      # 远端因子池 raw 拉取 (matrix/derived/remote_*.py 的 raw 生产者)
    └── factor_standard/    # standard factor score cache 调度 CLI (/auto-data:factor-standard 后端)
```

## 数据源说明

各数据源有独立目录与使用说明，**了解具体数据源的配置、字段、用法请进入对应文件夹**。

详细索引（含文件清单）见 `CATALOG.md`。

> 注: 聚源/Wind/MKT 等落地数据库的大部分数据集通过 skill (如 wind_export / gild_export) 搬运，不在 `sources/` 目录下有管线代码。
> 这些数据集的注册事实源是统一状态库 `raw_registry` 表 (registry.yaml 已退役)，详见 `CATALOG.md`。

## 配置

- 全局：`config/settings.yaml`（数据库、存储后端、日志等）
- 数据源：`sources/<group>/<name>/config.yaml`（覆盖全局）
