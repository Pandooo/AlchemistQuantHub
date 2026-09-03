# ① Matrix 层 (matrix/)

> 导航: [[README|← 项目根]] · 消费入口 `quant_core.matrix.MatrixAdapter` · 底层 `quant_core.matrix`
> 平级子项目: [factor/](../factor/README.md) · [strategy/](../strategy/README.md)

## 用途

matrix 是 **raw 与 factor/strategy/web 之间的稳定基础数据协议层**。本目录 (`matrix/`) 是
matrix **构建代码的 class-base 事实源** —— 每个 matrix 由一个 `class XXX(BaseMatrix)` 声明式
注册, 写、用分离、过程可审计、git 去重。

- **git 层 (`matrix/`)**: 构建代码 (class 注册), 入 git, 按**数据源**组织。
- **数据池 (`.data/matrix`)**: 落地产物 (parquet + 4 节 .md), gitignore。
- **底层运行时 (`quant_core.matrix`, 2026-07-02 起统一模块; 旧 `quant_core.data.matrix` 为兼容 shim)**: `BaseMatrix` / `MatrixRunner` /
  `MatrixClassRegistry` / `MatrixBuilder` / form_handlers / md_generator —— matrix.py 只声明配方,
  落盘管线全部上收 quant_core。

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
matrix/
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

## 公共 vs 个人管线 (本层特有, factor/strategy 无)

matrix **不在项目目录区分公共/个人**, 靠 **git 生命周期 + 部署位置**区分:

- **个人 (研究阶段)**: 研究员在本地 workspace 增量写 matrix 类 → 本地构建验证。
  此阶段是本地未 merge 的类文件。
- **公共 (注册后)**: `git push` + MR → 合入公共池 → 公共 matrix 代码部署到**公共机器定时处理**。

因此 matrix 是基础资产, 用 **git 做版本管理 + 去重** (`MatrixClassRegistry` 强制 `matrix_name` 全局
唯一, 禁止重复定义)。转正 = 人把类从本地分支 push 上收, 非自动 promote。

## 为何单层 (与 factor/strategy 双层的差异)

factor/strategy 有 research→standard 双层, 因为 research **可能失败、非标、要迭代**。matrix 不同:
matrix **定义上就是"稳定标准数据资产"** —— 一个 pivot 要么正确要么错误, 没有 IC 阈值晋升过程。
所以 matrix 是 **代码 (`matrix/*.py`) → 数据 (`.data/matrix`) 一层映射**, 不设 research→standard 晋升。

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

## 三步飞轮 (映射 auto-data)

| 阶段 | 动作 |
|---|---|
| forward | 写/改 `matrix/<source>/<dataset>.py` → `MatrixRunner` 构建 → 落 `.data/matrix` |
| align | `/auto-data:dq` 数据质检 + `/auto-data:align` 五方一致性 |
| backward | `/auto-data` §血缘更新流程 (data-pipeline-update) raw 更新后血缘增量; 经验沉淀 |

## 与 quant_core 的依赖边界

- **单向依赖** `quant_core` (matrix.py 可 import `quant_core.matrix` 的构建
  工具, 如 `symbol_normalize`; 它是**平台构建代码**, 非 standalone factor.py)。
- **禁止** `quant_core` 反向 import `matrix/`; **禁止** matrix.py import `factor/` / `strategy/` 研究代码。
- **禁止**在 matrix 类里塞研究特征 / 策略公式 / 跨源融合 / 滚动统计 (那是 factor/strategy 的事)。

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

## 美股 (FMP) 数据消费 — 唯一路径 (SPEC 0.3.38, 2026-09-03)

FMP 美股原始数据质量差 (provider 复权链与自建事件因子在 428 只证券上矛盾、十进制尺度
错位、SPAC/ADR 混入、ticker 复用跨主体拼接), 已整体收敛到**一条自建清洗链 + 一个可建模
池投影层**。旧的 provider 复权链 35 个 matrix 已删除, 类代码一并移除, 不会被误重建。

### 下游只读池层 (`*_mdl_*`), 一律 6,053 列 × 5,445 交易日

