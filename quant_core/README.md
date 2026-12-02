# ⑥ quant_core 模块

## 用途

**横向标准化收束工具** — 各纵向赛道 (数据/因子/策略) 结果横向可比。

## 目录

```
quant_core/
├── README.md                     本文档 (含操作规范 — 给人 + agent 共读)
├── factor/                       ★ 因子注册 + 计算 + 持久化完整脚手架 (BaseFactor 单一路径, 见 factor/README.md)
│   ├── base.py                   BaseFactor (AQH 唯一因子范式) + Dependency + FieldMeta + PostProcess + FactorMetadata
│   ├── execute.py                execute_factor (逐日回放 + frequency 语义 D/W/M/Q/Y + calc 必返 Series + FieldMeta 自动收集)
│   ├── runner.py                 ★ FactorRunner (Runner 子类) + FactorResult: 端到端装配 execute→IC→分组→cache→meta.md
│   ├── backtest.py               ★ score 后统一评估入口 (forward returns / staggered / 标准产物)
│   ├── leakage_audit.py          ★ 因子产物时序/前视泄露审计 API + 报告对象
│   ├── factor_class_registry.py  ★ FactorClassRegistry + FactorEntry: 扫盘 factor.py, 加载 BaseFactor class
│   ├── validators.py             ★ validate_factor: AST 安全 + 元信息 + calc 签名 静态合规
│   ├── templates.py              ★ DEFAULT_TEMPLATE + MULTI_FACTOR_* + render_default_template / render_multi_factor_template
│   ├── dependency_graph.py       ★ FactorDependencyGraph / CacheRef / FactorDAGError 泛化依赖图原语
│   ├── dep_scan.py               ★ research 目录数据依赖发现 (载荷 = 因子类 dependencies + AST 实读; SPEC 只作咨询 + 两向漂移; compute/handoff 共用)
│   ├── standard_register.py      ★ 标准因子注册 + StateIndex 写入 (register_factor_to_state_index)
│   ├── ast_extractor.py          ★ 多因子 AST 拆散 (extract_single_factor_class, 标准化入库时用)
│   └── ops/                      ★ 纯公式文档库 (无代码封装, P8; agent 在 calc 内手写 pandas)
│       ├── catalog.yaml          公式索引 + semantic_aliases
│       └── operators/*.md        34 个公式 markdown (4 节齐)
├── experience/                   ★ 经验管理公共工具箱 (ExperienceStore / ExperienceRetriever / CitationLogger)
│   ├── store.py                  经验库目录读写封装
│   ├── retriever.py              main agent 经验检索 (替代旧版 subagent)
│   └── citation.py               引用记录 (append-only citations.jsonl)
├── evolution/                    ★ 研究试验记录 (研究进化树; 见 evolution/README.md)
│   ├── ledger.py                 事实源 <研究目录>/EVOLUTION.jsonl: 事件 schema + 文件锁追加 + 写前校验 + 归约
│   ├── analysis.py               主线 / 层级 / 防偏离软提示 / 文本树 / 看板数据
│   └── __main__.py               python -m quant_core.evolution {init|add|update|goal|mainline|import|tree|path|show|check|export|list}
├── matrix/                       ★ matrix 层唯一公共入口 (2026-07-02 起 data/matrix + data/adapter 的 matrix 部分统一收束于此)
│   ├── matrix_query.py           MatrixAdapter (PIT 查询)
│   ├── preload.py                只读 mmap matrix bundle（spawn worker 共享物理帧）
│   ├── builder.py                MatrixBuilder (含 build_factor_frame)
│   ├── executor.py               MatrixBuildExecutor / MatrixBuildRegistry (class-first 增量更新 + 全量重建)
│   ├── matrix_updater.py         MatrixUpdater (OTV/OTTV/OTIV 增量; 3 交易日 overload 窗口)
│   ├── auditor.py / delete.py    MatrixAuditor / delete_matrix 治理抓手
│   ├── raw_to_matrix.py          5 形态 raw → matrix 转换
│   ├── raw_loader.py             raw 分区装载；默认单层，显式 loader.recursive=true 支持嵌套分区
│   ├── matrix_governance.py      ★ base (raw_direct/raw_state/source_normalized/factor) / temp matrix 准入 + temp 缺失/过期错误
│   ├── matrix_catalog.py         ★ 反向检索 (M1.5a); catalog_builder.py CATALOG 重建
│   ├── md_generator.py           ★ 4 节 .md 渲染 (factor 类: §1 含 owner_code/rebuild_hint, §2 渲染上游 matrix)
│   ├── time_consistency.py / pit_resampler.py / event_state.py / symbol_normalize.py / code_style.py
│   ├── form_handlers/            5 形态: ov/otv/ootv/ottv/otiv
│   ├── references/               matrix_schema_spec.md (raw README matrix_schema header 规范)
│   ├── base.py / runner.py / matrix_class_registry.py / execute.py / meta_sync.py  ★ class-base: BaseMatrix + MatrixRunner + MatrixClassRegistry (git 层 matrix/<source>/*.py 底座)
│   └── cli.py                    python -m quant_core.matrix
├── scheduler/                    ★ 池侧企业级任务调度 (P1 确定性 daemon; 见 scheduler/README.md)
│   ├── config.py / dag.py / planner.py   调度线配置 + matrix stale 扫描/契约反查 + 三 wave 组批
│   ├── engine.py / daemon.py     子进程隔离执行 (重试/隔离/PolarFS 探针) + 时间窗/patience 常驻循环
│   ├── journal.py                统一状态库记账 (schedule_run/task/trigger 三表, web /api/schedule 直读)
│   └── __main__.py               python -m quant_core.scheduler {plan|run|daemon|status|trigger}
├── data/
│   ├── matrix/                   (deprecated shim → quant_core/matrix/, 仅向后兼容 re-export; 旧命令 python -m quant_core.data.matrix 仍可用)
│   ├── adapter/                  (matrix 部分已迁 quant_core/matrix/, 各子模块留 shim; cache_writer 留守)
│   │   └── cache_writer.py       ★ cache 子目录式落地 + meta.md (cache 域, 实现事实源)
│   ├── raw_layer/                ★ M1.5a: RawSpec / RawLoader / RawCatalog
│   ├── dq/                       ★ M1.5a: DataQuality 检查器
│   ├── align/                    ★ M1.5a: 五方一致性审计
│   ├── views/                    ★ M1.5a: OOTVView / OTTVView / OTIVView / PointInTimeView
│   ├── universe.py               ★ Universe + members_for_date(s) (RiceQuant index code → per-universe matrix)
│   ├── universe_membership.py    ★ RiceQuant index_components → universe membership matrix 共享转换
│   ├── materialization.py        ★ 切 parquet (P3 cache 三规范), aqh_materialized_v2
│   ├── source_adapters/          DataAdapter Protocol
│   └── rqalpha_bridge/           ★ 数据 → rqalpha 引擎桥接 (单向依赖 data + rqalpha, 不被 strategy 反向 import)
│       ├── data_source.py        MatrixDataSource (实现 rqalpha.AbstractDataSource, 走 MatrixAdapter; ordinary-disk 结构化 bar 为可配置有界 LRU)
│       ├── mod.py                MatrixDataMod (rqalpha 扩展模块, env.set_data_source)
│       ├── field_mapping.py      默认字段映射加载器 + secucode↔obid 规则
│       └── default_mapping.yaml  CS/INDX × {open/high/low/close/volume/...} → matrix unique_name
├── strategy/                     ★ 引擎抽象 + 策略契约 (0 数据耦合)
│   ├── strategy_base.py          class-based StrategyBase (init/handle_bar/...; 0 数据依赖)
│   ├── rqalpha_runner.py         ★ RQAlphaPlusRunner: 包装 rqalpha.run_func, 通过 rqalpha Mod 字符串延迟加载数据桥接
│   ├── holding_plan.py           业务无关的目标持仓事件流 + 显式 PositionSizer
│   ├── relay.py / relay_mod.py   ★ 日终引擎检查点 + 增量续算/回滚 + 完整历史拼接
│   ├── backtest_runner.py        BacktestRunner ABC
│   ├── nav_frame.py              净值序列 + 派生指标
│   ├── examples/                 buy_and_hold.py / golden_cross.py
│   └── (deprecated: weight_frame.py / signal_to_weight.py / _vectorized_engine.py — M3 删除)
├── lightbacktest/                ★ 轻量向量化回测引擎 (RQAlpha 之外的第二条执行路径; 消费侧 engine="rqalpha"|"lightbacktest" 参数路由)
│   ├── engine.py                 run_lightbacktest: (组合 × 标的) 向量化撮合记账 — 整手/费率/涨跌停/停牌/成交量/复权连续/退市清算/追单
│   ├── panels.py                 load_market_panels: MatrixAdapter/data_loader → MarketPanels (按约束按需加载, 进程内缓存)
│   ├── schedule.py               因子分组回测共享层 (调仓日程/成员计划/产物组装, rqalpha_group_backtest 同用)
│   ├── factor_groups.py          run_factor_group_backtests_light (run_score_backtest engine=lightbacktest 落点, 与 RQAlpha 同契约)
│   └── plan_engine.py            LightBacktestPlanEngine: HoldingPlan → BacktestResult, 可作 HoldingPlanBacktestRunner(engine=...) 引擎
├── scorer/                       ★ 广义化: 资产打分器
│   ├── ic_scorer.py / ir_scorer.py / grouping_scorer.py    (统计)
│   ├── linear_scorer.py          (横截面线性回归)
│   ├── nn_scorer.py              (M2)
│   ├── tree_scorer.py            (M2)
│   └── combine_scorer.py         (M1.2 实现)
├── optimizer/                    ★ 广义化
│   ├── core.py                   portfolio_optimize 入口 (路由 5 引擎)
│   ├── mv_optimizer.py
│   ├── risk_parity_optimizer.py
│   ├── tracking_error_optimizer.py
│   ├── cvxpy_general_optimizer.py
│   ├── index_enhancement_optimizer.py
│   └── constraints.py / bounds.py / cov_models.py
├── runtime/
│   ├── runner_base.py            Runner ABC (deterministic 计算基类)
│   ├── paths.py                  ★ factor|strategy 两域 (code|result) 路径唯一解析入口 (settings paths.*)
│   ├── cache_dir.py              research/ad-hoc cache helper (factor/strategy 域自动分流 result/research/)
│   ├── checkpoint_registry.py    模型权重清单登记 (year/seed/manifest 覆盖检查)
│   ├── model_update.py           模型类 standard factor 持续更新规划 (推理区间 / 缺失训练任务 / 年份 alias; alias 默认禁用, 需 allow_year_alias=true)
│   └── gpu_parallel.py           GPU 进程级并行规划器 (容量估算 + waves + slot env)
├── utils/                        ★ 场景专属辅助工具 (非核心计算; 不进公开 API)
│   └── round_manager.py          rounds/r{N} 迭代目录管理 (factor/strategy research 流程专用)
└── version/                      ★ 数据飞轮版本管理
    ├── current.yaml              当前 core_version
    └── compatibility.yaml        跨版本兼容矩阵 (StateIndex entity 的 core_version 字段比对)
    # 历史叙事由 git log 提供, 不维护单独 changelog.md (alpha 阶段)
```

