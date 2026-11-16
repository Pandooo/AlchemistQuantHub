# quant_core.factor — 因子注册 + 计算 + 持久化脚手架

> 完整的因子研究运行时 (BaseFactor 单一范式, 严格逐 bar):
> 1. 定义 (BaseFactor + Dependency + calc(data) -> Series)
> 2. 因子类发现 (FactorClassRegistry 扫盘加载 + StateIndex 聚合)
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
| `functional.py` | 装饰器因子形态 (`@factor_def` 纯函数 → `type()` 动态生成 BaseFactor 子类, 双形态之 function, 单一执行路径) | `factor_def` |
| `execute.py` | 求值底层 (逐日回放 + frequency 语义) | `execute_factor` |
| `runner.py` | **score 标准计算器** (逐日 score + universe 标准化, Runner 子类) | `FactorRunner` / `FactorScoreResult` / `FactorResult` |
| `backtest.py` | **score 后分析入口** (统一 score 文件 → 标准回测产物; forward returns / IC / 分组 / 覆盖率 / staggered); 分组 NAV 执行层按 `FactorScoreBacktestParams.engine` 路由: `rqalpha` (默认, `rqalpha_group_backtest`) / `lightbacktest` (`quant_core.lightbacktest`, 秒级); `constraints` (optimistic/corporate_actions/realistic/dict) 两引擎共用 | `run_score_backtest` / `FactorScoreBacktestParams` / `compute_forward_returns` / `build_staggered_backtest` / `rank_ic_series` / `coverage_frame` |
| `charts.py` | **标准 score 回测图表入口** (标准 DataFrame 产物 → `charts/*.png`) | `render_score_backtest_charts` |
| `leakage_audit.py` | **前视/时序审计** (score + forward_returns 产物检查) | `audit_factor_artifacts` / `audit_factor_timing` |
| `factor_class_registry.py` | **因子类发现/加载注册表** (扫盘 factor.py → BaseFactor class) | `FactorClassRegistry` / `FactorEntry` / `load_factor_class` / `load_factor_classes` / `load_factor_module` |
| `validators.py` | 合规校验 (AST 安全 + 元信息 + 签名) | `validate_factor` |
| `ast_decorator.py` | 双形态 AST 归一 helper (StateIndex scanner / ast_extractor / meta_sync / validators / verify_standard / web router 统一走它识别 function 形态, 纯 stdlib) | `find_factor_def_call` / `factor_def_keywords` / `find_factor_code` / `iter_factor_def_functions` / `is_factor_class` |
| `templates.py` | 新建因子骨架单一源 (单 / 多因子 / 装饰器模式) | `DEFAULT_TEMPLATE` / `MULTI_FACTOR_*` / `FUNCTION_FACTOR_TEMPLATE` / `render_default_template` / `render_multi_factor_template` / `render_function_factor_template` |
| `dependency_graph.py` | 泛化依赖图 + 循环检测原语 | `FactorDependencyGraph` / `CacheRef` / `FactorDAGError` |
| `dep_scan.py` | research 目录数据依赖发现 (compute 云打包 + handoff 研究交付共用)。**载荷** = 因子类 dependencies + AST 实际读取; **SPEC 只作咨询** (跨历史文档, 含退役与中间层, 不进载荷), 产出 spec_only / code_only 两向合约漂移 | `scan_research_deps_detailed` / `scan_research_deps` / `expand_brace_names` / `resolve_data_deps` / `dedupe_data_deps` |
| `standard_register.py` | 标准包依赖规范化 + StateIndex 管线注册 | `normalize_standard_dependency_spec` / `register_factor_to_pipeline` / `rebuild_pipeline_registry` |
| `ops_inline.py` | standard 入库 `ops/<user>` 个人算子内联 + handoff ops 模块闭包收集 | `inline_ops_imports` / `collect_ops_module_files` / `OpsInlineError` |
| `ops/` | **算子公式库** (34 个 markdown, 无代码封装, P8) | `ops/catalog.yaml` + `ops/operators/*.md` |
| `__init__.py` | 统一导出 | 上述全部 |

### 双形态与个人算子 (2026-07)

- **factor.py 双形态**: class (BaseFactor 子类) 与 function (`@factor_def` 装饰纯函数) 等价 — `factor_def` 经 `type()` 动态生成 BaseFactor 子类, 与 class 走同一逐 bar 执行路径。function 形态支持 positional 模式 (位置参数按 dependencies 声明顺序解包) / dict 模式 (单一 `data` 参数); keyword-only `data_meta` / `universe` 自动转发; `handle_artifacts` 不支持 (需要时用 class)。StateIndex entity 表以 `form` 列 (`"class"` / `"function"`) 区分两形态。
- **可解析字面量子集** (CP0 / standard 门禁强制, `validators._validate_factor_def_literals` 校验 + AST/runtime 依赖数对拍):

