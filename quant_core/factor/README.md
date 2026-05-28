# quant_core.factor — 因子注册 + 计算 + 持久化脚手架

> 完整的因子研究运行时 (BaseFactor 单一范式, 严格逐 bar):
> 1. 定义 (BaseFactor + Dependency + calc(data) -> Series)
> 2. 注册 (FactorRegistry 扫盘 + StateIndex 聚合)
> 3. 计算 (execute_factor 逐日回放 + FactorRunner 端到端装配)
> 4. 持久化 (.data/cache 子目录式 parquet + meta.md 4 节)
> 5. 审计 (dependency_graph 循环检测 + validators 合规闸门)

P1 (LLM 不直接做计算) + P3 (cache 子目录式 + parquet) + P5 (research / standard 分层) + P8 (算子=公式) 的因子侧落地。

**前视防御** (P1 安全模型): 每个 bar T 的 calc 仅能看到 `[T - window + 1, T]` 的物理切片数据, 攻击面零 (见后文"BaseFactor.calc 唯一签名"章节)。

---

## 文件清单

| 文件 | 角色 | 关键导出 |
|---|---|---|
| `base.py` | 因子基类 (命令式, 唯一范式) | `BaseFactor` / `Dependency` / `FieldMeta` / `PostProcess` / `FactorMetadata` / `FactorDefinition` |
| `execute.py` | 求值底层 (逐日回放 + frequency 语义) | `execute_factor` |
| `runner.py` | **标准计算器** (端到端装配, Runner 子类) | `FactorRunner` / `FactorResult` |
| `backtest_contract.py` | **回测口径契约** (SPEC/研报显式参数解析, 禁止泛用默认) | `FactorBacktestContract` / `parse_factor_backtest_contract` |
| `low_frequency_backtest.py` | **低频 T+1 标准评价** (多头/基准/超额/多空净值与回撤) | `compute_low_frequency_backtest` |
| `leakage_audit.py` | **前视/时序审计** (score + forward_returns 产物检查) | `audit_factor_artifacts` / `audit_factor_timing` |
| `registry.py` | **因子注册器** (扫盘 + StateIndex) | `FactorRegistry` / `FactorEntry` / `load_factor_class` / `load_factor_classes` / `load_factor_module` |
| `validators.py` | 合规校验 (AST 安全 + 元信息 + 签名) | `validate_factor` |
| `templates.py` | 新建因子骨架单一源 (单 / 多因子模式) | `DEFAULT_TEMPLATE` / `MULTI_FACTOR_*` / `render_default_template` / `render_multi_factor_template` |
| `dependency_graph.py` | 依赖图 + SPEC.md 解析 + 循环检测 | `FactorDependencyGraph` / `CacheRef` / `parse_factor_spec_data_env` / `build_graph_from_registry` / `assert_factor_no_self_loop` |
| `standard_register.py` | 标准包依赖规范化 + StateIndex 管线注册 | `normalize_standard_dependency_spec` / `register_factor_to_pipeline` / `rebuild_pipeline_registry` |
| `ops/` | **算子公式库** (34 个 markdown, 无代码封装, P8) | `ops/catalog.yaml` + `ops/operators/*.md` |
| `__init__.py` | 统一导出 | 上述全部 |

---

## Skill 边界归属 (重要)

各 skill 调本模块的哪些组件、停在哪一步:

| Skill | Phase | 入口组件 | 结束边界 | 不做 |
|---|---|---|---|---|
| **factor-construct** | Phase 2 | `execute_factor(MyFactor, start, end, data_loader)` | 跑通 → 写 `exploration/_checkpoints.json` + `rounds/rN/_metadata.json` (shape/coverage smoke) | 不算 IC, 不写 `.data/cache/`, 不进 standard |
| **factor-backtest** | Phase 3 | **`FactorRunner.run(factor, ...)`** | `rounds/r{N}/factors/<FACTOR_CODE>/` 全套产物 + 顶层 BACKTEST_REPORT.md; 有 `strategy.py` 时 Phase B 走 `RQAlphaPlusRunner` 落 `strategies/` | 不对比 SPEC |
| **factor-align** | 条件触发 | 读 backtest 产出的 cache (不调 FactorRunner) | ALIGN_REPORT.md (七层对比: 参数/实现/拟合/结果/引擎/经验) | 不算因子值, 不重跑 |
| **factor-standard** | 入库 | FactorRegistry + StateIndex | `factor/standard/<cat>/<name>/v{N}/` 当前包 (`factor.py`) + StateIndex 聚合 | 不手写 cache 路径 |