## 横向标准化收束

quant_core **横向**, 数据/因子/策略**纵向**:

```
   横向标准化
quant_core ←─→ 各模块结果可比

提供:
  标准化因子接口 (BaseFactor 单一范式, 严格逐 bar 物理切片, 回测口径显式化 + 前视审计)
  ★ 资产打分器 (IC/IR/Grouping/Linear/NN/Tree/Combine)  广义化
  ★ 组合优化器 (MV/RP/TE/cvxpy/IndexEnh)                广义化
  标准化数据 adapter (raw → matrix → 查询 + dq + align)
  ★ BacktestRunner (RQAlphaPlus 引擎 + HoldingPlan 通用精确中继)
  标准化运行时 (Runner ABC + settings 派生 cache root + GPU 并行规划 + 模型权重登记)
  ★ raw 层抽象 (RawCatalog + RawLoader)                 M1.5a
  ★ matrix 反向检索 + dq + align + 形态视图 + PIT       M1.5a
```

## 算子层 — 纯公式文档 (P8)

算子**不做代码封装**, agent 看公式自己生成 pandas/numpy。每个 markdown 含: 公式 / 描述 / 等价 pandas (供参考) / 边界条件。该目录作为已有公式参考, 不再由因子/策略流程自动沉淀新算子。