| 位置 | 约束 |
|---|---|
| 装饰器元数据 keyword (factor_code / category 等) | 必须 str 字面量或模块级 str 常量 |
| `dependencies` | 必须内联 Tuple/List 或模块级常量 Name |
| `masks` / `post_processing` 等 | 不受限 |

- **ops/&lt;user&gt; 个人算子**: 根目录 `ops/` (README + `__init__.py` 入 git, `ops/<user>/` gitignored, `bin/aqh init` 建骨架) 承载个人复用函数, research factor.py 可 `from ops.<user> import fn`。standard 入库由 `ops_inline.inline_ops_imports` 自动把被引函数/常量内联为同文件 helper (三方 import 合并去重); 不可安全内联 (类 / 被装饰函数 / re-export / `as` 重命名 / 通配 / 名字冲突 / 引用 quant_core) → `OpsInlineError` 要求手工处理, 宁拒绝不错内联; 产物残留 `from ops.` / `import ops` = P0 废包。handoff 打包经 `collect_ops_module_files` 携带被引 ops 模块闭包。

### 膨胀保护

`quant_core.factor` 只沉淀跨因子研究范式复用、且来自 `auto-*-*` plugin 工作流反复依赖的公共工具。新增能力前先检查能否合并进现有 runner / evaluator / class registry / standardization API；若只是某个 Web 页面、router、展示视图或轻编辑流程需要, 默认落在 `web/` 本地实现, 不上收进本包。只在至少一个非 Web 工作流也依赖、且能保持 P1/P3/P5/P7 契约稳定时, 才允许提升为本目录公共模块。

---

## Skill 边界归属 (重要)

各 skill 调本模块的哪些组件、停在哪一步:

| Skill | Phase | 入口组件 | 结束边界 | 不做 |
|---|---|---|---|---|
| **factor-construct** | Phase 2 | `execute_factor(MyFactor, start, end, data_loader)` | 跑通 → 写 `exploration/_checkpoints.json` + `rounds/rN/_metadata.json` (shape/coverage smoke) | 不算 IC, 不写 `.data/cache/`, 不进 standard |
| **factor-backtest** | Phase 3 | **`FactorRunner.run_many(...)` + `backtest.run_score_backtest(...)`** | `rounds/r{N}/factors/<FACTOR_CODE>/` 全套产物 + 顶层 BACKTEST_REPORT.md; 有 `strategy.py` 时走 strategy sidecar, 由 `RQAlphaPlusRunner` 落 `strategies/` | 不对比 SPEC |
| **factor-align** | 条件触发 | 读 backtest 产出的 cache (不调 FactorRunner) | ALIGN_REPORT.md (七层对比: 参数/实现/拟合/结果/引擎/经验) | 不算因子值, 不重跑 |
| **factor-standard** | 入库 | FactorClassRegistry + StateIndex | `.data/factor/code/<factor_code>/v{N}/` 当前包 (`factor.py`) + StateIndex 聚合 | 不手写 result 路径 |

调用层级:

```
factor-construct  →  execute_factor()                     ← 函数级, 算因子值
factor-backtest   →  FactorRunner.run_many() + backtest    ← 先算 score, 再按 SPEC 口径分析
factor-align      →  pd.read_parquet(cache/*.parquet)     ← 只读 cache, 不重算
factor-standard   →  FactorClassRegistry.discover() + StateIndex  ← 入库时调
```

> **边界提示**: `FactorRunner` 只产 `score.parquet` 与 score 覆盖率；IC、分组、forward returns、标准净值属于 `quant_core.factor.backtest` / skill 分析层。仅当 round 下存在 `strategy.py` 时, 才调用 strategy 域的 `RQAlphaPlusRunner` 做配套策略复现。

---

## 因子完整链路 (端到端)

```
.data/factor/code/<factor_code>/v{N}/           ← 因子源 (research 同构)
└── factor.py        BaseFactor 子类 (类属性含 factor_code / category / style 等元信息)
        ↓
quant_core.factor.FactorClassRegistry      ← 扫盘 factor.py + 加载 BaseFactor class (内存索引)
        ↓
quant_core.factor.standard_register        ← factor.py dependencies → matrix_inputs / upstream_factor_codes 分离
        ↓
factor standard/backtest skill scripts     ← StateIndex + factor.py/SPEC.md → graph → assert_no_cycle / topological_order
        ↓
quant_core.factor.FactorRunner (Runner 子类)
├── execute_factor                         ← BaseFactor 严格逐 bar (物理切片 [T-window+1, T])
├── target universe 标准化                  ← 显式 universe / factor.py:universe / 上游 factor 继承
│   └── 成分缺失时 **不再静默退回全域** (2026-09-09): 见下方「目标池降级契约」
└── data_loader (MatrixAdapter 默认走 spec.matrix_name)
        ↓
quant_core.factor.backtest                 ← IC / 分组 / forward returns / staggered / 标准 score 回测
quant_core.factor.leakage_audit            ← 前视/乱序/forward return 产物审计
        ↓
{paths.cache.factor}/{style}/{factor_name}/ ← standard P3 子目录式 cache (parquet)
├── score.parquet                因子值矩阵 (date × symbol)
└── meta.md                      人读 lineage / 数据规模 / 覆盖率 / 时间戳
```