调用层级:

```
factor-construct  →  execute_factor()                     ← 函数级, 算因子值
factor-backtest   →  FactorRunner.run()                   ← runner 级, 含 execute + scorer + round 产物
factor-align      →  pd.read_parquet(cache/*.parquet)     ← 只读 cache, 不重算
factor-standard   →  FactorRegistry.discover() + StateIndex  ← 入库时调
```

> **边界提示**: factor-backtest 的硬任务是 `FactorRunner` 因子值/IC/分组; 仅当 round 下存在 `strategy.py` 时, Phase B 才调用 strategy 域的 `RQAlphaPlusRunner` 做配套策略复现。

---

## 因子完整链路 (端到端)

```
factor/standard/<cat>/<name>/v{N}/             ← 因子源 (research 同构)
└── factor.py        BaseFactor 子类 (类属性含 factor_code / category / style 等元信息)
        ↓
quant_core.factor.FactorRegistry           ← 扫盘 + 索引 + StateIndex 注册 (派生不手改)
        ↓
quant_core.factor.standard_register        ← factor.py dependencies → matrix_inputs / upstream_factor_codes 分离
        ↓
quant_core.factor.dependency_graph         ← StateIndex + factor.py → graph → assert_no_cycle / topological_order
        ↓
quant_core.factor.FactorRunner (Runner 子类)
├── _validate_self_loop                    ← 轻量自环检测 (per-run, 不构图)
├── execute_factor                         ← BaseFactor 严格逐 bar (物理切片 [T-window+1, T])
│   └── data_loader (MatrixAdapter 默认走 spec.matrix_name)
├── scorer.ic_score                        ← spearman IC (多 horizon)
├── scorer.grouping_test                   ← 分组净值 + 多空 spread + 单调性
└── scorer.ir_score                        ← IC 序列 IR
        ↓
quant_core.factor.low_frequency_backtest   ← 低频 T+1 标准净值/回撤/分组收益
quant_core.factor.leakage_audit            ← 前视/乱序/forward return 产物审计
        ↓
{paths.cache.factor}/{style}/{factor_name}/ ← standard P3 子目录式 cache (parquet)
├── score.parquet                因子值矩阵 (date × symbol)
├── ic.parquet                   IC 时序 (各 horizon 一列)
├── groups_<h>d.parquet          各 horizon 分组净值
├── meta.json                    机读摘要 (summary / shape / ic_mean / ir / spread)
└── meta.md                      人读 4 节 (元信息 / 数据规模 / 指标表 / 时间戳)
```

---

## 类层级

```
quant_core.runtime.Runner (ABC)
        └── FactorRunner (factor/runner.py)
                ├── 默认 user="default", factor_name=None, close_field="close", adj_factor_field=None
                ├── run(factor: type[BaseFactor], *, start, end, ids, universe, horizons, n_groups, entry_lag, ...) -> FactorResult
                └── last_result -> FactorResult

BaseFactor (factor/base.py)
        ├── factor_code / name / author / version / category / market / frequency / description  ← 类属性元信息
        ├── dependencies = (Dependency(field, window), ...)
        ├── inject_universe / universe  ← 可选: 给模型类因子注入运行时 index members view
        └── calc(data, *, data_meta=None) -> Series  ← 必返 pd.Series; data_meta: dict[str, FieldMeta] (可选, resample 元信息)
```

---

## BaseFactor.calc 唯一签名 (★ 安全模型)

**calc 必须返回 `pd.Series`** (该日截面: index=symbol, values=因子值)。返 DataFrame 或其他类型 → `TypeError` 拒绝执行。