## Public Interfaces (冻结)

```python
# 因子: 定义 / 执行 / 注册 / 校验 / 模板 (BaseFactor 单一路径)
from quant_core.factor import (
    # 定义 (唯一范式)
    BaseFactor, Dependency, FieldMeta, MODEL_UNIVERSE_FIELD, PostProcess,
    WINSORIZE_3SIGMA, MAD_WINSORIZE_3SIGMA,
    NEUTRALIZE_INDUSTRY_DEMEAN, NEUTRALIZE_INDUSTRY_GROUP_ZSCORE, NEUTRALIZE_SIZE_OLS,
    STANDARDIZE_ZSCORE, STANDARDIZE_RANK,
    # 执行
    execute_factor, FactorRunner, FactorResult,
    # score 后分析 / 标准评价 / 前视审计
    FactorScoreBacktestParams, FactorScoreBacktestOutput, run_score_backtest,
    LeakageFinding, LeakageAuditReport, audit_factor_timing, audit_factor_artifacts,
    # 因子类发现 / 加载
    FactorClassRegistry, FactorEntry,
    load_factor_class, load_factor_classes, load_factor_module,
    normalize_standard_dependency_spec, register_factor_to_pipeline, rebuild_pipeline_registry,
    # 校验 + 模板
    validate_factor,
    DEFAULT_TEMPLATE, MULTI_FACTOR_HEADER, MULTI_FACTOR_CLASS_TEMPLATE,
    render_default_template, render_multi_factor_template,
)
from quant_core.factor.dependency_graph import (
    FactorDependencyGraph, CacheRef, FactorDAGError,
)

# 数据: matrix 标准工具 + raw / dq / align / views / universe / PIT 重采样
# (2026-07-02 起统一入口 quant_core.matrix; 旧路径 quant_core.data.matrix / quant_core.data.adapter 为兼容 shim)
from quant_core.matrix import (
    MatrixAdapter, MatrixBuilder, MatrixUpdater, MatrixBuildRegistry, MatrixBuildExecutor,
    MatrixPreloadBundle, MatrixPreloadFrameSemantics,
    MatrixAuditor,
    MatrixCatalog, delete_matrix,
    rebuild_catalog, post_matrix_operation,
)
from quant_core.matrix.pit_resampler import asof_resample_to_daily  # 季度/年度→日频 PIT
from quant_core.data.raw_layer import RawSpec, RawLoader, RawCatalog, ParquetPartitionLoader
from quant_core.data.dq import check as dq_check, DQReport
from quant_core.data.align import audit as align_audit, AlignReport
from quant_core.data.views import OOTVView, OTTVView, OTIVView, PointInTimeView
from quant_core.data import (
    Universe, UniverseMembershipNotAvailable,
    normalize_index_order_book_id, index_membership_matrix_name,
)

# 策略 / 打分 / 优化 / 运行时
from quant_core.strategy import (
    StrategyBase, RQAlphaPlusRunner, BacktestResult,
    NavFrame, BacktestRunner,
    HoldingEvent, HoldingPlan, TargetType, PositionSizer, EqualWeightSizer,
    HoldingPlanBacktestRunner, BacktestHistory, BacktestUpdateResult,
    RelayAction, RelayDecision,
    render_strategy_backtest_charts, render_strategy_backtest_charts_from_files,
)
# 数据→rqalpha 引擎桥接 (策略代码不 import, 仅运维/测试时用)
from quant_core.data.rqalpha_bridge import (
    MatrixDataSource, MatrixDataMod, default_field_mapping,
)

# 轻量向量化回测 (RQAlpha 之外的第二条执行路径; 约束仍用 rqalpha_bridge.BacktestConstraints 声明)
from quant_core.lightbacktest import (
    MarketPanels, PortfolioSchedule, LightBacktestConfig, LightBacktestResult, run_lightbacktest,
    load_market_panels, run_factor_group_backtests_light, LightBacktestPlanEngine,
    build_group_run_plan, assemble_group_backtest_outputs,
    month_end_schedule, week_end_schedule, fixed_interval_schedule,
)

# 研究试验记录 (研究进化树; 事实源 = 研究目录 EVOLUTION.jsonl, 状态库 research_ledger/research_node 汇总)
from quant_core.evolution import (
    LedgerState, LedgerError, make_event, append_events, load_ledger, read_events,
    discover_ledgers, resolve_project, analyze, board_payload, render_tree, path_to,
    KINDS, STATUSES, VERDICTS,
)

from quant_core.scorer import ic_score, ir_score, grouping_test
from quant_core.scorer import LinearScorer, NNScorer, TreeScorer, CombineScorer

from quant_core.optimizer import portfolio_optimize

from quant_core.runtime import (
    Runner,
    factor_cache_dir, strategy_cache_dir, tmp_cache_dir,
    ModelCheckpointRecord, MissingCheckpointSeed, CheckpointAuditFinding,
    CheckpointRegistryReport, audit_checkpoint_metadata,
    parse_checkpoint_filename, scan_checkpoint_dir, write_checkpoint_registry,
    ModelInferenceRange, ModelTrainingTask, ModelBlockedRange, ModelYearAlias,
    ModelUpdatePlan, ModelUpdatePlanner, plan_model_update,
    GPUDeviceSpec, GPUWorkloadSpec, GPUProcessSlot, GPUTaskAssignment, GPUParallelPlan,
    detect_nvidia_smi, estimate_torch_sequence_vram_mb, plan_gpu_parallelism,
)
```