---

## 目标池降级契约 (2026-09-09)

`load_target_universe_frame(context, score_index, *, columns=None, strict=False)` 对
「拿不到成分」区分两种语义, 不再一律静默返回 `None`:

| 情形 | 含义 | 行为 |
|---|---|---|
| `context is None` | 调用方**未指定**目标池 | 返回 `None`, 不告警 (正常, 不施加池约束) |
| `context` 非 None 且成分 matrix 不可用, `strict=False` (默认) | 指定了池却拿不到 | 返回 `None` + **`RuntimeWarning`** |
| 同上, `strict=True` | 同上 | 抛 `FileNotFoundError`, 点名 pool 与 matrix_name |

**为什么保留默认返回 `None`**: `data/pipeline/sources/factor_standard/pipeline.py` 有两处
调用**依赖**该返回值生成自己的 `universe matrix missing` 告警字段, 改成默认抛错会打断
standard 因子回测网格。故按「静默更新 + 向前兼容」只加告警与可选严格开关。

> **回归背景**: 历史实现吞掉 `FileNotFoundError` 静默降级。2026-09-09 实测: 全域 /
> 沪深300 / 中证500 三个目标池跑出**逐字节相同**的 `long_nav.parquet` (md5 一致),
> 而各自 `params.json` 仍如实记着 `universe: hs300` / `csi500` —— 失败完全不可见。
> 根因是 resolver 默认解析到 gild 源成分 matrix, 而 gild 当时只建了 csi800/csi1000/
> csi2000/csi_all, 独缺 300 与 500 (已补建)。
>
> 本地回归验证 5 例: 未指定池 / 指定池且成分可用 / 指定池但成分缺失 (默认告警 + `strict=True` 抛错)
> / 空 score_index。测试脚本按仓库纪律只落本地 `tests/`, 不入 git (见 CLAUDE.md 测试脚本目录纪律)。

## 类层级

```
quant_core.runtime.Runner (ABC)
        └── FactorRunner (factor/runner.py)
                ├── 默认 user="default", factor_name=None, close_field="ricequant_cn_eq_stock_quote_1d_close", adj_factor_field=None
                ├── run(factor: type[BaseFactor], *, start, end, ids, universe, ...) -> FactorScoreResult
                └── last_result -> FactorResult

BaseFactor (factor/base.py)
        ├── factor_code / name / author / version / category / market / frequency / description  ← 类属性元信息
        ├── dependencies = (Dependency(field, window), ...)
        ├── inject_universe / universe  ← 可选: 给模型类因子注入运行时 index members view
        └── calc(data, *, data_meta=None) -> Series  ← 必返 pd.Series; data_meta: dict[str, FieldMeta] (可选, resample 元信息)
```

---

## BaseFactor.calc 唯一签名 (★ 安全模型)

**BaseFactor 结构冻结**: 未经用户明确指令和审核意见, agent 严禁修改
`BaseFactor` 的结构、生命周期、调度入口或返回值契约。任何新增基类方法、
快捷 hook、panel 级执行分支或绕开逐 bar `calc()` 的能力, 都会影响因子、
standard 入库、回测、cache 和 StateIndex 等全链路, 必须视为重大项目变更。

**逐 bar `calc()` 是量化金融因子计算的最佳实践**: 它是效率与正确率的平衡点,
也是 AQH 防止前视风险的核心机制。性能问题只能在不改变 `BaseFactor`
语义的前提下, 在执行器内部做等价优化; 不得为提速修改基类契约或让
factor.py 自行生成整段因子面板。

**calc 必须返回 `pd.Series`** (该日截面: index=symbol, values=因子值)。返 DataFrame 或其他类型 → `TypeError` 拒绝执行。

**签名**: `calc(self, data)` 或 `calc(self, data, *, data_meta=None)` — 二者均合法, `validate_factor` 同时接受。

`FactorRunner.run(..., universe=...)` 会把 universe 解析为运行时 `date × symbol`
PIT membership 面板。执行器允许 runner 先用区间内成员并集加载 matrix，但每个
bar T 调 `calc()` 前会按 T 日 membership **物理裁剪 columns**，未来才上市或未来才
进入指数池的 symbol 不会出现在历史窗口形状里。调用侧 universe key 仍使用
RiceQuant 指数代码，但标准指数池默认走 GILD
`gild_cn_eq_stock_universe_1d_*_member` 单池 membership matrix，
缺失时回退本地 `gild_cn_eq_index_members` 区间 view；`Universe.all_market()` 优先走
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
| `sparse_ffill` | Dependency(sparse_ffill=True) | 稀疏 OTV → 日历 dense as-of; `event_state_snapshot` 保留显式 NaN |
| `calendar_fill` | Dependency(calendar_fill_value=...) | ST/停牌等日频状态矩阵 → 主日历 reindex 后按“缺失即默认值”补齐 |
| `industry_dummy` | Dependency(as_industry_dummy=True) | 行业状态 → OOTV one-hot + as-of |
| `pit_history` | Dependency(preserve_pit_history=True) | 保留 MultiIndex(ann_date, biz_date), 每个 bar 按 `ann_date <= T` 保留可见历史后传给 calc |
| `pit_asof` | Dependency(pit_anchor=...) (deprecated) | 季度/年度 → asof 日频 |
| `""` | 未 resample | 日频原生字段 |