**签名**: `calc(self, data)` 或 `calc(self, data, *, data_meta=None)` — 二者均合法, `validate_factor` 同时接受。

`FactorRunner.run(..., universe=...)` 会把 universe 解析为运行时 `date × symbol`
PIT membership 面板。执行器允许 runner 先用区间内成员并集加载 matrix，但每个
bar T 调 `calc()` 前会按 T 日 membership **物理裁剪 columns**，未来才上市或未来才
进入指数池的 symbol 不会出现在历史窗口形状里。标准指数池优先走
`gild_cn_eq_stock_universe_1d_{pool}_member` 单池 membership matrix，缺失时才回退
gild 指数成分区间 view；`Universe.all_market()` 优先走
`ricequant_cn_eq_stock_universe_1d_all_market_member`，缺失时用
`ricequant_cn_cs_basicinfo_listed_date` 构造全 A 历史上市 mask。

模型类因子若声明 `inject_universe=True`，`execute_factor` 会在
`data[MODEL_UNIVERSE_FIELD]` 额外注入同一份运行时 membership 面板的窗口切片。
该面板只作为运行时上下文传给因子，不作为 `Dependency` 暴露；ST、停牌、上市满
N 日等每日样本过滤仍应由因子自己的依赖和 mask 处理。

| 形态 | 示例 | 说明 |
|---|---|---|
| ✅ 推荐: `.iloc[-1]` 取截面 | `return data["close"].iloc[-1] / data["close"].iloc[0] - 1` | 算窗口尾日 / 窗口首日 - 1 |
| ✅ 向量化中间步骤后 `.iloc[-1]` | `return data["close"].pct_change(20).iloc[-1]` | 内部可用向量化, 输出仍是截面 Series |
| ✅ 需要 resample 元信息 | `def calc(self, data, *, data_meta=None)` | data_meta 含各字段原始频率/index (详见下文) |
| ❌ 返 DataFrame | `return data["close"].pct_change(20)` | TypeError; 让 AQH 逐 bar 调 calc, 不是 calc 自己生成所有日期 |

### data_meta — 数据侧属性 (★ 2026-05-20)

`execute_factor` 在数据准备阶段自动收集各字段的 resample 元信息, 通过 `data_meta: dict[str, FieldMeta]` 传递给 calc。**向后兼容**: 旧签名 `calc(self, data)` 不受影响, 框架通过 `inspect.signature` 自动检测是否传递。

**FieldMeta** (frozen dataclass, `quant_core.factor.base`):

| 字段 | 类型 | 含义 |
|---|---|---|
| `was_resampled` | `bool` | 是否经过频率变换 (非日频 → 日频) |
| `resample_method` | `str` | 变换方式: `"cq_ffill"` / `"sparse_ffill"` / `"calendar_fill"` / `"industry_dummy"` / `"pit_asof"` / `""` |
| `original_index` | `pd.Index \| None` | resample 前的原始 index (仅 was_resampled=True 时非空) |

**resample_method 值说明**:

| 值 | 来源 | 场景 |
|---|---|---|
| `cq_ffill` | execute.py CQ 模式 (len ≤ 200 自动识别非日频) | 季度/年度 matrix → ffill 到日频日历 |
| `sparse_ffill` | Dependency(sparse_ffill=True) | 稀疏 OTV → 日历 dense ffill |
| `calendar_fill` | Dependency(calendar_fill_value=...) | ST/停牌等日频状态矩阵 → 主日历 reindex 后按“缺失即默认值”补齐 |
| `industry_dummy` | Dependency(as_industry_dummy=True) | OTV → OOTV one-hot + reindex |
| `pit_asof` | Dependency(pit_anchor=...) (deprecated) | 季度/年度 → asof 日频 |
| `""` | 未 resample | 日频原生字段 |

**典型用法**: calc 内按需还原非日频数据的原始频率:

```python
def calc(self, data, *, data_meta=None):
    close = data["close"]          # 日频, 未 resample
    eps = data["quarterly_eps"]    # 被 cq_ffill 到日频

    if data_meta:
        eps_meta = data_meta.get("quarterly_eps")
        if eps_meta and eps_meta.was_resampled:
            # 还原原始季度 index, 只取真实观测值
            real_mask = eps.index.isin(eps_meta.original_index)
            eps_original = eps.loc[real_mask]
            # ... 在原始频率上做季度增长率计算 ...

    return close.iloc[-1] / close.iloc[0] - 1
```

### 前视防御

- AQH 在调 calc 前**物理切片** `data[field]` 到 `[T - window + 1, T]`, calc 物理上看不到 T+1 之后任何数据 (红队验证: `.iloc[+N]` 抛 IndexError, `.loc[未来日期]` 抛 KeyError)
- `validators.validate_factor` 静态扫描 `.shift(<负数>)` 警告
- 评估阶段 (IC / forward_return) 故意用未来收益, 不是 calc 阶段 — 不算前视

### 性能备忘 (P1 待办)

如果未来观察到性能瓶颈, 可在 `execute.py` 内引入并行逐 bar (multiprocessing/ThreadPool); calc 是纯函数则可自由并行, 语义不变 / 攻击面不变. 当前单线程逐 bar 即可应对 alpha 阶段全部因子 (250 bars × 几千 symbols × 20 因子量级).

---

## frequency 语义化 (★ execute.py)

`BaseFactor.frequency` 控制因子值的计算频率, 非 rebal_date 的因子值在最终 DataFrame 中为 NaN (消费者自行 ffill):

| frequency | 调 calc 频率 |
|---|---|
| `D` / `1d` / `daily` / `""` / `None` | 每个交易日 (默认) |
| `W` / `1w` / `weekly` | 每周末交易日 |
| `2W` / `biweekly` / `10d` | 每 10 个交易日 |
| `M` / `1mo` / `monthly` | 每月末交易日 |
| `Q` / `1q` / `quarterly` | 每季末交易日 |
| `Y` / `1y` / `yearly` | 每年末交易日 |

---

## cache 事实源

```
.data/cache/
├── factor/<style>/<factor_name>/       ← standard 用户视角 cache (子目录式, 多 indicator)
│   ├── score.parquet
│   ├── ic.parquet
│   ├── groups_<h>d.parquet
│   ├── meta.json
│   └── meta.md
└── <user>_factor_<name>/               ← research/ad-hoc legacy cache
```

standard 因子值以 `factor_standard` pipeline 产出的第三层 cache 为唯一事实源。
`FactorRunner` 不维护独立 replay cache, 避免同一因子值出现双事实源和双重失效逻辑。

## 回测口径显式化 (★ 2026-05-24)

`FactorRunner.run()` 不再提供泛用 `horizons` / `n_groups` 默认值。调用方必须从研究报告或 SPEC 显式传入:

- `horizons`: 未来收益窗口。例如报告写 T+1 收盘到 T+11 收盘, 则传 `horizons=(10,)`
- `entry_lag`: 建仓延迟。标准低频因子策略为 T 日得到因子, T+1 建仓, 因而 `entry_lag=1`
- `n_groups`: 分层组数。例如用户裁决 20 组则传 `n_groups=20`
- `adj_factor_field`: 若收益评价需要复权, 必须传入复权因子 matrix, 避免用未复权 close 计算收益

这样做是为了避免把通用默认 `21/63/126` 或 `10` 组误用到研报复现, 造成 IC/分组净值口径偏差。

回测流水线必须额外落地:

- `low_frequency_nav_{h}d.parquet`: 多头 / 等权基准 / 多头超额 / 多空的事件净值
- `low_frequency_drawdown_{h}d.parquet`: 上述净值对应回撤
- `low_frequency_group_summary_{h}d.csv`: 各组累计与年化收益柱状图数据
- `low_frequency_metrics_{h}d.json`: 低频标准指标
- `leakage_audit.json`: 时序/前视泄露审计结果；`FAIL` 必须视作 HARD suspect