## 模块职责边界

| 模块 | 职责 | 不做 |
|------|------|------|
| factor | BaseFactor 定义 (单一范式, 1.0.0a8 移除 DAG) + execute_factor 求值 + FactorRunner 标准计算器 + FactorClassRegistry 因子类发现 + validators / templates / dependency_graph + score 后标准评价 + 前视审计 | 不做因子研究本身 (在 factor/<author>/) |
| matrix | matrix 层统一模块 (2026-07-02 收束, 2026-07-09 移除 temp_matrix 双根): 标准增删改查入口 (MatrixAdapter 统一查询 `.data/matrix/`; MatrixBuilder 统一构建 base/factor matrix; MatrixBuildExecutor 统一 registry build/update/custom builder 执行; MatrixAuditor/delete_matrix 治理抓手; 写后同步 CATALOG/StateIndex) + 底层实现 (raw_to_matrix / form_handlers / catalog / governance 3 类 base: raw_direct/raw_state/source_normalized + PIT query / md_generator；raw_loader 默认保持单层分区，只有显式 `loader.recursive=true` 才读取嵌套 raw 分区) + class-base 注册层 (BaseMatrix / MatrixRunner / MatrixClassRegistry)；千万级事件/文本类可返回 `MatrixFrameStream`，由 runner 按 row-group 有界转换、分区归并并原子替换，消费侧以 `MatrixAdapter.iter_frame_batches()` 有界扫描，并用首个物理 index 的 Parquet row-group min/max 做保守剪枝、footer 证据不足时自动退回全读；`MatrixAdapter.get_matrix(..., keep_ann=True)` 可保留 `MultiIndex(ann_date,biz_date[,row_identity...])`，文档/事件长表可增加行身份层，省略 keep_ann 时 fail closed；`MatrixCatalog.inspect()` 与 CLI `matrix inspect` 只扫描 Parquet footer，不物化完整 matrix；`MatrixPreloadBundle` 可把完整物理 PIT 帧发布为本机只读 mmap，让 spawn worker 共用一份页缓存，PIT 投影仍统一由 `MatrixAdapter.get_matrix(T=...)` 执行。v2 manifest 将逐帧 `source_identity` 与 `MatrixPreloadFrameSemantics` 分离，强制承载 `index_nlevels`、`watermark`、`event_state_snapshot`、`non_pit` 与 `non_pit_warning`；缺字段或与物理索引不符直接失败，磁盘与 preload 均保留同一 non-PIT 警告语义。旧参数名 `frame_identities` 暂留 deprecation alias（须同时提供 v2 semantics）；未发布的 v1 bundle 因无法可靠推断 non-PIT/event-state 元数据而 fail-closed 拒绝 attach，需本地重建 | 不覆盖 factor score cache; 不直接拉 raw; 不承载研究/策略业务逻辑; 不自动改写 registry; 不做数据接入脚本 |
| data/matrix, data/adapter | deprecated shim → `quant_core.matrix` re-export (旧 import / 旧 CLI 向后兼容); data/adapter 仅 cache_writer 留守为实现事实源 | 不新增实现代码; 新代码不引用 |
| data/raw_layer | raw 元数据 + 加载抽象 | 不实际拉数据 (在 data/pipeline/) |
| data/dq | 数据质量检查 | 不修复数据 (生成报告) |
| data/align | 五方一致性审计 | 不强制阻塞流程 (生成警告) |
| data/views | 形态查询 helper | 不做新形态定义 (在 form_handlers/) |
| strategy | 引擎 + StrategyBase + 业务无关 HoldingPlan 精确中继 | 不写具体策略 / 因子 / 域 / 选股逻辑 (在 strategy/) |
| lightbacktest | 轻量向量化执行引擎 (目标持仓 → 逐日账户; 整手/费率/涨跌停/停牌/成交量/复权连续/退市/追单) + 因子分组回测共享层 + HoldingPlan 计划引擎; 消费侧 `engine=` 参数路由, 默认仍 rqalpha | 不做盘中/限价单/做空撮合, 不执行事件驱动 handle_bar 策略, 不解释信号 (不做预处理/分组/IC) |
| scorer | 打分器 (统计 + 资产打分) | 不做特征工程 |
| optimizer | 组合优化 | 不做信号生成 |
| runtime | Runner ABC + cache helper (standard root 由 settings 提供) + GPU 进程级并行规划 + 模型权重 registry + 模型 manifest PIT 审计 | 不做业务调度 / 不启动进程 (gateway / skill 的事) |
| version | 版本管理 + 兼容 | 不强制业务模块版本 |
| evolution | 研究试验记录: 事件 schema、加锁追加与写前校验、归约、主线 / 防偏离软提示、看板数据; 状态库 scanner 汇总 | 不判定试验结果 (agent / 用户判), 不跑任何计算, 不阻断研究流程, 不复制 SPEC 正文 |