`Dependency(preserve_columns=True)` 适用于指数、宏观、市场基准等非股票截面输入。该依赖仍按日期窗口切片，但不会按当前股票 universe 裁列；默认 `False`，旧因子行为不变。因子输出的股票截面仍由首个普通依赖决定。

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

需要在 calc 内重建财报报告期序列的因子，应显式使用
`Dependency(..., preserve_pit_history=True)`。该模式不会把财报矩阵日频前填，
calc 收到的窗口仍是 `MultiIndex(ann_date, biz_date)`；执行器只按公告日
`ann_date <= T` 做 PIT 可见性截断，不用交易日窗口下界删掉旧公告版本。报告期过滤、
`last_n_q`、TTM 等业务逻辑由因子代码在窗口内按 `biz_date` 完成。

### 前视防御

- AQH 在调 calc 前**物理切片** `data[field]` 到 `[T - window + 1, T]`, calc 物理上看不到 T+1 之后任何数据 (红队验证: `.iloc[+N]` 抛 IndexError, `.loc[未来日期]` 抛 KeyError)
- `validators.validate_factor` 静态扫描 `.shift(<负数>)` 警告
- 评估阶段 (IC / forward_return) 故意用未来收益, 不是 calc 阶段 — 不算前视

### 性能备忘 (P1 待办)

如果未来观察到性能瓶颈, 可在 `execute.py` 内引入并行逐 bar
(multiprocessing/ThreadPool) 或其他语义等价优化; calc 是纯函数则可自由并行,
语义不变 / 攻击面不变。严禁通过新增 `BaseFactor` hook、整段 panel 计算入口
或 factor.py 自生成全期 DataFrame 来换取性能。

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

### 标准交易日历 (★ 2026-05-29)

`execute_factor` / `FactorRunner` / `factor.backtest` 的日频时间轴统一使用
RiceQuant 交易日历 matrix, 不再从依赖矩阵交集推断交易日:

| 地区 | matrix |
|---|---|
| `cn` | `ricequant_cn_all_market_trading_calendar_1d_is_open` |
| `hk` | `ricequant_hk_all_market_trading_calendar_1d_is_open` |
| `us` (2026-09-11) | `gild_us_all_market_trading_calendar_1d_is_open` (gild 美股行情日轴投影, 1990 起; 类 `matrix/gild/us_trading_calendar.py`) |

地区由依赖/价格 matrix 名中的 `_cn_` / `_hk_` / `_us_` 段或 `BaseFactor.market` 前缀
(`CN_STOCK` / `US_STOCK` ...) 自动识别, 未识别回退 `cn`; 同一次运行混用多地区会报错。
> ★ 2026-09-11 前 `us` 未登记, 美股因子被回退到 CN 日历: 每年丢约 16 个美股交易日
> (春节周 / 清明 / 五一 / 端午 / 中秋 / 国庆周) 并插入约 8 个空行 (美股假日), 274 日窗口只含
> 约 255 个真实交易日, 跨春节的日收益被并成多日收益, 月末信号日也按 CN 月末取。新增地区只需
> 登记同构日历 matrix, 不改执行器逻辑。**同一地区推断也决定 `Universe.all_market` 的全市场成员 matrix**
> (`ALL_MARKET_MEMBERSHIP_MATRIX_BY_REGION`: cn → 米筐 all_market_member, us → `gild_us_eq_stock_1d_is_active`);
> 2026-09-11 前美股因子传 `all_market` 会被 A 股成员表 reindex 成全 False, score 被 `frame.where(membership)` 整体抹成 NaN。
> `run_score_backtest` 的分组成员计划符号策略同样按地区取 (`quant_core.lightbacktest.schedule.SYMBOL_POLICY_BY_REGION`:
> us → 恒等策略; cn/hk → 引擎默认 A 股规则不变); 此前美股 score 列被 A 股后缀规则全部判无效, 两个引擎都跑出"IC 正常但全部分组净值恒 1.0"。
> 非日频字段的 `ffill`、
`sparse_ffill`、`calendar_fill`、回测调仓与持有期窗口都沿该地区标准交易日历对齐。
`month_end` / `week_end` 会先在完整交易日历上求官方月末 / ISO 周末，
再与 score 日期精确相交；如 score 截止在月中或周中，不会回退到该期最后一个可见日。

