# ① 数据模块 (data/)

## 用途

维护 25+ 数据源的接入脚本, 落地到 `.data/raw/` (第 1 层)。matrix 标准入口在 `quant_core/data/matrix/`, 底层 adapter 在 `quant_core/data/adapter/`。

## 目录

```
data/
├── README.md                 本文档 (含操作规范 — 给人 + agent 共读)
├── (registry.yaml 已退役)    ★ raw 层元数据收口统一状态库 raw_registry 表 (新增: registry-import raw <yaml>; 审计: registry-export)
└── pipeline/                 25+ 数据源接入脚本
    ├── tushare/  gild/  ricequant/  ifind/  wind/  mysteel/  ...
    └── README.md
```

> **云上优先声明**：研究数据与计算默认基于阿里云 Lakebase 与 PolarDB 执行——云上已废弃 `/lakebase/panyue/private/raw/`，标准数据直接经 `/auto-aliyun:aliyun-data-build` 从 PolarDB / `/lakebase/public/data/` 直连构建落盘 `/lakebase/panyue/private/{matrix,pools,features}/`；本目录（`data/`）与本地 `.data/raw/` 保留承接 `ricequant` / `ifind` / `fmp` / `crsp` / `mysteel` 等 API 或本地数据接入。

## 数据分层架构 (云上优先 + 本地保留)

| 层 | 云上路径（优先） | 本地路径（保留） | 命名 / 消费规则 |
|----|------------------|------------------|----------------|
| **原始层** | PolarDB（只读）+ `/lakebase/public/data/`（**云上无 `private/raw/`**） | `.data/raw/<source>/...` | **不可在 factor/strategy 中直接消费（P3）** |
| **标准层** | `/lakebase/public/matrix/`（只读优先）→ `/lakebase/panyue/private/{matrix,pools,features}/` | `.data/matrix/<unique_name>.parquet` + `.md` | `<src>_<region>_<asset>_<cat>_<dt>_<ind>`（matrix）、全 A `ALL`（pools）、全 A 不区分 pool（features）；严禁带项目名/轮次号 |
| **研究与交付层** | 计算结果事实源：`/lakebase/panyue/workspace/aqh/{factor,strategy}/.../rounds/rN/`；人工交付：`/lakebase/panyue/submit/` | 本地轻量报告：`{factor,strategy}/.../rounds/rN/`；`paths.<mod>.result` / `.data/cache/` | 研究主线止于 `experience`；提交/增量维护由用户显式调度 `/auto-aliyun:aliyun-submit` |

## raw 元数据维护流程

raw 元数据由 **机读 + 人读 双形式** 维护, 不再有单独 DATA.md:

1. **机读 (统一状态库 raw_registry 表)** — 新 dataset 写临时声明 yaml → `python -m quant_core.state_index registry-import raw <yaml>` 入库, `RawCatalog` 运行时从库读, 每个 dataset 含 `(source, table, cache_dir, date_col, asset_col, unique_key, exchange, fields, description, tags, partition_pattern)`
2. **人读 (.data/raw/<source>/README.md)** — gitignore 例外, 由 agent 在拉数据时一并维护; 含字段业务含义 / 更新频率 / 接口限制 / 异常处理

新增 raw 数据集流程:
- agent 探索发现新数据 → 写声明 yaml → `registry-import raw` 入统一状态库
- 用户审核通过 → agent 拉数据落 `.data/raw/<source>/<table>/`
- agent 同步写 `.data/raw/<source>/README.md` (字段字典)
- agent 调 `RawCatalog.write_registry()` 持久化
- 周期性 `data-align` skill 校验 registry ↔ raw 落地 ↔ .md 三方一致

## raw → matrix 转换

应用和 agent 统一调用 `quant_core.data.matrix.MatrixBuilder` 或 `python -m quant_core.data.matrix build`。registry 驱动的显式构建入口是 `python -m quant_core.data.matrix build --from-registry <name>` / `MatrixBuildExecutor.build(name)`；旧 `ensure` 仅作兼容 alias。底层仍由 `quant_core/data/adapter/raw_to_matrix.py` 支持 5 种数据形态:

| 形态 | 含义 | 例子 | matrix 设计 |
|------|------|------|------------|
| OV | 无时序快照 | 股票中文名 | index=[0], columns=资产 |
| OTV | 标准时序 | 收盘价 | index=日期, columns=资产 |
| OOTV | 多非日期主键 | 指数权重 | index=日期, multiindex columns=(level0, level1) |
| OTTV | 一日多记录 | 涨跌停异动 | 二级 index=(日期, 时间) |
| OTIV | 指标也是主键 | 多指标财报 | indicator 抽到文件名, 拆多 OTV |

### matrix 准入边界

`.data/matrix/` 是 raw 与 factor/strategy 之间的稳定共享协议层, 只保留:

- `raw_direct`: raw 字段机械转宽表, 不改变指标语义
- `raw_state`: 区间/事件 raw 还原为 PIT 安全状态表达
- `source_normalized`: 源内规范化或供应商/源内可审计派生, 必须在 `.md` 写明 `derivation`

研究特征、策略公式、滚动统计、跨源融合和 owner 私有中间产物落 `.data/matrix/` (统一 matrix 层) 或 `.data/cache/`。中间产物 matrix 文件名按数据/经济语义命名 (可带 `temp_` 前缀), 不携带研究项目名; 项目归属、owner 与 rebuild command 只在 `.md` metadata 中记录。

## 职责边界

| 入口 | 负责 | 不负责 |
|---|---|---|
| source skill / source builder | raw 落地、字段字典、源内 deterministic transform | 写 base/temp matrix、调 factor/strategy |
| matrix skill / `quant_core.data.matrix` | 单 matrix 增删改查、准入、CATALOG/StateIndex 同步、registry build executor | raw 拉取、批量血缘调度、factor/strategy cache |
| 血缘更新流程 (data-pipeline-update, `/auto-data` 内联) | raw/matrix 变化后的批量血缘计划、拓扑调度、影响传播、align/dq 收尾 | 复制 raw→matrix 执行逻辑、手写 matrix/cache 路径 |

## 上下游

- 上游: 数据源 (各 API / SDK)
- 下游 (消费 matrix): factor / strategy / web / agent

## 操作规范 (给 agent / 自己)

1. **本目录只放 raw 接入脚本**, adapter 在 `quant_core/data/adapter/`, 别混
2. **新数据源接入** → `data/pipeline/<source>/`, 按原生路径落 `.data/raw/<source>/...`
3. **raw 不可直接被因子/策略读取** — 必须先调 adapter 转 matrix
4. **每个 raw 子目录必须配 README.md** (gitignore 例外) 形成数据字典 — 用途/字段/更新频率/限制
5. **统一状态库是注册唯一事实源**: 任何新 dataset 落地必须 `registry-import raw <声明yaml>` 入库; 灾备走 pg_dump (bin/backup_state_db.sh) + registry-export 快照

## 禁忌

- 禁止直接写 `.data/matrix/` (必须经 `MatrixBuilder`)
- 禁止把研究/策略中间特征写进 `.data/matrix/` 而不写 `.md` 元数据
- 禁止在本目录放 matrix 转换代码 (那是 quant_core/data/adapter/ 的职责)
- 禁止依赖 `.data/cache/` 中的内容 (cache 是下游产物)
- 禁止有 raw 落地但 registry 未注册 (data-align 会报 raw_dir_unregistered)

## 路线图

- M0: 仅骨架 ✅
- M1.5a: data/registry.yaml 雏形 (7 示范 dataset) ✅
- M1.5b: cp AAQ data_pipeline 全集 + 选择性 .cache 到 .data/raw/, 真实数据演练
- M2+: 25+ 数据源全量 raw 接入
