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
├── registry.yaml           # 数据源注册表（质检机读配置）
├── base/                   # 基类
│   ├── fetcher.py          #   Fetcher 基类
│   ├── recognizer.py       #   Recognizer 基类
│   ├── structurer.py       #   Structurer 基类
│   ├── storage.py          #   Storage 基类
│   ├── pipeline.py         #   Pipeline 基类
│   └── logger.py           #   Pipeline 执行日志
├── storage/                # 通用存储后端
│   ├── local_storage.py    #   本地 parquet 存储
│   └── db_storage.py       #   数据库存储
├── clients/                # API 客户端
│   ├── ths_client.py       #   同花顺 iFinD 客户端
│   └── gangtise_client.py  #   gangtise 开放平台客户端
├── references/             # 参考文档
│   └── module_file_index.md
└── sources/                # 各数据源实现（按提供者分组）
    ├── ifind/              # 同花顺 iFinD (6 个模块)
    │   ├── cn_eq_stock/            # A股基本信息
    │   ├── cn_eq_index/            # 指数基本信息
    │   ├── cn_eq_stock_fininfo/    # A股财务报表
    │   ├── cn_fund/                # 公募基金
    │   ├── edb/                    # EDB 宏观经济数据
    │   └── edb_tree/               # EDB 指标树
    ├── gild/               # 聚源 JYDB 衍生 (1 个模块)
    │   └── cn_eq_stock_fininfo_x/  # A股财务衍生 (Q/TTM)
    ├── internal/           # 内部计算 (3+ 个模块)
    │   ├── cn_eq_barra_cne6/       # BARRA CNE6 风险因子
    │   ├── cn_eq_universe_membership/ # A 股 universe 日频 membership matrix
    │   └── cn_eq_stock_ms_1d/      # A股 1min → 日频微观结构 matrix
    └── gangtise/           # gangtise 开放平台 (1 个模块)
        └── cn_eq_brokerreport/     # A股券商研究报告
```

## 数据源说明

各数据源有独立目录与使用说明，**了解具体数据源的配置、字段、用法请进入对应文件夹**。

详细索引（含文件清单）见 `CATALOG.md`。

> 注: 聚源/Wind/MKT 等落地数据库的大部分数据集通过外部脚本搬运，不在 `sources/` 目录下有管线代码。
> 这些数据集的缓存已在 `registry.yaml` 注册并接入质检，详见 `CATALOG.md` 的「脚本搬运数据集」章节。

## 配置

- 全局：`config/settings.yaml`（数据库、存储后端、日志等）
- 数据源：`sources/<group>/<name>/config.yaml`（覆盖全局）