---

## cache 事实源

```
.data/cache/
├── factor/
│   └── <style>/<factor_name>/          ← standard 用户视角 cache (子目录式, 多 indicator)
│       ├── score.parquet
│       ├── analysis/<pool>/<raw|neutralized>/rebalance_<N>d/
│       └── meta.md
└── <user>_factor_<name>/               ← research/ad-hoc legacy cache
```

standard 因子值以 `factor_standard` pipeline 产出的第三层 cache 为唯一事实源。
`FactorRunner` 不维护独立 replay cache, 避免同一因子值出现双事实源和双重失效逻辑。

## artifact 手工调度通道

复杂模型因子可以通过 runner 的 artifact 通道接受脚本级手工调度, 例如只训练 checkpoint、只补某些年份、训练后再推理:

```bash
.venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py ... \
  --artifact train:2020 \
  --artifact infer:2021
python -m data.pipeline.sources.factor_standard.cli init RNN_DAY_UNI \
  --artifact train:2020 --skip-backtest
```

Python 侧等价入口:

```python
from quant_core.factor import BaseFactor, FactorArtifactResponse, FactorRunner

class MyModelFactor(BaseFactor):
    # Artifact commands:
    #   --artifact train:<year>  只训练指定年份 checkpoint
    #   --artifact infer:<year>  只推理指定年份 score
    def handle_artifacts(self, request):
        if "train" in request.commands:
            # factor.py 自己负责训练、写 checkpoint/manifest/progress
            return FactorArtifactResponse(skip_score=True, message="training done")
        return None

FactorRunner().run(MyModelFactor, start="2020-01-01", end="2020-12-31", artifact=["train:2020"])
```

约定:

- `--artifact COMMAND:VALUE` 可重复; runner 保留重复值顺序并以 `FactorArtifactRequest.commands` 传给 `factor.py`。
- 普通因子不需要覆盖 `handle_artifacts`; 没有手工调度需求时默认 no-op, 正常进入 score 计算。
- 有手工调度需求的 `factor.py` 必须在文件顶部注释声明接受的 command、value 语义、写入产物和是否 `skip_score`。
- hook 返回 `FactorArtifactResponse(skip_score=True)` 或 `{"skip_score": true}` 时, runner 不调用 `calc`, 调用方只记录 `artifact_result.json`, 不写新的 `score.parquet` / 不触发 backtest。
- artifact 通道只负责显式调度, 不替代 SPEC.7.4 的 runtime/checkpoint 声明; inference-only 模型仍需声明 `artifact_inputs`。

## factor post_process 原子算子 (★ 2026-06-03)

`quant_core.factor` 只公开可泛化的后处理原子步骤, 不承载具体业务流水线。旧版 `SINGLE_FACTORS_DAILY.py` 的五口径输出组合应写在对应 factor/pool 的业务层。

- `winsorize`: 传统均值 ±Nσ 去极值, 支持 `mode=drop|clip`。
- `mad_winsorize`: 对齐旧版 `mad_based_outlier`, 使用 `median ± sigma*MAD` 识别尾部, 并按排序把尾部线性压回 `tail_sigma` 到 `sigma` 区间。
- `standardize(method="zscore")`: 截面 zscore; `rank_pct` / `minmax` 仍保留。
- `neutralize(method="ols_residual")`: 连续变量 OLS 残差, 可配置 `fit_intercept`、`transform`、`standardize_field`。
- `neutralize(method="demean"|"group_zscore", as_industry_dummy=True)` / `industry_group_zscore`: 分类变量组内处理, 行业字段走 PIT 状态面板。

预定义常用原子步骤: `WINSORIZE_3SIGMA` / `MAD_WINSORIZE_3SIGMA` / `NEUTRALIZE_INDUSTRY_DEMEAN(field)` / `NEUTRALIZE_INDUSTRY_GROUP_ZSCORE(field)` / `NEUTRALIZE_SIZE_OLS(field)` / `STANDARDIZE_ZSCORE` / `STANDARDIZE_RANK`。

## score / analysis 边界 (★ 2026-05-28)

`FactorRunner.run()` 只负责 score 计算, 不接受 `rebalance_mode` / `rebalance_period` / `n_groups` / `entry_lag`。这些参数属于后续分析层, 调用方必须从研究报告或 SPEC 显式传给 `quant_core.factor.backtest.run_score_backtest()`:

- `rebalance_mode`: `month_end` 为官方月末信号、`week_end` 为官方周末信号、`fixed_interval` 为从首个有效 score 起的固定交易日间隔。默认仍为 `month_end`；严格周调仓必须显式使用 `week_end`，不能用 `fixed_interval=5` 代替。
- `rebalance_period`: 收益评价 horizon, 单位为交易日。`fixed_interval` 中它同时是调仓间隔且必填；`month_end` / `week_end` 中只决定 IC / forward-return horizon，不改变 calendar 调仓日，缺省分别为 21 / 5。例如 T 日 score、`entry_lag=1`、T+1 收盘到 T+11 收盘，则传 `rebalance_period=10`。
- `entry_lag`: 建仓延迟。标准低频因子策略为 T 日得到因子, T+1 建仓, 因而 `entry_lag=1`
- `n_groups`: 分层组数。例如用户裁决 20 组则传 `n_groups=20`
- `benchmark`: 默认名称为 `偏股混合基金指数`。显式传 `equal_weight` / `ew` 且未给 `benchmark_close` 时，引擎会用同一调仓日程和可投资池单独跑一条 RQAlpha 等权 NET 组合，不使用分组 NAV 均值代替。旧的非等权名称在缺基准数据时仍保持兼容 fallback 并写入 `warnings.json`。
- `executor`: 可选共享 `concurrent.futures.ProcessPoolExecutor`。默认 `None` 仍由每次调用独立创建 RQAlpha 进程池；显式传入时必须使用 `multiprocessing.get_context("spawn")` 且 `max_tasks_per_child=1`，否则在数据加载/任务提交前 fail-fast。多个互不重叠的 score 回测可共享全局任务队列，但每个 RQAlpha 子进程只执行一个任务，避免引擎全局状态跨回测污染；ThreadPool 与可复用进程池明确拒绝。
- `equal_weight_cache`: 可选的 batch-local `EqualWeightSingleFlight`。只对完整 `_RunSpec`（调仓计划、区间、universe、matrix root、目标仓位）逐项完全相同的显式等权基准复用同一个 Future；不持久化、不跨 coordinator 生命周期，也不复用候选自身的分组回测。默认 `None`，历史行为不变。
- `matrix_preload`: 可选、spawn-safe 的本机只读 mmap bundle v2 描述。批量研究由 coordinator 经 `MatrixAdapter.load_frame()` 对每张依赖 matrix 只读一次完整物理双索引帧，并另外调用 `semantic_metadata()` 固化 `index_nlevels/watermark/event_state_snapshot/non_pit/non_pit_warning`；逐帧 `frame_source_identities` 与 `frame_semantics` 在 manifest/descriptor 中严格分离。worker attach 时缺任一语义、语义与物理索引不符或 identity 不匹配均直接失败，禁止回退远端 matrix 存储；non-PIT warning 在磁盘与 preload 路径一致发出。逐 bar 行情仍调用 `get_matrix(T=当前 bar, start=当前 bar, end=当前 bar)`，未来修订不会因预载而提前可见。
- `use_running_total_optimization`: 默认 `False`。显式开启后，等权逐股下单使用一次组合总值读取加逐单实际现金/权益增量，避免全市场组合每一单都重新扫描全部持仓。部分成交按实际增量计入，拒单、无成交或仅冻结资金不会被误判为算法差异；每次调仓的所有订单调用结束后，引擎只额外读取一次 `account.total_value` 并与增量总值校验，未知 broker/mod 导致其他持仓或会计分量改变时立即 `_RunningTotalInvariantError`，禁止修正后继续。由于 RQAlpha 5.x 会吞掉 callback 的普通异常并返回 `None`，该优化分支通过 `RQAlphaPlusRunner.run(callback_exception_types=...)` 的显式类型通道，在引擎返回后可靠重抛这一 invariant；未列入的业务异常及默认关闭路径仍保持 RQAlpha 原语义。该开关必须先在目标 RQAlpha 版本上通过独立进程的 trades/NAV/fee golden A/B；未通过时保持关闭，不能以性能理由改变成交语义。
- `winsorize_sigma` / `standardize`: 评价层截面预处理, 必须由 SPEC 显式声明；若 `BaseFactor.post_processing` 已经定义最终因子值, 评价层可传 `winsorize_sigma=None` / `standardize="none"` 作为显式 no-op。
- `neutralize_industry` / `neutralize_size`: 评价层中性化。行业字段走 `industry_field` 的 PIT 状态面板; 市值字段走 `size_field` 并对 `log(size)` 做截面 OLS 残差化。若 factor post_process 已经做中性化, 回测层再次启用必须说明处理域不同, 否则属于重复处理风险。
- `PostProcess.params["source"]`: 因子值阶段的可选分叉来源。未声明时接上一执行步骤; 声明 `"raw"` 或前序 step name 时, 该步骤从指定结果执行, 用于同时产出原始、市值中性、行业中性、市值行业中性等并行口径。
- `industry_scheme`: 行业中性化体系别名, 支持 `sw` / `sws` / `申万`, `citic` / `zx` / `中信`, `csrc` / `证监会`, `gics`；`industry_field` 显式 matrix 名优先。
- `barra_fields`: Barra/CNE5 风格暴露 matrix 名集合；提供后按 `group_top` / `top50` / `top100` 等多头成员截面计算风格相关性与多元标准化回归 beta，并汇总进 `period_labels.parquet`。
- `output_items`: 标准回测产物选择，默认 `all` 保持旧行为；可显式传 `summary`、`barra_regression`、`style`、`diagnostics`、`charts` 等名称/别名，只计算和落盘所需产物。只选 `style` / `barra_regression` 时不加载价格、不重算 NAV/IC。
- `close_field` / `adj_factor_field`: score 后标准回测默认按米筐 `adj_factor` 生成后复权收益；只有原文明确要求原始收盘价时, skill 层才传 `adj_factor_field=None` 或 CLI `--disable-adj-factor`。
- `st_field` / `suspended_field` / `listed_date_field`: ST、停牌、IPO mask 默认指向米筐 matrix；缺失 matrix 的生成必须在 factor backtest skill / data skill 层走 `auto-data:ricequant` + `/auto-data:matrix`, 不在 `quant_core` 内直接拉 raw 或写 matrix。