模型类因子还必须在回迁结果时生成 `checkpoint_registry.json`, 记录每个数据集/模式/年度/seed 的权重文件和 manifest 覆盖，作为后续年度持续更新因子值的复现依据。

---

## dependency_graph 三层接口

按性能 / 用途分层 — 不要"用大锤砸小钉子":

| 层级 | 函数 | 用途 |
|---|---|---|
| 轻量 (per-run) | `assert_factor_no_self_loop(user, factor_name, cache_inputs, cache_outputs)` | FactorRunner 启动时跑, 检 cache_inputs ∩ cache_outputs == ∅ |
| 单因子 | `parse_factor_spec_data_env(spec_md_path)` | 抽 research SPEC.md 第 4 节 yaml 代码块, 返 `{matrix_inputs, cache_inputs, cache_outputs, ...}` |
| 完整 (audit) | `build_graph_from_registry(registry)` | 扫 StateIndex 所有 factor_standard 实体建完整图, 历史 `SPEC.md` 仅 fallback; 跑 `assert_no_cycle()` + `topological_order()`; **align skill 用** |

---

## 算子层 (ops/) — 纯公式文档 (P8)

`ops/operators/*.md` 共 34 个公式, 每个 4 节: 公式 + 描述 + 等价 pandas + 边界条件 + 数据飞轮记录。

agent 看公式自己在 `BaseFactor.calc` 内生成 pandas/numpy 代码, **不做代码封装**。`ops/catalog.yaml` 含:
- `categories` — 按 time_series / rolling / rolling_pair / cross_section / cross_section_neutralize / math / logic / financial / price_composite 分组
- `semantic_aliases` — pandas 语义 → 算子名映射 (agent 看研究员代码反查算子用)
- `new_operator_proposals` / `recent_additions` — 数据飞轮记录

---

## 用法示例

### 1. 注册器一键加载已有标准因子

```python
from quant_core.factor import FactorRegistry, FactorRunner
from quant_core.data import Universe

reg = FactorRegistry().discover()
entry = reg.get("MOMENTUM_1M", source="standard")  # 自动取最大 version + standard 优先

runner = FactorRunner(user="lty", factor_name="momentum_1m")
result = runner.run(
    factor=entry.factor_cls,
    start="2024-01-02", end="2024-08-30",
    universe=Universe.custom(["000001.SZ", "600000.SH", ...]),
    horizons=(1, 5, 20),
    n_groups=10,
    entry_lag=1,
)
# result.factor_values / result.ic / result.ir / result.groups / result.coverage_series / result.cache_paths
```

### 2. StateIndex 聚合 (派生不手改)

```python
from quant_core.state_index import query
entities = query.list_entities(entity_type="factor_standard")
# → StateIndex 聚合所有 standard 因子实体 (按 category/code/version 排序)
```

### 3. 完整依赖图审计 (align skill 用)

```python
from quant_core.factor.dependency_graph import build_graph_from_registry

graph = build_graph_from_registry(reg)
graph.assert_no_cycle()           # 抛 FactorDAGError 若有循环
order = graph.topological_order() # 拓扑序: 上游因子在前
```

### 4. 新建因子骨架 (factor-construct skill 用)

```python
from quant_core.factor import render_default_template, validate_factor

source = render_default_template(
    factor_code="MY_FACTOR", factor_name="我的因子",
    author="panyue", category="MOMENTUM", market="CN_STOCK",
    frequency="D", description="...",
)
# 写到 factor/research/<user>/<name>/factor.py 后:
from quant_core.factor.registry import load_factor_class
cls = load_factor_class(path)
errors = validate_factor(source, cls)  # AST 安全 + 元信息 + 签名
assert not errors, errors
```

### 5. 多因子模式 (单 factor.py 多 Factor 类)

