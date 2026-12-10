# ① Matrix 层 (`data/matrix/`)

> 导航: [[README|← 项目根]] · [../README.md](../README.md) · 源无关原子引擎 `agent/skills/data/matrix/scripts/`（9 文件可分发） · AQH 项目治理 `quant_core/matrix/`
> 平级数据脚本: [../pool/README.md](../pool/README.md) · [../feature/README.md](../feature/README.md)

## 用途

matrix 是 **原始数据与 factor/strategy 之间的标准数据协议层**。本目录（原根目录 `matrix/` 已统一迁入 `data/matrix/`）存放 Class-Based Matrix 构建脚本，平台将「通用矩阵化能力」与「AQH 项目级治理」明确解耦为两层：

- **独立可分发原子引擎 (`agent/skills/data/matrix/scripts/`，9 文件)**：源无关、零外部项目依赖、零数据源预设的标准矩阵化能力（`symbols` / `pit` / `store` / `manifest` / `query` / `builder` / `cli`，提供 `BaseMatrix` / `run_matrix_script` / `scaffold_matrix_script` / `ingest_file` / `matrixify` / `MatrixAdapter`），包内 100% 相对导入，拷贝整个 `agent/skills/data/matrix/` 即可分发给同事开箱即用。
- **AQH 项目治理层 (`quant_core/matrix/` + `data/matrix/<source>/*.py`)**：承接本项目特有的 `BaseMatrix` 声明类注册表（写用分离、git 去重）、历史 `.data/raw` 5-form 重放、`PolarDBSource`/`LakebaseFileSource`、`MatrixAdapter.for_lakebase()`、4 节 `.md` 与 `StateIndex` 同步；底层直接复用原子引擎原语，零代码重复。
- **数据落点**：云上 `/lakebase/<user>/private/matrix/`（本地保留 `.data/matrix/`），含按年/日分块 parquet + 目录内 `_manifest.json` + 4 节 `.md`。

> **消费不变**: factor/strategy/web 仍走 `MatrixAdapter.get_matrix(name, T=截面日期)`,
> `.data/matrix` 布局与访问方式**零改动**。本层只重构"构建代码从哪来"。

## Matrix 统一模型 (无类型区分, 2026-07-03)

> matrix 去类型区分 —— `matrix_class` 已降级为**惰性描述符** (仅作 .md §1 标签, 不再驱动
> 分派/校验; `BASE_MATRIX_CLASSES` 已失去意义)。matrix 是**单一标准结构的 raw→consumer 事实源**。
> 构建分派只看一点: `build()` 是否覆盖 (返回 None = 声明式装载; 返回 frame/dict = 预成形)。
> 所有 matrix 统一落 `.data/matrix/`。

| 构建方式 | build() | 类声明重点 | 落点 |
|---|---|---|---|
| 声明式装载 (raw 机械 pivot) | 不覆盖 (返回 None) | `form` + `fields_spec` + `raw_dataset`/`raw_cache_dir` + `dependencies(raw)` | `.data/matrix` |
| 预成形 frame (事件长表/规范化/派生/因子/owner 中间产物) | 覆盖, 返回 frame 或 dict(多产出) | `dependencies` + transform 代码; 可选 `derivation`/`owner_code`/`rebuild_hint` | `.data/matrix` |
| 大型事件流 (千万级文本/事件) | 覆盖, 返回 `MatrixFrameStream` | 每个 raw row-group 内矢量变换；全量构建原子落盘 | `.data/matrix` |

> 描述符值 (raw_direct/raw_state/source_normalized/factor) 仍可声明作 .md 标签, 但
> **非必填、不校验、不分派**。runner 统一委托 `MatrixBuilder.build_class_frame` 落盘。
> **禁止在 build() 里直接 `df.to_parquet`。**

## 目录

