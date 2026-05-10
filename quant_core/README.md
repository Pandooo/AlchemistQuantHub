# ⑥ quant_core 模块

## 用途

**横向标准化收束工具** — 各纵向赛道 (数据/因子/策略) 结果横向可比。

## 目录

```
quant_core/
├── README.md                     本文档 (含操作规范 — 给人 + agent 共读)
├── factor/
│   ├── core.py                   Factor DAG (Node ABC + Factor + OpNode + 算子重载 + serialize round-trip)
│   ├── ops/                      ★ 纯公式文档库 (无代码封装)
│   │   ├── catalog.yaml          公式索引 + semantic_aliases
│   │   └── operators/*.md        31 个公式 markdown (4 节齐)
│   ├── execute.py                execute_factor 统一入口 (DAG / BaseFactor 双路径)
│   ├── cache.py                  ReplayCache (来自 CQ)
│   ├── legacy.py                 BaseFactor (来自 CQ)
│   └── convert.py                半自动 to_dag / to_basefactor
├── data/
│   ├── adapter/                  ★ 集中: raw/matrix 转换 + 查询
│   │   ├── raw_to_matrix.py
│   │   ├── matrix_updater.py     (含 OTV/OTTV/OTIV 增量)
│   │   ├── catalog_builder.py
│   │   ├── matrix_catalog.py     ★ 反向检索 (M1.5a)
│   │   ├── time_consistency.py
│   │   ├── matrix_query.py       MatrixAdapter
│   │   ├── md_generator.py
│   │   ├── cache_writer.py       ★ ↔ RunRecord 联动
│   │   └── form_handlers/        5 形态: ov/otv/ootv/ottv/otiv
│   ├── raw_layer/                ★ M1.5a: RawSpec / RawLoader / RawCatalog
│   ├── dq/                       ★ M1.5a: DataQuality 检查器
│   ├── align/                    ★ M1.5a: 五方一致性审计
│   ├── views/                    ★ M1.5a: OOTVView / OTTVView / OTIVView / PointInTimeView
│   ├── field_registry/           DataFieldSpec (62 字段, 主备路由)
│   ├── universe.py
│   ├── materialization.py
│   └── source_adapters/          DataAdapter Protocol
├── strategy/
│   ├── weight_frame.py
│   ├── nav_frame.py
│   ├── strategy_base.py          init + handle_bar
│   ├── backtest_runner.py        ★ ABC
│   ├── _vectorized_engine.py     双引擎共享内核
│   ├── rqalpha_runner.py         ★ 主选 (米筐开源)
│   ├── qlib_runner.py            ★ 备选 (设计参考 AAQ qlib.backtest; 物理复制改造 P11)
│   └── signal_to_weight.py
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
├── attribution/
│   ├── core.py                   performance_attribute 路由
│   ├── brinson.py                BHB / BF (闭包 < 1e-7)
│   ├── barra.py
│   ├── multi_period.py           Carino smoothing
│   └── visualizer.py
├── runtime/
│   ├── run_record.py             RunRecord schema + lineage 强制
│   ├── task_state.py
│   ├── runner_base.py            Runner ABC + tracking() 上下文
│   └── cache_dir.py              通用 resolve(user, module, name)
├── spec/                         FactorSpec / StrategySpec
└── version/                      ★ 数据飞轮版本管理
    ├── current.yaml              当前 core_version
    └── compatibility.yaml        跨版本兼容矩阵 (factor/strategy MANIFEST.json 通过 core_version 比对)
    # 历史叙事由 git log 提供, 不维护单独 changelog.md (alpha 阶段)
```

## 横向标准化收束

quant_core **横向**, 数据/因子/策略**纵向**:

```
   横向标准化
quant_core ←─→ 各模块结果可比

提供:
  标准化因子接口 (Factor DAG + BaseFactor)
  ★ 资产打分器 (IC/IR/Grouping/Linear/NN/Tree/Combine)  广义化
  ★ 组合优化器 (MV/RP/TE/cvxpy/IndexEnh)                广义化
  标准化数据 adapter (raw → matrix → 查询 + dq + align)
  ★ BacktestRunner (RQAlphaPlus 主 + qlib 备)
  标准化归因器 (Brinson + Barra + multi_period)
  标准化运行时 (RunRecord + Runner + cache_dir)
  ★ raw 层抽象 (RawCatalog + RawLoader)                 M1.5a
  ★ matrix 反向检索 + dq + align + 形态视图 + PIT       M1.5a
```

## 算子层 — 纯公式文档 (P8)