## 数据飞轮 (P7 + P8 + 自迭代)

任何 quant_core 改动遵循三步飞轮:
1. forward: 写代码 + changelog + version bump 提议
2. align: 跑 settings 派生两域 (.data/factor|strategy/code|result) 验证不破坏 (含 `pytest quant_core/`、Public Interfaces 不变性、result 复算抽样)
3. backward: 通过 → merge + version bump + compatibility 更新

## 变更设计原则

所有 quant_core 更新都必须先从横向能力出发, 再落到具体实现:

- **泛化视角**: 新需求应抽象为模块能力、参数、registry、adapter 或兼容层, 不为单一因子、单一数据源、单一产物硬编码专门分支。
- **静默更新**: 默认参数、默认输出和默认调度保持旧行为；新增能力显式配置才生效, 不让旧流程多算、多写、报错或重算无关产物。
- **向前兼容**: 旧 API、旧配置、旧产物路径继续可用；必须改变语义时, 先给 deprecation / 兼容层 / migration 说明, 再提 major bump。
- **产物控制泛化**: 增量或重算优化要覆盖完整产物集合或能力组, 不只为某个具体业务产物加开关。

## 操作规范 (给 agent / 自己)

1. **横向标准化职责** — 提供给所有纵向模块统一接口, 不掺杂业务逻辑
2. **算子是公式文档, 不是 API** (P8) — `factor/ops/operators/*.md` 只描述已有公式, agent 看完自己生成代码; 新公式不在研究流程中自动写回此目录
3. **泛化 + 静默 + 向前兼容** — core 新能力默认不改变旧调用方行为, 不能把业务特例写进平台内核
4. **版本管理强制** — 任何模块改动 → changelog 记录 → version bump
5. **向后兼容是 hard gate** — align 不通过 → 强制 major version + 兼容层