这样做是为了避免把 score 生成频率、RankIC 抽样频率、组合调仓频率和分组数混进同一个 runner 入口, 造成研报复现口径偏差。

回测流水线必须额外落地:

- `summary.parquet` / `summary_by_year.parquet`: 总体与年度标准 summary
- `processed_score.parquet`: 回测评价层清洗、去极值、中性化和标准化后的分组/IC 输入；原始公式值仍由上游 `score.parquet` 保存。
- `group_nav.parquet` / `group_summary.parquet`: 合并分组净值与分组统计
- `long_nav.parquet` / `long_short_returns.parquet` / `start_offset_long_nav.parquet`: 多头、基准、相对、多空与不同起点净值；多头方法包含 `group_top` / `top50` / `top100`，老字段 `long_nav` 继续指向 `group_top`
- `ic_series.parquet` / `cumulative_ic.parquet`: IC 序列与累计 IC
- `coverage.parquet` / `drawdown.parquet` / `barra_correlation.parquet` / `barra_regression.parquet` / `autocorrelation.parquet`: 覆盖率、回撤、Barra 相关性、多元回归 beta/R2 与自相关诊断
- `long_method_summary.parquet` / `period_labels.parquet`: 各多头方法的全期统计，以及每期 × 多头方法 × 1w/1m/1q/half_year/1y/YTD/3y 标签
- `charts/*.png`: 标准图表, 由 `run_score_backtest(..., write_charts=True)` 默认生成。当前保留净值 (`long_nav` / `short_nav` / `long_short_nav`)、分组净值 (`groups_nav`)、IC、年度、漏斗、分布和自相关时序图；覆盖率单图与历史别名图不再重复输出。
- `leakage_audit.json`: 时序/前视泄露审计结果；`FAIL` 必须视作 HARD suspect
- `runtime_inputs.json`: SPEC.7.4 runtime / checkpoint / artifact 输入落地, inference-only 模型因子必须有 artifact_inputs
- `preprocess_lineage.json`: factor post_process 与 backtest preprocess 的两阶段谱系, 用于检查 winsorize / neutralize / standardize 是否重复处理
- `progress.jsonl`: round 级进度事件, 包含 dependency load 与 `execute_factor` 逐 bar 心跳；长任务排障先读该文件再看终端日志, 不用经验猜测代替可观测状态

模型类因子还必须在回迁结果时生成 `checkpoint_registry.json`, 记录每个数据集/模式/年度/seed 的权重文件和 manifest 覆盖，作为后续年度持续更新因子值的复现依据。

---

## dependency_graph 边界

`quant_core.factor.dependency_graph` 只保留泛化 DAG 原语。SPEC.md 解析、FactorClassRegistry 扫描、standard 入库审计等带 skill 语义的连接层放在 skill scripts:

| 层级 | 落点 | 用途 |
|---|---|---|
| 泛化原语 | `quant_core.factor.dependency_graph.FactorDependencyGraph` | 添加节点、输出冲突、自环、循环检测、拓扑排序 |
| 单因子 SPEC preflight | `agent/skills/factor/construct` / `agent/skills/factor/spec` | 解析 research `SPEC.md` 的数据依赖与 cache 约束；backtest skill 只消费 SPEC.7 score/backtest 参数 |
| 完整 standard audit | `agent/skills/factor/standard/scripts/dependency_graph_checks.py` | 扫 FactorClassRegistry / factor.py / 历史 SPEC fallback 建完整图, 给 standard/align skill 审计 |

---

## 算子层 (ops/) — 纯公式文档 (P8)

`ops/operators/*.md` 共 34 个公式, 每个 4 节: 公式 + 描述 + 等价 pandas + 边界条件。

agent 看公式自己在 `BaseFactor.calc` 内生成 pandas/numpy 代码, **不做代码封装**。`ops/catalog.yaml` 含:
- `categories` — 按 time_series / rolling / rolling_pair / cross_section / cross_section_neutralize / math / logic / financial / price_composite 分组
- `semantic_aliases` — pandas 语义 → 算子名映射 (agent 看研究员代码反查算子用)