算子**不做代码封装**, agent 看公式自己生成 pandas/numpy。每个 markdown 含: 公式 / 描述 / 等价 pandas (供参考) / 边界条件 / 数据飞轮记录。

## Public Interfaces (冻结)

```python
from quant_core.factor import Factor, execute_factor
from quant_core.factor.legacy import BaseFactor
from quant_core.factor.convert import to_dag, to_basefactor

from quant_core.data.adapter import (
    MatrixAdapter, MatrixCatalog, MatrixUpdater, CacheWriter, raw_to_matrix
)
from quant_core.data.raw_layer import RawSpec, RawLoader, RawCatalog, ParquetPartitionLoader
from quant_core.data.dq import check as dq_check, DQReport
from quant_core.data.align import audit as align_audit, AlignReport
from quant_core.data.views import OOTVView, OTTVView, OTIVView, PointInTimeView
from quant_core.data.field_registry import DataFieldSpec, get_data_field_spec
from quant_core.data import Universe

from quant_core.strategy import StrategyBase, WeightFrame, NavFrame
from quant_core.strategy.backtest_runner import BacktestRunner, RQAlphaPlusRunner, QlibRunner

from quant_core.scorer import ic_score, ir_score, grouping_test
from quant_core.scorer import LinearScorer, NNScorer, TreeScorer, CombineScorer

from quant_core.optimizer import portfolio_optimize

from quant_core.attribution import performance_attribute, BrinsonBHB, BrinsonBF, BarraStyle

from quant_core.runtime import RunRecord, Runner, TaskState
```

## 模块职责边界

| 模块 | 职责 | 不做 |
|------|------|------|
| factor | DAG + BaseFactor 接口 + execute_factor | 不做因子研究本身 (在 factor/) |
| data/adapter | raw → matrix → 查询 | 不做数据接入脚本 (在 data/pipeline/) |
| data/raw_layer | raw 元数据 + 加载抽象 | 不实际拉数据 (在 data/pipeline/) |
| data/dq | 数据质量检查 | 不修复数据 (生成报告) |
| data/align | 五方一致性审计 | 不强制阻塞流程 (生成警告) |
| data/views | 形态查询 helper | 不做新形态定义 (在 form_handlers/) |
| strategy | 引擎 + StrategyBase + WeightFrame | 不写具体策略 (在 strategy/) |
| scorer | 打分器 (统计 + 资产打分) | 不做特征工程 |
| optimizer | 组合优化 | 不做信号生成 |
| attribution | Brinson + Barra | 不做事前归因预测 |
| runtime | RunRecord + Runner ABC | 不做调度 (gateway 的事) |
| spec | SPEC schema | 不写 SPEC 内容 |
| version | 版本管理 + 兼容 | 不强制业务模块版本 |

## 数据飞轮 (P7 + P8 + 自迭代)

任何 quant_core 改动:
1. forward (core-improve): 写代码 + changelog + version bump 提议
2. align (core-align): 跑 .data/cache/ + factor/standard/ + strategy/standard/ 验证不破坏
3. backward (core-archive): 通过 → merge + version bump + compatibility 更新

## 操作规范 (给 agent / 自己)

1. **横向标准化职责** — 提供给所有纵向模块统一接口, 不掺杂业务逻辑
2. **算子是公式文档, 不是 API** (P8) — `factor/ops/operators/*.md` 只描述公式, agent 看完自己生成代码
3. **任何 runner 必须 emit RunRecord** (P1) — 落 `.platform/run_records/`
4. **版本管理强制** — 任何模块改动 → changelog 记录 → version bump
5. **向后兼容是 hard gate** — core-align 不通过 → 强制 major version + 兼容层

## 禁忌

- 禁止在 quant_core 内写业务逻辑 (那是 factor/strategy/ 的事)
- 禁止跳过 RunRecord 直接返回结果
- 禁止破坏向后兼容不 bump version
- 禁止把算子写成 Python 函数 (必须是 markdown 公式描述)

## 路线图

- M1: factor + data/adapter (5 形态) + scorer + optimizer (5) + BacktestRunner 双引擎 + runtime + spec + version ✅
- M1.5a: raw_layer + matrix_catalog + dq + align + matrix_updater 增量 + cache_writer↔RunRecord + views + PIT + field_registry 主备 ✅
- M1.5b: 真实 AAQ 数据回测 M1.5a 全部新模块
- M2: scorer NN/树, attribution Barra 真实数据, 数据飞轮首次演练
- M3: 自迭代演练成功 (1.0 → 1.1 旧产物不破)