## 禁忌

- 禁止在 quant_core 内写业务逻辑 (那是 factor/strategy/ 的事)
- 禁止为单一业务场景硬编码 core 更新, 必须抽象成横向泛化能力
- 禁止新增默认行为导致旧流程多算、多写、报错或无关产物重算
- 禁止破坏向后兼容不 bump version
- 禁止把算子写成 Python 函数 (必须是 markdown 公式描述)

## 路线图

- M1: factor + data/adapter (5 形态) + scorer + optimizer (5) + BacktestRunner (RQAlphaPlus) + runtime + version ✅
- M1.5a: raw_layer + matrix_catalog + dq + align + matrix_updater 增量 + cache_writer + views + PIT ✅
- M1.5b: 真实数据回测 M1.5a 全部新模块
- M2: scorer NN/树, 数据飞轮首次演练
  - ✅ M2-factor: 因子链完整建设 (P0 持久化 parquet + P1 标准计算器 + P2 注册器 + dependency_graph + 严格逐 bar 物理切片; 详见 factor/README.md)
  - ⬜ M2-scorer: `scorer.grouping_test` 合成基准单测 (从原 factor-debug L4 迁入: 随机基准 + 前移基准对比, 验证组合构建层无前视)
  - ⬜ M2-strategy: `strategy.RQAlphaPlusRunner` T+1 持仓时序一致性单测 (从原 factor-debug L7 迁入: 换仓日分组变化是否从下一交易日才生效)
- M3: 自迭代演练成功 (1.0 → 1.1 旧产物不破)