```
data/matrix/
├── AGENTS.md                       ← 拐角路标
├── README.md                       ← 本文档 (harness 上下文, 给 agent + 人共读)
├── <source>/                       ← 按数据源组织 (ricequant/gild/wind/gogoal/ifind/mysteel/mkt)
│   └── <dataset>.py                ← 一 raw dataset 一文件, 内含多个 BaseMatrix 类 (同构 factor 单文件多因子)
└── derived/                        ← 不来自数据源的 matrix (factor-derived / remote_ / whf_ / mamba_)
    └── <owner_code>.py             ← 以维护者 (factor owner code) 为文件名
```

- **粒度**: 一 dataset 一 `.py` 多类 —— 单个 raw dataset 常炸开成几十个字段 matrix (共享 raw 加载),
  放一个文件复用装载逻辑。
- **按数据源, 不区分用户** —— matrix 是团队共享基础资产, 命名空间是 `<source>`, 不出现 author。
- **derived/** —— factor-derived / 远端因子池 / 模型输出等 source-less matrix, 按 `owner_code` 归档。

## 云上落地与提交发布（2026-12 云上优先架构）

- **本地代码、云上落盘**：`matrix/<source>/*.py` 仍是 `BaseMatrix` 声明式事实源；在阿里云研究环境下，经 `/auto-aliyun:aliyun-data-build` 直连 PolarDB 或 `/lakebase/public/data/` 构建至 `/lakebase/<user>/private/matrix/`（云上已废弃 `private/raw/`；更新共享数据时须写新版本路径防 PolarFS stale dentry）。本地 API 源（`ricequant`/`ifind`/`fmp` 等）仍保留 `.data/raw/` → `.data/matrix/` 管线。
- **多根联合读取**：消费端通过 `MatrixAdapter.for_lakebase()` 按「`/lakebase/public/matrix`（只读优先）→ `/lakebase/<user>/private/matrix` → 本地 `.data/matrix`」顺序读取。
- **人工交付发布**：需要把自建 matrix 提交给公共流水线维护时，由用户显式调度 `/auto-aliyun:aliyun-submit`，将**已建好的成品数据与可复现构建脚本**一并打包落盘 `/lakebase/<user>/submit/matrix/<name>/v<N>/`。

## 为何单层（无 research 晋升过程）

`matrix` 定义上就是「稳定标准数据资产」——只要通过 PIT 契约校验和 `align`/`dq` 质检即为可用标准层，不设探索→标准化晋升；命名严禁带项目名或轮次号。

## BaseMatrix 类注册规范

```python
from quant_core.matrix import BaseMatrix, MatrixDependency

class MyMatrix(BaseMatrix):
    matrix_name = "<src>_<region>_<asset>_<cat>_<dt>_<ind>"   # 全局唯一 = .data/matrix 文件名
    matrix_class = "raw_state"                                 # 惰性描述符 (仅 .md 标签, 不分派/不校验; 可省)
    source = "ricequant"
    author = "panyue"
    matrix_source = "ricequant.cn_cs_xxx"                      # §1
    transform_desc = "..."                                     # §1
    # derivation / owner_code / rebuild_hint 均可选 (matrix 无类型区分)
    scope = "A 股全市场"; frequency = "event"                   # §3
    known_limitations = ("...",)                               # §3
    dependencies = (MatrixDependency(ref=".data/raw/ricequant/cn_cs_xxx",
                                     ref_type="raw", fields=("col_a", "col_b")),)

    def build(self, ctx):
        raw = ctx.load_raw(self.dependencies[0])   # 全量 raw (全量铁律)
        # ... transform ...
        return df   # 预成形 frame (raw_state 长表 / source_normalized 宽表 / factor MultiIndex 宽表)
```

- 类属性 → `.data/matrix/*.md` 4 节由 `quant_core.matrix.md_meta_from_matrix_class` 映射, 现有
  `md_generator.MatrixMd` 渲染 (不新写渲染逻辑)。
- 覆盖 `build()` 的类若有 raw 依赖, 应在 dependency 声明 `fields` (md §2 raw_fields 渲染)。
- 千万级事件/文本表无法安全一次装入 pandas 时，可返回
  `MatrixFrameStream(frames=...)`。每个 frame 仍必须做批内矢量计算，不允许逐行
  Python 处理；runner 会按公告日暂存分片、历史年块/热年日文件流式归并，并在
  完成后原子替换目标目录。当前该形态只支持全量 `build --force`。
- 运行: `MatrixRunner().run(MyMatrix)` 或 `.venv/bin/python3 -m quant_core.matrix build <matrix_name>`。

## 自由实现: 覆盖 build() + DuckDB 查 raw + PIT 契约 (2026-09-09)

声明式装载够用的场合就用声明式。但 raw 层改成**聚源原表镜像**后 (见
[[../agent/skills/data/gild/SKILL.md|gild SKILL]]), 一张业务宽表往往要 JOIN 几张原表
才能拼出来 —— 行情表只有 `InnerCode`, 证券代码在 `SecuMain`, 枚举值在 `CT_SystemConst`。
这类场景走**覆盖 `build()` 的自由实现**。

### 三件套

```python
class MyMatrix(BaseMatrix):
    matrix_name = "gild_cn_eq_stock_close"
    source = "gild"
    dependencies = (".data/raw/gild/QT_DailyQuote", ".data/raw/gild/SecuMain")

    def build(self, ctx):
        # ① ctx.sql(): DuckDB 直接查 raw parquet, 每个关键字参数注册成一张可查的表
        df = ctx.sql("""
            SELECT s.SecuCode, q.TradingDay, q.ClosePrice
            FROM quote q JOIN secu s ON q.InnerCode = s.InnerCode
            WHERE q.ClosePrice IS NOT NULL AND s.SecuCategory = 1
        """, quote="gild/QT_DailyQuote", secu="gild/SecuMain")

        # ② ctx.to_pit(): 长表 → MultiIndex(ann_date, biz_date) × symbol
        return ctx.to_pit(df, symbol="SecuCode", value="ClosePrice",
                          ann_date="TradingDay")
        # ③ 落盘前自动过 PIT 契约校验, 不合规直接报错, 不会写进 .data/matrix
```

- **`ctx.sql(query, **tables)`** — 目录 → 该目录所有 parquet (`union_by_name=true`,
  跨年列不一致也能读); 单文件 → 那个文件。DuckDB 对 parquet 做谓词下推和 hash join,
  比"先 `load_raw` 几张全表再 pandas merge"省一个量级的内存。
  **DuckDB 只是取数手段, 不是一层** —— 它返回长表, 落盘前必须成形。
- **`ctx.to_pit(df, ...)`** — `biz_date` 省略即等于 `ann_date` (行情类);
  财报类传 `ann_date="InfoPublDate", biz_date="EndDate"`。
  同键多行按 `agg` 归并 (默认 `last` = 同一可见日多次修订取最后一次)。
- 仍可用原有的 `ctx.load_raw(dep)` / `ctx.load_matrix(name)` / `ctx.iter_raw_batches(...)`。

### PIT 契约是硬门 (`quant_core/matrix/pit_contract.py`)

`builder._build_frame` **不做任何格式转换, 拿到什么写什么**。所以覆盖 `build()` 的
自由实现是唯一能产出坏 matrix 的路径 —— 2026-09-09 之前这条路上只检查了
"是不是 DataFrame"和"非空"。坏 frame 会一路落盘, 直到消费端
`get_matrix(T=...)` 切出空结果才暴露, 中间隔了好几层。

现在 `execute_matrix` 在落盘前逐条校验:

| 检查 | 不过就报错的理由 |
|---|---|
| 2 层 `MultiIndex(ann_date, biz_date)` | 单 index / 长表都做不了 PIT 切片 |
| 两层都是 `datetime64` | 字符串日期比较会静默出错 |
| `ann_date` 无 NaT | `ann_date <= T` 对 NaT **恒为假**, 这些行永远取不到 = 静默丢数据 |
| `(ann_date, biz_date)` 不重复 | 同一可见日的同一业务日只能一行; 多口径拆成多个 matrix |
| `ann_date >= biz_date` | 公告日早于报告期 = 未来信息泄漏 |
| 列名不重复、不占用索引层名 | 后者说明 `reset_index` 后忘了 `set_index` |

三个逃生口 (类属性), **只在明确知道后果时用**:

- `pit_strict = False` — 整个关掉 (存量类迁移用); **事件长表类也用它** (拆股/分红/回购事件流 —— 回测引擎读取端按 `order_book_id` / `symbol` 列识别长表, 改成宽表会让除权事件静默失效)
- `pit_allow_nat_ann = True` — 上游确有瑕疵且要保真落盘 (store 有 NAT_DAY 哨兵)
- `pit_check_ann_ge_biz = False` — 预告类数据可能合法地公告早于报告期

测试见 `tests/matrix/test_pit_contract.py` (契约本身) 与
`tests/matrix/test_pit_gate_in_execute.py` (落盘拦截, 含"被拦住就不该留下任何产物")。

## wind 迁移收尾 (2026-09-18)

上一代 wind raw (`wind_legacy`) 已退役删除, 依赖它的 matrix 按用户裁定收敛为两类:

**保留并已迁到新原表镜像 (3 个类 / 6 个 matrix)** —— 全部 `--force` 重建过, 覆盖到 2026-09-14:

| matrix | 新上游原表 | 片数 / 列数 |
|---|---|---|
| `wind_cn_eq_index_mktinfo_1d_s_dq_{low,high,open}` | `wind/AIndexEODPrices` | 212 / 3,557 |
| `wind_cn_eq_index_mktinfo_1d_s_dq_preclose` | 同上 | 219 / 6,984 |
| `wind_cn_eq_index_wind_industries_mktinfo_1d_s_dq_close` | `wind/AIndexWindIndustriesEOD` | 294 / 5,732 |
| `wind_cn_eq_index_1d_s_dq_close` | 上面两张的并集 | 294 / 12,716 |

**已删除 (12 个类 / 65 个 matrix)** —— 类与产物都删了, 等消费侧真要用时再基于新 wind 原表镜像重建:

`legacy_whf_factors_daily` (28) · `cn_eq_stock_valinfo_1d` (9) · `cn_eq_stock_fininfo_pit` (6) ·
`cn_eq_stock_express_notice_pit` (5) · `cn_eq_stock_consensus_rolling_180d` (4) ·
`cn_eq_stock_consensus_rolling_legacy` (4) · `cn_eq_stock_profitnotice` (3) ·
`cn_fund_stock_portfolio` (2) · `cn_eq_index_wanda_1d` (1) · `cn_eq_stock_fininfo_events` (1) ·
`cn_eq_stock_profitexpress` (1) · `cn_eq_stock_repo` (1)

下游引用这些 matrix 的 7 个文件已就地加了说明 (factor/strategy 的 SPEC 与代码、
`matrix/gild/` 两个类)。

### 重建时必看的两条

**① 旧口径的列轴本身是错的, 不要照抄旧名字重建。** 上一代 raw 是按需求 JOIN/裁剪出来的,
`cn_eq_index_mktinfo_1d` 旧列轴 3,541 个指数里有 12 个在新原表镜像里根本不存在 ——
用户 2026-09-18 裁定: 那 12 个不知道怎么混进来的, 以前消费的就是错数据。

**② 过滤条件从导出层挪到了消费层, 不补就会静默变样。** 典型例子: 已删的
`cn_eq_index_wanda_1d` 声明自己是"单指数 matrix (881001.WI)", 但 loader 里一个过滤都没有 ——
因为旧 raw 在**导出时**就 `WHERE` 掉只剩这一个指数了。新的 `AIndexWindIndustriesEOD` 是整表
镜像 (5,732 个代码), 直接迁过去这个"单指数 matrix"会悄悄变成全行业指数矩阵且不报错。
重建任何一个旧 matrix 前, 先去 git 历史里看它对应的旧 export SQL 有没有 WHERE。

**③ `raw_dataset` 才是解析 raw 路径的字段。** 改了 `raw_cache_dir` 和 `ref=` 而没改
`raw_dataset`, build 仍会按旧 registry 条目找路径并报"raw 目录无 parquet"。新 wind 的
81 张表已入 raw_registry (`bin/build_raw_harness.py --source wind --emit-registry`),
名字形如 `wind_aindexeodprices`。

> raw_registry 里还留着 41 条指向旧 wind 数据集的条目 (`cache_dir = wind/cn_eq_*`),
> 那些目录已不存在 —— 属待清理项, 目前不影响已迁的 3 个类。

---

## 三步飞轮 (映射 auto-data)

| 阶段 | 动作 |
|---|---|
| forward | 写/改 `matrix/<source>/<dataset>.py` → `MatrixRunner` 构建 → 落 `.data/matrix` |
| align | `/auto-data:dq` 数据质检 + `/auto-data:align` 五方一致性 |
| backward | `/auto-data` §血缘更新流程 (data-pipeline-update) raw 更新后血缘增量; 经验沉淀 |

## 原子引擎与项目治理边界

- **原子引擎 (`agent/skills/data/matrix/scripts/`)**：严格保持源无关、零外部项目依赖，不收录 AQH 项目历史矩阵、`.data/raw` 管线或云库预设；任何同事拷贝整个 `matrix/` skill 即可独立使用。
- **项目治理 (`quant_core/matrix/` + `matrix/`)**：`matrix/<source>/*.py` 通过 `from quant_core.matrix import BaseMatrix` 接入本项目注册表与审计，**禁止** import `factor/` / `strategy/` 研究代码，或塞入特定研究项目的组合过滤/策略公式。

## 注册与状态管理

- **事实源**: `matrix/*.py` 类属性 (代码) → `MatrixClassRegistry.discover()` 发现 → StateIndex
  `scan_matrix()` 聚合 (matrix_class/owner_code/upstream) → `matrix_contract` 表 = 池侧回放契约
  (从 class 投影)。
- **class-first 分派**: `MatrixBuildExecutor.build(name)` 先查 `MatrixClassRegistry`, 命中走
  `MatrixRunner`, 未命中回退 registry 契约 (共存迁移, 存量 matrix 触碰即迁)。

## 目录纪律 / 操作规范 (给 agent + 人共读)

1. 动任何 `matrix/<source>/*.py` 前先读本 README + 该 source 已有 dataset 文件, 判断新建 vs 追加类。
2. 一个 matrix 对应一个全局唯一 `matrix_name`; 新增前确认不与既有 `.data/matrix` 产物 / 其他类重名。
3. 构建走 `MatrixRunner` / `-m quant_core.matrix build`, **不手写 parquet/md 路径**。
4. 消费走 `MatrixAdapter.get_matrix`, **不直接 `pd.read_parquet('.data/matrix/...')`**。

## 禁忌

- ❌ 在 `build()` 内 `df.to_parquet` / 手写 `.md` (必须 return frame 交 runner 落盘)。
- ❌ 直接 `pd.read_parquet` / `to_parquet` `.data/matrix` 做消费或构建。
- ❌ factor matrix 绕过 `build_factor_frame` (owner_code/rebuild_hint 会丢)。
- ❌ 在 matrix 类里做跨源融合 / 滚动统计 / 中性化等研究特征。
- ❌ 重复定义同 `matrix_name` (git 去重硬门, `MatrixClassRegistry` 会 raise)。
- ❌ **在 `build()` 内逐日/逐 bar/逐行循环** (`iterrows` / `.apply(axis=1)` / `.map(lambda)`) —
  matrix 构建是全量矢量计算 (pandas/numpy 面板操作一次成形), 逐 bar 防前视是 factor
  `execute_factor` 的事; 代码归一用 `normalize_symbol_series` (unique 值矢量化)。
  `MatrixFrameStream` 只放宽“整表同时驻留内存”，不放宽批内逐行禁令。
- ❌ `matrix_name` 用计算值 (f-string/拼接) — 必须是字符串字面量 (AST 分派/审计事实源依赖字面量)。
- ❌ 多产出类的 `outputs` 用生成式/推导式 — 必须类体内**内联展开** (逐项字面量调用, 如
  `outputs = (_make_output("name_a", ...), _make_output("name_b", ...))`), 产出名才能被
  AST 分派 (`resolve_matrix_class`) 与契约投影按名命中; 生成式声明的非主名会断供。

## 美股数据消费 — 唯一路径 (SPEC 0.3.41, 2026-09-03)

**分工** (用户 2026-09-03 裁定 "使用 gild 作为辅助工具清洗 FMP"):

| 职能 | 源 | 理由 |
|---|---|---|
| 身份 / 时序 / ticker 血统 / 价格校验 | **聚源 gild** | FMP 无证券类别字段、无永久证券 ID、ipoDate 是原始上市日而非主板上市日 —— 三者都无法在 FMP 内部根治 |
| 四价 / 成交量 / 分红 / 股权事件 → adjfactor | **FMP** | gild 的事件表只从 2016-12 起, 缺 2005-2016 共 11 年 |

### 下游只读池层 (`*_mdl_*`), 一律同 columns / 同 index / 同支持区间

| 用途 | matrix |
|---|---|
| 行情 OHLCV | `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}` — 清洗+校验后 **as-traded 名义价** |
| 复权因子 | `fmp_us_acs_eod_mdl_1d_total_return_adj_factor` — 自建 split × 自建现金分红 |
| 支持区间 | `fmp_us_acs_eod_mdl_1d_is_active` — 来自 gild 的 ticker 区间解析 |
| **回测: 建仓起点** | `fmp_us_acs_eod_mdl_static_ipo_date` |
| **回测: 强制清算日** | `fmp_us_acs_eod_mdl_static_delist_date` |
| 市值 | `fmp_us_acs_mkt_cap_mdl_1d_market_cap` — **只读诊断, 不得生成信号** (居中窗含有意前视) |
| 池成员 | `fmp_us_security_static_is_modelable` |

**复权在消费层做** (matrix 不做业务的事): `名义价 × total_return_adj_factor`。

### gild 工具层 (`matrix/gild/us_eq_stock_universe.py`)

| matrix | 内容 |
|---|---|
| `gild_us_eq_stock_1d_is_active` | 日度掩码 = 域 ∩ [ipo, delist] |
| `gild_us_eq_stock_static_{ipo,delist}_date` | 权威主板上市/退市日 |
| `gild_us_eq_stock_static_secu_category` | 74 普通股 (域内恒为 74) |
| `gild_us_eq_stock_ticker_lineage` | **ticker 转换字典** (未收束原始区间, 供追溯) |

域 = `secucategory == 74` ∩ `secumarket ∈ {76 AMEX, 77 NASDAQ, 78 NYSE}`。聚源**换交易所
即新建 innercode** (旧记录标终止、新记录从转板日起算, ISIN 关联), 所以主板过滤后的
`listeddate` 天然是主板上市日, OTC 时期在另一条记录里 (secumarket=460, 多用 F 后缀代码)。

ticker 区间解析一次处理**四类事件**: `1201 证券代码变更`切段 + `[ipo, delist]` 夹住 +
**同 ISIN 合并**(换交易所, 224 个 —— 不合并会把沃尔玛截到 154 bar) + **真复用取最长段**
(不同 ISIN, 280 个 —— 取末段会丢掉 ABX 上的 Barrick 而留 Abacus)。

> ADR **不在域内**。用户曾要求纳入后撤回: FMP 的 `us_acs_info` universe 在拉取阶段按
> `isAdr` 过滤掉 670 只, gild ADR 域 1,272 只里 1,107 只在 FMP 无任何行情。要纳入须先
> 补拉这批 FMP 价格; `ADR_CATEGORY` 常量已留好, 改一行即可开。

### gild 校验修复层 (`matrix/fmp/us_acs_gild_repair.py`)

`fmp_us_acs_eod_repaired_1d_{open,high,low,close,is_repaired}` —— 池层四价的上游。

**判据只能用收益, 不能用价位。** 两版价位判据都被证伪:

* **gild 的美股日行情是拆股回溯复权的** (其 README 那句"无复权信息"不准) —— FMP/gild
  比值台阶与 FMP 登记的拆股日精确对齐 (ON 10 @2014-03-11 · HUN 10 @2014-07-04 ·
  SGU 20 @2013-12-23)。裸价位判据把口径差当错误, 曾顶替池内 **311,704 bar (1.93%)** 后回滚。
* 用 FMP 自建 split 因子或"期望比值"抹平口径也不行 —— **FMP 登记的拆股集 ≠ gild 应用的
  拆股集**, 标记率反升到 12.2~12.5%。

现行: `|r_fmp|>30%` 且 `|r_fmp − r_gild|>25%` 且 `|r_gild|<15%`, 再排除 ±3 日内有登记拆股
且幅度匹配的 bar。实测 1,899 → 排除 92 → **1,799 bar / 102 只**; 修复只改被标记 bar 的
**收益** (用 gild 的收益重建, 锚在 FMP 首个有效价), 不动价位。BHAT 2022-08-18 由
**+853.61% → −4.64%**。

### 中间层可读但**不是消费入口** (保留只为溯源与重建)

`..._eod_nominal_1d_*` (清洗前) · `..._eod_clean_1d_*` (bar 级清洗, 全轴 7,659 列) ·
`..._distribution_1d_cash_dividend` · `..._mkt_cap_1d_*` 链 · `fmp_us_acs_eod_1d_close` ·
FMP security master/profile 静态轴 (身份判定职能已移交 gild, 仅供审计)。

> **为什么 `eod_clean` 不能原地收窄到池**: 它是池定义的输入 (→ liquidity → 身份轴 → 池),
> 收窄会成环。池层因此是独立的下游投影层。

### 不适用池契约的两类 (不是遗漏)

* `fmp_us_all_market_trading_calendar_1d_is_open` —— 交易日历, 无 symbol 维度 (它是池层 index 来源)
* `fmp_global_benchmark_*` (9 个) —— 指数基准, 与正股池是不同资产轴
* `fmp_global_multiasset_eod_1d_*` (5 个, 2026-11-16) —— 显式跨资产清单 (金银油铜/外汇/加密/韩港/美股 ADR), 混合交易日历, 不套正股池契约

### clean 链 R1 已关闭 (SPEC 0.3.41 裁定)

bar 层 R1 曾用 FMP `ipoDate` 做上市前截断并与 gild 掩码取交集。实测 R1 剔掉了
**252,451 bar / 1,137 只**在 gild 看来处于有效期内的数据 —— FMP 的 `ipoDate` 对
分拆 / 改名后的实体只登记**新实体**的挂牌日 (SNA 记 2017-03-02 而实际 1941-09-15 ·
AA 记 2016-11-01 而实际 1951-06-11 · IIVI 记 2020-07-02 而实际 1987 ·
CR 被从 1936-10-26 起削到 2023 起)。

**用户 2026-09-03 裁定: R1 关闭, FMP 只提供价格, gild 提供掩码。** 上市与退市边界自此
唯一来自 gild (`secucategory==74` 普通股 ∩ `secumarket ∈ {76,77,78}` 主板, 区间由
`1201 代码变更`事件切段并被 `[ipo, delist]` 夹取)。曾担心的"分拆前身拼接"问题由
**多链保留 + 逐 bar `chain_index`** 解决而非由 R1 解决: 同一 ticker 的多个互不相干主体
各自成链、各自带自己的 `[ipo, delist]` 端点, 消费端按 PIT 取值; 链间隔内 `is_active==0`
故价格为 NaN, 任何跨链特征窗都会被 `isfinite(window).all()` 门自动否决 (实测
`WEEKLY_LOOKBACK=150` 下跨链样本 0 个)。`drop_pre_listed` 在
`us_acs_quote_clean.py` 内恒 False, 结构与上述证据保留在注释中以备回溯。

### 已退役 (SPEC 0.3.38, 类代码同步移除)

`fmp_us_acs_info_static_{listed,delisted}_date` (与 `fmp_us_security_static_*` 重复的事实
源 —— 两者在 1,182 只交集上零分歧, 后者覆盖 5,375 只 vs 前者 1,194 只)、
`fmp_us_acs_float_static_*` 4 个、`fmp_us_security_profile_static_{cusip,isin}` (纯标识符,
零消费者)。需股本或标识符事实请回 `.data/raw/fmp/us_security_master_snapshot`。

**退役 matrix 的上游 raw 仍有一处受控入口** (SPEC 0.3.39): 退役的是 matrix, 不是
`.data/raw/fmp/us_acs_info` 这份 raw。它的快照 (as_of 2026-07-09) 比主表
(as_of 2026-08-31) 早, 带着 12 条主表退市目录这次没回的退市日。这 12 条由
`fmp_us_security_static_delisted_date` 的 `build()` 以**只补空**方式消费, 并经
G0-G5 守卫逐条裁定 —— 退市日挂在 **ticker** 上而 ticker 会被回收再分配, 12 条里
只有 5 条属于该 ticker 的当前占用者 (采纳 ECYT / KLR / LVTX / JVSA / SUSLX;
否决 ATTO / ARIA / CSRA 的 ticker 已被新主体占用、CIGL 是改名腾挪出的空档、
OXLCM 同发行人换发新证券、AGPXX 与 PMNT 判据不足)。守卫定义与逐条判据见
`matrix/fmp/us_security_master.py` 模块头, 回归门在
`tests/test_fmp_orphan_delisted_merge.py`。**不要因此复活退役的 matrix** —— 退市日
的唯一事实源仍是 `fmp_us_security_static_delisted_date`。

> 详细清洗规则、规模链条与数据集缺陷见
> [[raw/fmp/us_acs_eod/README|.data/raw/fmp/us_acs_eod/README.md]] 的
> 「可建模池 (universe) — 全局唯一口径」章节。
>
> ★ **残留缺陷 (日期精度, 不影响上述结构契约)**: OTC→主板转板日仍不精确 —— FMP 的
> `ipoDate` 对转板证券给的是 OTC 时代上市日 (PRTG 记为 2002-01-02 而实际 2021-02 登陆
> Nasdaq), 支持区间会把那段 OTC 历史算进来。两版 SEC Form 8-A12B 判据均已证伪并回退
> (按申报份数会把 1962 年上市的波音截掉 20 年; 按类别判定则 Yahoo 交叉验证 424/432
> 过度截断、gap 中位 5,597 天)。正确判据需申报正文 'Title of each class to be so
> registered' 或 CRSP 交易所代码历史, 待接入。

## 上下游

- **上游**: `.data/raw/<source>/` (raw dataset) + 其他 matrix (source_normalized/factor 依赖)。
- **下游**: factor / strategy / web —— 只经 `MatrixAdapter.get_matrix`, 不 import matrix/ 构建代码。

## 路线图

- **M0 框架**: `quant_core.matrix` BaseMatrix + MatrixRunner + MatrixClassRegistry + meta_sync ✅
- **M1 pilot**: raw_direct + raw_state 事件流 + factor-derived 各 1 个, 新旧产物数值对齐 ✅
- **M2 增量迁移**: 触碰即迁 (raw 更新 / factor 依赖的活跃 matrix 优先)
- **M3 全量收束**: 存量 matrix (含 remote_/whf_/mamba_ 归 derived) 全部 class 化 + contract 降级为投影