```python
from quant_core.factor import render_multi_factor_template, load_factor_classes

source = render_multi_factor_template(
    factor_specs=[
        {"class_name": "Factor",    "factor_code": "MOM_20", "factor_name": "20日动量", "category": "MOMENTUM", "frequency": "D", "description": "..."},
        {"class_name": "MomSlow",   "factor_code": "MOM_60", "factor_name": "60日动量", "category": "MOMENTUM", "frequency": "D", "description": "..."},
    ],
    author="panyue", market="CN_STOCK",
)
# load_factor_classes(path) 取出所有子类, 主类 Factor 排首
classes = load_factor_classes(path)
```

---

## quant_core.factor 模块对照

| 模块 | 职责 |
|---|---|
| `runner.FactorRunner` | 端到端因子执行: 逐日 calc + 多 horizon IC + 分组 + 标准结果对象 |
| `execute.execute_factor` | BaseFactor 严格逐 bar 物理切片, calc 必返 Series; 自动收集 FieldMeta (resample 元信息) 传递 data_meta |
| `data.adapter.MatrixAdapter` (loader) | matrix-only 数据访问入口 (含 PIT 重采样能力, 2026-05-12 后) |
| `registry.load_factor_module` / `load_factor_class` | 动态 import factor.py, 不污染 sys.modules |
| `data.materialization.materialize` | matrix 物化为热 parquet 缓存 |
| `data.universe.Universe.members_for_date(s)` | matrix-only 股票池, 成员 matrix 落地后激活 |
| `factor.ops/operators/*.md` (34 个公式) | 算子=公式文档 (P8); agent 看 markdown 在 calc 内手写 pandas |

---

## 操作规范

1. **deterministic 计算走 runner** (P1) — LLM 不直接做计算; FactorRunner 端到端装配
2. **cache 必须 parquet, 子目录式** (P3) — standard cache root 从 `config/settings.yaml` 的 `paths.cache.factor` 派生; research/ad-hoc cache 才使用 `runtime.cache_dir.factor_cache_dir(user, name)`
3. **算子写公式不写代码** (P8) — 新算子在 `ops/operators/` 加 markdown + catalog.yaml 同步
4. **standard 入库必经 align hard gate** (P5) — 审计状态写入 StateIndex
5. **跨 plugin 不直接调** — factor 的输出对外只通过 standard 包 + matrix 引用
6. **BaseFactor 是唯一因子范式** — 不要再设计 / 引入 DAG / Node / OpNode 等结构
7. **calc 签名向后兼容** — `calc(self, data)` 和 `calc(self, data, *, data_meta=None)` 均合法; 框架自动检测并传递 data_meta

---

## 禁忌

- ❌ 跳过 FactorRunner 直接读 cache 当成"计算"
- ❌ 重新维护 `_replay` / ReplayCache 作为独立因子值事实源
- ❌ standard 因子 factor.py 类属性 + StateIndex 依赖记录不完整 (缺 matrix_inputs / upstream_factor_codes / audit_status)
- ❌ 算子写成 Python class (必须是 markdown 公式)
- ❌ 在 quant_core.factor 写具体因子业务 (那是 factor/standard/ 的事)
- ❌ 重新引入 DAG / Node / 算子重载 — 单一范式优先简单性

---

## 路线图 (factor 侧)

- ✅ 持久化全切 parquet (cache + materialization) + validators / templates + FactorRunner 装配
- ✅ 逐日回放 + Universe 接 matrix + 注册器 + 官方 factor cache + meta.md 4 节
- ✅ QUALITY_SCORE 复合因子入 standard + dependency_graph 三层接口
- ✅ 严格逐 bar 物理切片 (前视攻击面零) + validators AST 检测 `.shift(<负数>)`
- ✅ 标准池成员 matrix 落地 (gild_cn_eq_stock_universe_1d_{csi_all,hs300,csi500,csi1000}_member + ricequant_cn_eq_stock_universe_1d_all_market_member) + Universe 按日切片激活
- ⬜ standard cache 第三层全量刷新 (factor_standard pipeline 跑 standard 因子, 真实 score/IC/groups/coverage)
- ⬜ research → standard promote 自动化 (factor-standard skill)
- ⬜ 并行逐 bar (multiprocessing/ThreadPool) — 性能优化, 语义不变 / 攻击面不变, 按需启用
