# ① 数据构建脚本总目录 (`data/`)

> 导航: [../README.md](../README.md) · 路标见 [AGENTS.md](AGENTS.md)

## 用途与目录布局

`data/` 统一收纳平台所有数据构建脚本，按数据类型划分为四个清晰子目录：

```text
data/
├── AGENTS.md           ← 数据区总路标
├── README.md           ← 本文档
├── pipeline/           ← 保留的本地 raw 数据源拉取脚本（承接 ricequant/ifind/fmp/crsp/mysteel 等）
├── matrix/             ← Class-Based Matrix 构建脚本（原根目录 matrix/ 已迁入此目录）
│   ├── <source>/*.py   ← AQH BaseMatrix 声明类（接入 quant_core.matrix 治理）与独立 BaseMatrix 脚本
│   └── derived/*.py    ← 衍生 / 因子型 matrix 脚本
├── pool/               ← Class-Based Pool（股票池/研究域）构建脚本（由 pool skill 独立驱动）
└── feature/            ← Class-Based Feature（特征集/DL 离线张量包）构建脚本（由 feature skill 独立驱动）
```

> **云上优先声明**：研究数据与计算默认基于阿里云 Lakebase 与 PolarDB 执行——云上已废弃 `/lakebase/<user>/private/raw/`，标准数据直接从 PolarDB / `/lakebase/public/data/` 或任意数据源构建并落盘至 `/lakebase/<user>/private/{matrix,pools,features}/`；`data/pipeline/` 仅保留承接本地 API/文件源 raw 接入。

## 三类标准数据的脚本与落盘对应关系

| 数据类型 | 脚本目录 | 独立可分发 Skill 引擎 | 云上默认数据落点 | 项目治理状态 |
|---|---|---|---|---|
| **Matrix** | `data/matrix/` | [matrix/SKILL.md](../agent/skills/data/matrix/SKILL.md) (`scripts/`) | `/lakebase/<user>/private/matrix/`（本地保留 `.data/matrix/`） | 已接入 `quant_core.matrix` 治理（同事独立用时无需 `quant_core`） |
| **Pool** | `data/pool/` | [pool/SKILL.md](../agent/skills/data/pool/SKILL.md) (`scripts/`) | `/lakebase/<user>/private/pools/` | 暂不接入 `quant_core` 治理（由 skill 独立完成写入与读取） |
| **Feature** | `data/feature/` | [feature/SKILL.md](../agent/skills/data/feature/SKILL.md) (`scripts/`) | `/lakebase/<user>/private/features/` | 暂不接入 `quant_core` 治理（由 skill 独立完成写入与读取） |

## 职责与红线

1. **原始数据禁直消费（P3）**：factor / strategy 严禁直接读取 raw 表、PolarDB 或 `public/data`，必须经 `matrix` / `pool` / `feature` 标准层消费。
2. **脚本分目录归口**：
   - raw 拉取脚本放 `data/pipeline/`，禁止在 `data/pipeline/` 内写 matrix/pool/feature 构建逻辑；
   - matrix / pool / feature 的 Class-Based 构建脚本分别归口 `data/matrix/`、`data/pool/`、`data/feature/`。
3. **三层协同最佳实践**：
   - `feature` 按全市场全历史构建；`pool` 维护时间最大化的基础研究域；`matrix` 维护原子指标与状态标记（`is_st`/`is_suspended`/`ipo_days`）；
   - 消费时在代码层动态求交集（`load_universe_mask` / `FeatureReader(..., pool_mask=...)`），禁止预烘一次性组合裁剪表。