该目录作为已有公式参考, 不再由因子/策略流程自动沉淀新算子。研究中新出现的局部公式写入 SPEC / factor.py / 经验记录; 若要提升为平台级公式库, 作为独立 `quant_core` 改动评审。

---

## 用法示例

### 1. 因子类注册表一键加载已有标准因子

```python
from quant_core.factor import FactorClassRegistry, FactorRunner
from quant_core.data import Universe

reg = FactorClassRegistry().discover()
entry = reg.get("MOMENTUM_1M", source="standard")  # 自动取最大 version + standard 优先

runner = FactorRunner(user="lty", factor_name="momentum_1m")
result = runner.run(
    factor=entry.factor_cls,
    start="2024-01-02", end="2024-08-30",
    universe=Universe.custom(["000001.SZ", "600000.SH", ...]),
)

from quant_core.factor.backtest import FactorScoreBacktestParams, run_score_backtest
close = runner.load_close(ids=list(result.factor_values.columns), start="2024-01-02")

standard = run_score_backtest(
    result.factor_values,
    "tmp/factor_backtest/MOMENTUM_1M",
    FactorScoreBacktestParams(
        rebalance_mode="month_end",
        rebalance_period=20,
        n_groups=10,
        universe="all_market",
        start="2024-01-02",
        end="2024-08-30",
        entry_lag=1,
        benchmark="偏股混合基金指数",
        fuzzy_rebalance_start=True,
        direction="high",
        winsorize_sigma=3.0,
        standardize="rank_pct",
        neutralize_industry=True,
        industry_scheme="citic",
    ),
    close=close,
)
# standard.summary / group_nav / long_nav / ic_series 等 dataframe 与 charts/*.png 均已落地
```

### 2. StateIndex 聚合 (派生不手改)

```python
from quant_core.state_index import query
entities = query.list_entities(entity_type="factor_standard")
# → StateIndex 聚合所有 standard 因子实体 (按 category/code/version 排序)
```

### 3. 完整依赖图审计 (skill 层)

```python
from agent.skills.factor.standard.scripts.dependency_graph_checks import build_graph_from_registry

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
# 写到 factor/<user>/<name>/factor.py 后:
from quant_core.factor.factor_class_registry import load_factor_class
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
| `runner.FactorRunner` | score 计算: 逐日 calc + universe 标准化 + `FactorScoreResult` |
| `execute.execute_factor` | BaseFactor 严格逐 bar 物理切片, calc 必返 Series; 自动收集 FieldMeta (resample 元信息) 传递 data_meta |
| `data.matrix.MatrixAdapter` (loader) | matrix-only 数据访问入口 (含 PIT 重采样能力, 2026-05-12 后) |
| `registry.load_factor_module` / `load_factor_class` | 动态 import factor.py, 不污染 sys.modules |
| `data.materialization.materialize` | matrix 物化为热 parquet 缓存 |
| `data.universe.Universe.members_for_date(s)` | matrix-only 股票池, 成员 matrix 落地后激活 |
| `factor.ops/operators/*.md` (34 个公式) | 算子=公式文档 (P8); agent 看 markdown 在 calc 内手写 pandas |

---

## 操作规范

1. **deterministic 计算走 runner** (P1) — LLM 不直接做计算; FactorRunner 端到端装配
2. **cache 必须 parquet, 子目录式** (P3) — standard cache root 从 `config/settings.yaml` 的 `paths.cache.factor` 派生; research/ad-hoc cache 才使用 `runtime.cache_dir.factor_cache_dir(user, name)`
3. **算子写公式不写代码** (P8) — `ops/operators/` 作为已有公式参考; 新公式不在研究流程中自动沉淀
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
- ❌ 在 quant_core.factor 写具体因子业务 (那是 standard code 域的事)
- ❌ 重新引入 DAG / Node / 算子重载 — 单一范式优先简单性

---

## 路线图 (factor 侧)

- ✅ 持久化全切 parquet (cache + materialization) + validators / templates + FactorRunner 装配
- ✅ 逐日回放 + Universe 接 matrix + 注册器 + 官方 factor cache + meta.md 4 节
- ✅ QUALITY_SCORE 复合因子入 standard + dependency_graph 泛化原语 / skill 连接层拆分
- ✅ 严格逐 bar 物理切片 (前视攻击面零) + validators AST 检测 `.shift(<负数>)`
- ✅ 标准池成员 matrix 落地 (RiceQuant index code 作 key, GILD `gild_cn_eq_stock_universe_1d_*_member` 作默认事实源) + Universe 按日切片激活
- ⬜ standard cache 第三层全量刷新 (factor_standard pipeline 跑 standard 因子, 真实 score/IC/groups/coverage)
- ⬜ research → standard promote 自动化 (factor-standard skill)
- ⬜ 并行逐 bar (multiprocessing/ThreadPool) — 性能优化, 语义不变 / 攻击面不变, 按需启用