| 用途 | matrix | 说明 |
|---|---|---|
| 行情 OHLCV | `fmp_us_acs_eod_mdl_1d_{open,high,low,close,volume}` | 清洗后 **as-traded 名义价**, 未复权 |
| 复权因子 | `fmp_us_acs_eod_mdl_1d_total_return_adj_factor` | 全收益后复权乘数 = 自建 split 因子 × 自建现金分红因子 |
| 支持区间 | `fmp_us_acs_eod_mdl_1d_is_active` | 1/0 掩码 = `[max(listedDate, 轴起点), delistedDate]` |
| 市值 | `fmp_us_acs_mkt_cap_mdl_1d_market_cap` | 同池同轴; **只读诊断, 不得用于生成信号** (居中窗含有意前视) |
| 池成员 | `fmp_us_security_static_is_modelable` | 静态 1/0, 池边界的机读事实源 |

**这一层的结构契约** (用户 2026-09-03 裁定 "所有给下游的日度市场数据集都应该长一样"):

- **同 columns** —— 池内 6,053 只, 每个日度产出一只不多一只不少
- **同 index** —— 同一条 5,445 天交易日轴
- **同支持区间** —— 每只标的有效期一律 `[max(listedDate, 轴起点), delistedDate]`, 由池层
  统一施加。实测四价与成交量的 NaN 掩码在全部 6,053 只上**逐字节一致**, 有效 bar 落在
  支持区间外的数量为 **0**
- **无空列** —— 池成员必须在支持区间内至少有一根清洗价格 bar

**复权在消费层做, matrix 不做业务的事情** (用户 2026-09-03 裁定): 需要复权价时自己算
`名义价 × total_return_adj_factor`; 平台不提供预复权 matrix。任何要算收益的地方都必须
先复权 —— 直接拿名义价算收益会把拆股跳变当成真实收益。

### 不适用池契约的两类 (不是遗漏)

- **`fmp_us_all_market_trading_calendar_1d_is_open`** —— 交易日历, 不是证券轴数据集;
  它是池层 index 的来源, 无 symbol 维度。
- **`fmp_global_benchmark_*`** (9 个) —— 指数基准 (^IXIC 等), 与美股正股池是**不同资产轴**,
  不在 6,053 只之内。不要试图把它们对齐到池的 columns。

### 中间层可读但**不是消费入口** (保留只为溯源与重建)

它们是全轴 7,659 列且未施加统一支持区间, **不得直接进因子或策略**:

```
eod_nominal (清洗前名义价)
  └─ eod_clean (清洗后名义价, 全轴) ─┬─ liquidity_static ─┐
                                      │   security_static ─┴─ 身份轴 clean
                                      │                          │
                                      └──────────────────────→ 可建模池
                                                                 │
                                                    eod_mdl_1d_* ┘  ← 下游入口
```

> **身份层剔除四类**: 未并购 SPAC (`industry == "Shell Companies"`) · provider 漏标的
> ADR / OTC 外国股 · 既薄又常无成交 · **优先股与 baby bond**。最后一类按 Nasdaq 第五位
> 字母约定判定 (`M`=第四优先股 / `N`=第三 / `O`=第二 / `P`=第一优先股 / `L`=杂项),
> 要求「后缀 + 同 CIK 发行人」两个事实; `L` 是歧义码 (ALPHABET 的 GOOGL 占用了它),
> 追加「清洗名义价中位 ≤ $28」面值上限才判 —— 优先股按 $25 面值发行且被赎回价压住,
> 只能自面值向下走。**不可用「窄幅 + 贴 $25」纯价格判据**: 实测会误伤次新股正股
> (ALH/SARO/AVBH 上市短、价格未展开, 看着同样像面值锚定)。

- `..._eod_nominal_1d_*` 清洗前名义价 · `..._eod_clean_1d_*` 清洗后全轴名义价与 split 因子
- `..._distribution_1d_cash_dividend` 名义现金分红 · `..._liquidity_static_*` 流动性判据
- `..._mkt_cap_1d_market_cap{,_repaired}` → `..._mkt_cap_clean_1d_market_cap` 市值链
- `fmp_us_acs_eod_1d_close` provider full close (仅剩市值链一个消费者)
- security master / profile 静态轴 (身份、上市/退市日、行业、公司名、CIK、ADR 标记)

> **为什么不把 `eod_clean` 原地收窄到池**: `eod_clean` 是**池定义的输入**
> (→ liquidity → 身份轴 → 池), 原地收窄会成环。故池层必须是独立的下游投影层。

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
