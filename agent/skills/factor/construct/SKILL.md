---
name: construct
description: 因子构建工具。从 SPEC.md 生成 factor.py (BaseFactor) + 创建 rounds/r{N}/ 目录。仅做静态校验 + 数据 dry-load + 5-bar smoke. 触发词：/auto-factor:construct、构建因子、施工
argument-hint: [factor_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion, Agent]
# ── 流程编排 (详见 /auto-factor:factor) ──
phase: 2
depends-on: ["/auto-factor:spec → SPEC.md"]
produces:
  - "factor/{name}/exploration/factor.py"
  - "factor/{name}/rounds/r{N}/"
next: /auto-factor:backtest
skip-allowed: true
---

# /auto-factor:construct — 因子构建 (Phase 2)

> **流程位置**: Phase 2 — 上一步: `/auto-factor:spec` | 下一步: `/auto-factor:backtest`
> **交互模式**: 全自动施工, 仅多次自动修复仍失败时才请用户决策.

> **★ 边界界定** (重要):
> - construct **不跑** 完整 `FactorRunner.run()` (那是 backtest score 计算阶段的硬任务)
> - construct **只做**: 代码静态校验 + 数据 dry-load + 5-bar smoke (验证 calc 跑通)
> - 因子值 / IC / 分组 / 8 字段产物**全部归 backtest score+analysis 阶段** (`/auto-factor:backtest` 在 rounds/r{N}/factors/ 下产出)
> - raw→matrix 构建脚本**不是 construct 标准产物**. 它属于数据缺口补齐子流程, 最终事实源必须在 `data/pipeline/sources/<group>/<dataset>/`; research/exploration 只允许作为临时草稿或 wrapper, standard 前必须迁移.

---

## §0 可用 quant_core API (本 skill 强制依赖)

> **★ factor.py 公开入口**: 研究因子只 import `quant_core.factor`.
> `base.py` 是底层实现文件, 但不是 factor.py 的直接依赖面; BaseFactor / Dependency / Mask / FieldMeta / PostProcess 和常用后处理步骤均由 `quant_core.factor` 公开导出.
> **construct 写 factor.py 时**: 用 templates.py 渲染骨架 → 按 SPEC 填充 calc + dependencies + masks (条件) + post_processing → 用 run_checkpoints.py 做 execute_factor 级 smoke.

| API | 模块 | 用途 | 本 skill 落点 |
|---|---|---|---|
| `BaseFactor` | `quant_core.factor` | 因子基类 (8 metadata + dependencies + masks + post_processing + calc) | factor.py 子类化 |
| `factor_def` | `quant_core.factor` | 装饰器因子形态: 纯函数 → `type()` 动态生成 BaseFactor 子类 (双形态之 function, 同一执行路径) | factor.py 装饰模块级函数 (选型见 §3.3) |
| `Dependency(field, window)` | `quant_core.factor` | matrix 字段依赖 + lookback | factor.py Factor.dependencies |
| `Mask(field, rule, value, applies_to, name)` | `quant_core.factor` | 数据过滤器 (ST/停牌/涨跌停 → calc 前在 dep 中 NaN 化, "left-join right 项" 不改结构) | factor.py Factor.masks (`SPEC.6` 触发) |
| `FieldMeta` | `quant_core.factor` | 数据字段 resample 元信息 (was_resampled / resample_method / original_index); calc(data_meta=...) 接收 | 新签名 calc 按需使用 |
| `PostProcess(name, method, params, index)` | `quant_core.factor` | 后处理步骤声明 (winsorize / neutralize / standardize) | factor.py Factor.post_processing |
| `WINSORIZE_3SIGMA` / `MAD_WINSORIZE_3SIGMA` / `NEUTRALIZE_INDUSTRY_DEMEAN(field)` / `NEUTRALIZE_INDUSTRY_GROUP_ZSCORE(field)` / `NEUTRALIZE_SIZE_OLS(field)` / `STANDARDIZE_ZSCORE` / `STANDARDIZE_RANK` | `quant_core.factor` | 预定义通用后处理原子步骤 (直接引用) | factor.py post_processing tuple |
| `FactorArtifactRequest` / `FactorArtifactResponse` | `quant_core.factor` | `--artifact COMMAND:VALUE` 手工调度请求/响应; 默认 no-op | 模型类/复杂因子可选 `handle_artifacts()` |
| `validate_factor(source, cls)` | `quant_core.factor.validators` | ★ AST 静态扫描 (DISALLOWED_IMPORTS / 8 字段 / calc 签名 `(self, data)` 或 `(self, data, *, data_meta=None)` / `.shift` 负数 / bfill / merge) | scaffold.py 渲染后 + CP0 |
| `load_factor_class` / `load_factor_classes` / `load_factor_module` | `quant_core.factor.factor_class_registry` | factor.py 标准加载入口 | scaffold.py / smoke 加载 |
| `FactorClassRegistry` | `quant_core.factor.factor_class_registry` | 因子动态发现 (替代 `_path_index.yaml`) | 路径定位 |
| `DEFAULT_TEMPLATE` / `render_default_template` | `quant_core.factor.templates` | factor.py 骨架模板 | scaffold.py render |
| `MULTI_FACTOR_CLASS_TEMPLATE` / `render_multi_factor_template` | `quant_core.factor.templates` | 多因子骨架 (单文件多 Factor 类) | scaffold.py render (`SPEC.7` 触发) |
| `FUNCTION_FACTOR_TEMPLATE` / `render_function_factor_template` | `quant_core.factor.templates` | 装饰器因子骨架 (`@factor_def` 纯函数) | `scaffold.py ... --form function` render (也读 SPEC header `form:` 字段) |
| `execute_factor` | `quant_core.factor` | 逐 bar 冒烟执行, 不算 IC/分组 | CP2 smoke |
| `MatrixAdapter.get_matrix` / `make_loader` | `quant_core.data.matrix` / `quant_core.factor.runner` | matrix + 本文件上游 factor score 加载 | CP1/CP2 smoke |
| `MatrixAdapter.load_panel` | `quant_core.data.matrix` | dense 日频 matrix 消费 (行情类, ann==biz) — 返回 date × symbol DataFrame | exploration 脚本 (非 factor.py) |
| `MatrixAdapter.load_state_panel` | `quant_core.data.matrix` | 稀疏 PIT matrix → dense 日频 panel (财务/事件) — PIT 安全展开 | exploration 脚本 (非 factor.py) |
| `MatrixAdapter.state_at` | `quant_core.data.matrix` | 单截面 PIT 查询 — 截至 T 每个 symbol 最新可见值 | exploration 脚本 (非 factor.py) |

**铁律**: factor.py 内**只**从 `quant_core.factor` 导入因子声明符号 (BaseFactor / Dependency / Mask / PostProcess / 预定义后处理步骤). 其他 quant_core 模块由 backtest 阶段的 FactorRunner 内部用, agent 不在 factor.py 内 import 内部模块.

> **★ 数据消费安全 (硬约束)**: 任何在 exploration 脚本或 CP smoke 中手动消费双 index matrix 的场景:
> - ❌ 禁止 `df.groupby(level=0).last()` + `resample('D').ffill()` — 此模式对稀疏 PIT 数据丢失 >99% 覆盖率
> - ✅ 正确方式: `MatrixAdapter().load_state_panel(name, calendar=...)` 或 `MatrixAdapter().state_at(name, T)`
> - factor.py 内的数据由 Dependency 机制自动安全消费, 不受此约束

---

## §1 前置准备

### §1.1 前置条件

- `factor/{factor_name}/SPEC.md` 存在 (通过 `FactorClassRegistry().discover()` 动态发现, `_path_index.yaml` 范式已废弃)
- SPEC 已通过 [[agent/skills/factor/spec/scripts/validate_spec.py|validate_spec.py]] 校验

### §1.2 配套工具

| 工具 | 用途 | 用法 |
|------|------|------|
| [[agent/skills/factor/construct/scripts/scaffold.py\|scaffold.py]] | 从 SPEC.md header 渲染 factor.py (走 `quant_core.factor.templates`) | `.venv/bin/python3 agent/skills/factor/construct/scripts/scaffold.py factor/{name}/SPEC.md` |
| [[agent/skills/factor/construct/scripts/run_checkpoints.py\|run_checkpoints.py]] | 跑 CP0-2 (validate / topology / execute_factor 5-bar smoke), 支持显式服务月与同源 symbol 文件；通过后创建/复用 rounds/rN 并写 `_metadata.json` | `.venv/bin/python3 agent/skills/factor/construct/scripts/run_checkpoints.py factor/{name} [--smoke-start YYYY-MM-DD --smoke-end YYYY-MM-DD] [--ids-file FILE --max-ids N]` |

---

## §2 前置检查 (施工前逐项通过)

### §2.1 数据可用性盘点

检查因子所需数据是否已在本地 matrix / cache 中可用. **数据结构随管线迭代频繁变化** — 主 agent 不得预设数据源清单、缓存路径结构、字段分区方式、源间分工规则.

> **★ 包含 mask 字段**: 若 `SPEC.6` 声明了 mask, 把 mask 矩阵字段一起列入盘点 (与 Dependency 字段同等对待). mask matrix 走与 dep 字段完全一致的 MatrixAdapter 加载路径, 数据缺失会在 CP1 dry-load 阶段暴露 — 提前盘点避免到 CP1 才报错.

**默认路径 — 主 agent 直接调 matrix skill 盘点** (适合 ≤ 5 项数据需求):

读 `agent/skills/data/matrix/SKILL.md` §4 search 章节, 直接 import `MatrixCatalog.suggest / search_md / get_by_field` 现场盘点.

**可选: 调用 [[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]]** (仅 `SPEC.5` 数据需求 ≥ 6 项 / 上下文压力大):

1. 从 `SPEC.5` 数据合约逐项提取需求 (资产 / 字段 / 频率 / 年份 / 特殊口径)
2. Agent 工具 + `skill `auto-aliyun:aliyun-data-ops` (已替代原 aliyun-data-ops 子代理)` 发起 read-only 盘点 — subagent 只返 HIT/MISS 列表, 不执行 fetch/build
3. HIT → 记 matrix 名; PARTIAL → AskUser; MISS → AskUser (照搬 subagent 建议源)
4. 用户选源 → `/auto-data:{源}` 落 raw → `/auto-data:matrix` 转 matrix → 复验

**输出格式**: `[x]` HIT / `[~]` PARTIAL / `[ ]` MISS — 需求描述 — 访问信息或缺失说明.

### §2.1.A matrix 构建脚本归属 (两条合法路径)

`build_matrix.py` / `build_*_matrices.py` 只应在本节的数据缺口补齐过程中出现, 不属于 factor construct 的标准产物。agent 遇到“需要从 raw 派生新 matrix”时必须二选一:

| 路径 | 何时使用 | 落点 | 后续要求 |
|---|---|---|---|
| **A. 直接注册到 data pipeline** | matrix 语义已清楚、会被多个因子/策略复用、或 raw→matrix 逻辑稳定 | `data/pipeline/sources/<group>/<dataset>/` + README/CLI/CATALOG | SPEC §5 直接记录 pipeline provenance; factor.py 只声明 `Dependency` |
| **B. research 临时草稿 → standard 迁移** | 研报字段披露不足、特征清单仍在探索、需要先跑 r1 验证 | `factor/<name>/exploration/build*matrix*.py` | SPEC 必须标明 `provisional_matrix_builder`; 进入 `/auto-factor:experience` 前迁移到 data pipeline, research 旧脚本改 wrapper |

**禁止**: r1 成功后直接把带有 raw→matrix 实逻辑的 `exploration/build*matrix*.py` 留在 research 中标准化。standard 包不会携带 exploration helper, 这样会丢失 matrix 可复现链路。

### §2.1.1 数据语义质检

数据可用性盘点确认 HIT 后, 对每个 HIT matrix 做抽样语义校验 (防止 "matrix 存在但内容不正确" 的隐蔽 bug):

| 检查项 | 方法 | FAIL 条件 |
|--------|------|----------|
| NaN 率 | 抽样最近 1 行, 计算 NaN / total | > 80% (大面积缺失) |
| 值域合理 | 对比 matrix .md §3 已知限制 / 常识 | 含明显异常 (e.g. ROE > 100 / 市值 < 0) |
| index 类型 | 检查 nlevels / names | 非 MultiIndex(ann_date, biz_date) 的时序 matrix |
| 频率一致 | 检查 biz_date 间隔 vs matrix .md 声明频率 | 声明 1d 但实际 1q / 反之 |
| columns 交集 | 对同一 factor 的多个 Dependency matrix, 检查 columns 交集 | 交集 < 50% (跨源 stock code 格式不一致) |

FAIL 任一 → AskUser 报告, 附 matrix 名 + 失败项 + 实际值. 不自动修复 (数据层问题需数据 skill 处理).

> **设计理由**: pb_roe_residual r1/r2 两轮白费的根因是 ricequant NP_DED matrix 存在 4 个隐蔽 bug (PIT 滞后 485 天 / 60% NaN / YTD≠TTM / enddate 错位). 当时 CP1 只验 "能加载 + shape 非空", 未验语义正确性. 本质检用 5 项抽样检查拦截此类问题.

### §2.2 共享算子检查 (只读参考)

SPEC 引用 `quant_core.factor.ops` 共享算子时 (P8: 算子是公式文档, 不是 API):

1. Read `quant_core/factor/ops/catalog.yaml` — 确认引用算子存在
2. 验证算子语义与 SPEC 公式定义一致 (查 `operators/<NAME>.md` 公式 + 等价 pandas)
3. 缺失 → 不创建共享算子; 回到 SPEC.4 补本因子局部术语 / 公式 / pandas 等价写法, factor.py 内直接实现
4. 语义不匹配 → AskUserQuestion: 使用已有公式名称并适配定义 vs 改为本因子局部术语
5. 输出: `[x]` 存在且匹配 / `[ ]` 使用局部公式

### §2.3 计算性能 (★ 简化, agent 只写 calc)

`Factor.calc` 由 `quant_core.factor.execute_factor` 逐 bar 调度 (frequency: D/W/M/Q/Y). 内部向量化优化, agent 写 calc 时**只需严格按 `SPEC.4` 信号定义实现**.

**严禁**: factor.py 内自跑 main() 循环 / 自实现 cumprod NAV / 自实现并行 — 这些**全部由 quant_core 接管**.

**云 GPU 路由**: 预估总耗时 > 2 小时 (高频 / 全市场 / ML), AskUser 路由阿里云自有集群 `/auto-aliyun:aliyun-cloud-run` / `/auto-aliyun:aliyun-gpu-queue` (`aqh-gpu` 整卡队列, 代码与产物落 `/lakebase/panyue/workspace/aqh/`) 或第三方平台 `/auto-compute:featurize`. 路由前提硬门槛: 因子代码必须含 `import torch / cupy / tensorflow / jax / mlx` (grep 自检), 且须先通过 `/auto-compute:dl-train` 本地静态门禁 (`check_trainer.py`) 与显存预算 (`gpu_budget.py`) — 不满足则回去重写 calc, 不上 GPU.

---

## §3 施工规则 (P0/P1 两级)

### §3.1 P0 铁律 — 违反即停工

#### SPEC 强制对齐 (每次动代码前)

1. Read SPEC.md 全文, 确认当前版本
2. 实现逻辑与 SPEC 逐条比对: 公式 / 参数值 / 窗口 / 数据粒度 / 信号逻辑 / 横截面排序 / 中性化
3. 发现偏差 → **停止施工** → AskUserQuestion 说明: SPEC 定义 / 实现意图 / 差异影响
4. 确认后先更新 SPEC (含版本记录), 再写代码

#### ★ Factor 类是"逐 bar 构建"模型 — 写法决定前视风险

**核心概念**: `Factor.calc(data)` (或 `calc(data, *, data_meta=None)`) 在每个 bar 单独调用, 计算**当期 bar** 的因子值. `data` 字典中每个 DataFrame 由调用方 (`execute_factor`) **预切片到 bar 之前**. `data_meta` (可选) 含各字段 resample 前的原始频率/index (`FieldMeta`).

> 只要 Factor.calc **只读 data 字典传入的内容**、**不读未来日**、**不引外部全局 frame**, 因子计算自然规避前视风险.

```python
class Factor(BaseFactor):
    dependencies = (
        Dependency("close", window=21),    # data["close"] 是 bar 之前最近 21 天切片
    )

    def calc(self, data):
        # data["close"] 已是 (21, N) 切片, 含 bar_date 及之前 20 天
        # 直接用 .iloc[-1] / .pct_change(20) 即可, 无须 PIT / shift 防前视
        return data["close"].pct_change(20).iloc[-1]
```

**需要数据元信息时** (如还原被 resample 的非日频数据):

```python
    def calc(self, data, *, data_meta=None):
        eps = data["quarterly_eps"]  # 已被 cq_ffill 到日频
        if data_meta and data_meta["quarterly_eps"].was_resampled:
            real_mask = eps.index.isin(data_meta["quarterly_eps"].original_index)
            eps_original = eps.loc[real_mask]  # 还原季度原始行
        return eps.iloc[-1]
```

**P0 铁律仅 2 条**:

| 规则 | 原因 | Good Practice |
|------|------|---------------|
| ★ **只读 `data` 字典传入的 DataFrame**, 不引外部 frame | 外部 frame 可能含未来日 | 因子内部不 import 全局数据 / 不读 .data/raw / 不读其他 cache |
| ★ **若代码内对 matrix.index 做切片, 只能切到 bar 之前** | 切到未来 = 显式前视 | `data["close"].loc[:bar_date]` 或 `.iloc[-window:]` (调用方已切到 bar 之前) |

#### origin 必须显式声明

每个 BaseFactor 子类**必须在类体内显式声明** `origin`, 不允许走基类默认值. `validate_factor` AST 扫描每个 ClassDef body, 必须含字面量 `origin = "..."` 赋值, 否则报错:

```
<class_name> 必须在类体内显式声明 origin (取值 ['matrix_derived', 'research_replication', 'self_built']); 不允许走基类默认值
```

| origin 值 | 含义 |
|---|---|
| `research_replication` | 研报/论文复现因子 |
| `matrix_derived` | 基于 matrix 字段公式衍生 (含上游 factor + matrix 组合; e.g. 中性化 / winsorize / 复合算子聚合) |
| `self_built` | 自研因子 (无外部研究来源) |

#### 单文件 factor.py 含全部 Factor 类

`exploration/factor.py` 单文件含全部 Factor 类:
- research_replication 主因子
- matrix_derived 中间因子, 作为 research_replication 的依赖
- self_built 自研因子 (罕见)

不强制按 origin 分文件 — 单文件拓扑关系一目了然, 单文件 sha 校验, 版本一致.

#### factor_code 引用范式 (跨 factor Dependency)

依赖上游 factor 的因子, `Dependency.field` 直接用 **factor_code (大写)**, 由 FactorRunner 内置 data_loader 自动识别:

```python
class NeutMoneyFlowHfDecay(BaseFactor):
    factor_code = "NEUT_MONEY_FLOW_HF_DECAY"
    origin = "matrix_derived"
    dependencies = (
        Dependency("HF_TECH_MONEY_FLOW_HF_DECAY", window=1),  # ← factor_code, 自动查找
        Dependency("gild_cn_eq_stock_industry_zx1_firstindustrycode",
                    as_industry_dummy=True),
        Dependency("gild_cn_eq_stock_valuation_1d_negotiablemv", window=1),
    )
```

`data_loader` 解析优先级: 本次 run_many 内 factor > FactorClassRegistry (已 standard 入库) > MatrixCatalog. 详见 backtest skill §2.

#### 拓扑校验 (CP0 之外的扩展检查)

construct 在 CP0 静态校验之外, 新增拓扑校验:

1. `load_factor_classes(factor.py)` 加载全部 BaseFactor 子类
2. 扫每个类的 `dependencies`, 解析 `Dependency.field`:
   - field 在本文件 factor_code 集合中 → factor 内部依赖
   - field 在 FactorClassRegistry 全局集合中 → 外部 factor 依赖 (已 standard 入库)
   - field 在 MatrixCatalog 中 → matrix 依赖 (叶子节点)
   - 都不命中 → 报错
3. 调 `quant_core.factor.runner.topological_layers(factors)` 检环
4. `FactorClassRegistry.discover` factor_code 全局唯一 + `assert_no_matrix_collision` factor_code ↔ matrix 名不冲突

#### 财报数据特殊场景 (PIT 视图)

财报 `report_date` 早于 `announce_date`. **调用方** (FactorRunner 内部) 负责把 `data["xxx"]` 切到 bar 之前可见数据 (用 `PointInTimeView.panel()`). Factor.calc 仍只读 data 字典即可, **不在 factor.py 内 import PointInTimeView**.

### §3.2 P1 工程规范

#### quant_core 接口复用

factor.py 内只允许从 `quant_core.factor` 导入因子声明符号. 其他模块由 FactorRunner 内部用.

```python
# ✅ Good
from quant_core.factor import BaseFactor, Dependency
from quant_core.factor import MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK

# ❌ Bad — 自实现 / 自跑 cache / 自算 IC
from quant_core.data.adapter import CacheWriter   # 仅 runner 内部用
from quant_core.scorer import ic_score             # 仅 runner 内部用
```

#### 其他 P1 规范

| 规范 | 说明 |
|------|------|
| factor.py 输出 | `Factor.calc(data)` 或 `calc(data, *, data_meta=None)` 必须返回 pd.Series (当 bar 截面); 整段 DataFrame 由 runner/回测阶段管理 |
| SPEC 同步更新 | 代码改动涉及公式/参数时立即更新 SPEC |
| 参数命名一致性 | `SPEC.3` 参数词汇表中的参数, 代码必须用该名称 |
| 跨因子共享逻辑 | TTM / 行业中性 / WINSORIZE 等优先参考 `quant_core.factor.ops/operators/*.md` 已有公式; 缺失时在 SPEC / factor.py 内局部实现 |

#### 时间参数化 (废弃 main() 范式)

> factor.py **不再** 自写 `main()` + 环境变量读. 任意 start/end 由 `FactorRunner.run(start=X, end=Y)` 接管 (在 backtest 阶段执行). `incremental_ready` 等价于"FactorRunner 接口任意区间可重跑".

### §3.3 双形态选型 (class / @factor_def)

factor.py 支持两种等价形态 — `@factor_def` 装饰纯函数经 `type()` 动态生成 BaseFactor 子类, 与 class 走同一逐 bar 执行路径, CP0-2 / backtest / standard 全链路同等对待:

| 形态 | 适用 | 说明 |
|------|------|------|
| `@factor_def` 装饰纯函数 | 单表达式 / 无状态快速迭代 | positional 模式 (位置参数按 dependencies 声明顺序解包) 或 dict 模式 (单一 `data` 参数); keyword-only `data_meta` / `universe` 自动转发; 骨架走 `scaffold.py ... --form function` (或 SPEC header `form: function`) |
| class (BaseFactor 子类) | `handle_artifacts` / 多方法 / 中间基类 | 装饰器不支持 handle_artifacts — 模型训练 / 手工调度 / 复杂结构必须用 class |

**可解析字面量子集** (CP0 强制, 约束表见 [[quant_core/factor/README.md|quant_core.factor README]] "双形态与个人算子"): 装饰器元数据 keyword 必须 str 字面量或模块级 str 常量; dependencies 必须内联 Tuple/List 或模块级常量 Name; masks / post_processing 等不受限.

---

## §4 施工执行

### §4.1 因子代码骨架 (exploration/factor.py)

```python
# factor/{name}/exploration/factor.py
"""
Factor: {factor_code}
SPEC: factor/{name}/SPEC.md (v{N})
"""

from __future__ import annotations
import numpy as np
import pandas as pd

from quant_core.factor import BaseFactor, Dependency, Mask  # Mask 仅 SPEC.6 触发时 import


class Factor(BaseFactor):
    factor_code = "{FACTOR_CODE}"              # UPPER_SNAKE
    factor_name = "{中文名}"
    author = "{user}"
    version = "0.1.0"
    category = "{value|profit|momentum|liquidity|growth|other}"
    market = "CN_STOCK"                          # / CN_FUT / CN_OPT / CN_BOND / CN_CB / CN_FUND / MULTI
    frequency = "D"                              # D / W / M / Q / Y
    description = "{一句话经济逻辑}"

    dependencies = (
        Dependency("close", window=21),
        Dependency("bp_mrq", window=1),
    )

    # ★ 仅 SPEC.6 声明数据过滤时填写, 否则保持空 tuple / 删除
    masks = (
        # Mask(field="gild_cn_eq_stock_st_flag", rule="eq", value=1, name="st_excl"),
    )

    def calc(self, data: dict) -> pd.Series:
        # 签名也可用 calc(self, data, *, data_meta=None) 获取 FieldMeta 元信息
        close = data["close"]                              # (21, N_symbols), 若有 mask 命中位置已为 NaN
        momentum = close.iloc[-1] / close.iloc[0] - 1      # 当 bar 截面 Series, NaN 自然传播
        return momentum.rank(pct=True)
```

> **⚠️ factor.py 只定义 Factor 类, 严禁写 main()**.
>
> 跑 FactorRunner 走 backtest score 计算阶段. construct 只做静态校验 + 5-bar smoke.

#### Artifact 手工调度注释 (复杂因子可选)

`templates.py` 生成的 factor.py 顶部会包含 `Artifact commands` 注释块。普通因子保持 `None by default` 即可; 若因子需要模型训练、权重补齐、只推理部分年份等脚本级调度, 必须:

1. 在 factor.py 顶部注释中声明接受的 `--artifact COMMAND:VALUE` 词汇、value 语义、写入产物和是否跳过 score
2. 在对应 Factor 类中实现 `handle_artifacts(self, request)`
3. 需要只训练/补权重而不算 score 时返回 `FactorArtifactResponse(skip_score=True, ...)`

construct 阶段不执行 artifact 训练; 完整调度由 backtest `run_factor.py --artifact ...` 或 `factor_standard.cli init/update --artifact ...` 发起。

#### ★ 多因子模式 (单 factor.py 多 Factor 类)

适合一篇研报含多个子因子 / 同 SPEC 对照实验. 工作流:

1. **`SPEC.7` 因子集声明** — 列每个 Factor 类的 metadata (含 matrix_derived 子段, 若有)
2. **scaffold 渲染** — `scaffold.py` 解析 §2.7, 调 `render_multi_factor_template` 生成多类 factor.py
3. **load_factor_classes 加载** — `load_factor_classes(path)` 取所有 BaseFactor 子类 (主类 `Factor` 排首位 + factor_code 全局唯一)
4. **逐类 CP** — 每个 Factor 类独立跑 CP0-2

### §4.2 ★ rounds/r{N} 创建 (强制)

`run_checkpoints.py` 在 CP0-2 全部通过后, **必须** 创建或复用当前轮次目录, 并写 round metadata:

```python
from quant_core.utils.round_manager import get_current_round_dir, next_round_dir, save_round_metadata

round_dir = get_current_round_dir(base_dir)  # 若 latest 尚未进入 backtest, 复用
round_dir = round_dir or next_round_dir(base_dir)
# → factor/{name}/rounds/r1/  (或 r2 / r3 / ... 按已有轮次递增)
save_round_metadata(round_dir, phases={"construct": "done"}, factor_codes=[...])
```

**轮次复用规则** (沿用 backtest/align 共享):

| 场景 | 处理 |
|------|------|
| 当前 r{N}/ 不存在 | 新建 r1 (或递增) |
| 当前 r{N}/ 存在但无 factors/ 和 strategies/ | 复用当前轮次 |
| 当前 r{N}/ 已有 factors/ 或 strategies/ | 创建 r{N+1} |

写入 `_metadata.json`:

```json
{
  "round": "r1",
  "created_by": "construct",
  "created_at": "2026-05-11T15:30:00",
  "factor_codes": ["MAIN_FACTOR", "SUB_A", "SUB_B"],
  "phases": {"construct": "done"}
}
```

### §4.3 Checkpoint 协议 (CP0-2, 仅 smoke 级)

> **★ 重大调整**: construct 不跑 FactorRunner.run() (那是 backtest score 计算阶段). 只跑 3 个 smoke 级 CP — 验证代码合规 + 数据可加载 + calc 跑通 5 bar.

#### CP0: validate_factor 静态扫描

| 维度 | 说明 |
|------|------|
| **执行** | `validate_factor(source, Factor)` AST 检查 |
| **PASS** | 8 metadata 字段齐 + calc 签名规范 + DISALLOWED_IMPORTS 不命中 (subprocess/socket/requests) + `.shift(-N)` 不命中 + `bfill` 不命中 + `merge` 不带 `direction='backward'` 不命中 |
| **FAIL** | 命中任一 → 立即报告 + AskUser |

#### CP1: 数据加载 dry-load (shape)

| 维度 | 说明 |
|------|------|
| **执行** | `run_checkpoints.py` 用 `make_loader` 解析 leaf matrix / 外部 standard factor / 本文件上游 factor, 按 dependency.window / 本地拓扑 / frequency 推断短 smoke 窗口. **精确月份 artifact 的模型类因子必须用 `--smoke-start/--smoke-end` 对齐首个真实服务月, 禁止为自动推断出的更早月份伪造 artifact**；检查器会按本地拓扑向前生成上游 score 预热，但 CP1/CP2 仍只评价显式服务窗口，终端模型不会跨月执行。动态或外部同源股票池可用 `--ids-file`, 大池用 `--max-ids` 保序抽取 smoke 样本. **若 Factor.masks 非空, 同样 dry-load 每个 mask.field**, 验证 matrix 存在 + shape 非空 |
| **PASS** | 字段能加载并让 `execute_factor` 产出非空 factor_values; universe 覆盖率可诊断; mask 字段加载成功 |
| **FAIL** | dep 字段加载失败 → 主 agent 调 `MatrixCatalog.suggest()` 复核 matrix 名 (大批量盘点可调用 [[agent/skills/aliyun/aliyun-data-ops/SKILL.md|aliyun-data-ops]]); **mask 字段加载失败** → AskUser: 该 mask matrix 是否需要先 build (e.g. ST/停牌 OTV→日历 ffill) 还是改 `SPEC.6` |

#### CP2: 5-bar smoke calc

| 维度 | 说明 |
|------|------|
| **执行** | 按 `topological_layers()` 对每个 Factor 类跑 `execute_factor(..., data_loader=loader)` 短区间; 本文件内部上游 score 只写临时目录, 为下游 lookback 可多预热少量 bar. 使用 `--ids-file` 时 symbol 必须来自 SPEC 声明的同一数据源/universe 事实源, 不得换源取便捷样本 |
| **PASS** | factor_values 非空 + 横截面 std ≠ 0 (避免常数因子) + null_rate < 100% |
| **不验** | ★ 数值是否对 / IC 是否高 / 分组是否单调 — 这些归 **backtest score+analysis 阶段**, construct 不验 |
| **FAIL** | calc 抛异常 → 经验辅助 (§4.4) + AskUser |

> **设计**: 5-bar smoke 足以暴露 calc 实现 bug (column 错位 / index 不对齐 / dependency 取错), 同时避免拖慢 construct 阶段. 全区间因子值由 backtest score 计算阶段一次性算清.

### §4.4 经验辅助 (CP 失败时触发)

当 CP 自动修复 1 次仍失败时:

1. 触发条件: 首次自动修复后 re-run 仍 FAIL
2. 执行: 按 [[agent/skills/factor/experience/references/retrieval_protocol.md|retrieval_protocol.md]] 检索协议, 调 `ExperienceRetriever.retrieve(phase="construct", concern=...)`, concern 描述失败模式 (e.g. "CP2 calc shape mismatch")
3. 匹配 → 应用建议修复
4. 仍失败 → AskUser, 附经验检索结果
5. 记录: `CitationLogger.cite(phase="construct")`

### §4.5 构建摘要

```
【构建摘要】 {factor_name}

CP0 (validate_factor):  PASS — 8 字段 OK + calc 签名规范 + 无 DISALLOWED 命中
CP1 (数据 dry-load):    PASS — close (5×300) bp_mrq (5×300), 5 bar shape OK
CP2 (5-bar smoke):      PASS — factor_values 非空 + cs_std=0.45 + null_rate=3.2%

生成文件:
  factor/{name}/exploration/factor.py            ← 主稳定本
  factor/{name}/rounds/r{N}/                     ← 轮次目录
  factor/{name}/rounds/r{N}/_metadata.json       ← {factor_codes, phases}

下一步: /auto-factor:backtest factor/{name} --round r{N}
```

### §4.6 ASK 触发点

| 触发条件 | 行为 |
|---|---|
| SPEC 实现方式有多种 → 影响结果 | 说明差异对表现的影响 |
| CP1 数据 shape 与 SPEC 偏差 > 10% | 实际 vs 预期, 可能原因 |
| 共享公式语义不完全匹配 | 使用已有公式名称并适配定义 vs 改为本因子局部术语 |
| 预估总耗时 > 2 小时 (高频/全市场/ML) | 云端路由 vs 本地 (详见 §2.3) |

### §4.7 深度学习模型构建指引 (P14)

> 对应 [[agents.md#P14\|P14 硬约束]]。当因子包含深度学习模型 (`nn.Module` / `train_*.py`) 时, 除标准 construct 流程外, 训练器骨架必须满足 P14 两项工程能力。

**适用判定**: factor.py 或 exploration/ 下存在 `train_*.py` / `nn.Module` 子类 → 触发本节; 纯 pandas/numpy 因子不适用。

**train_*.py 骨架要求** (construct 阶段生成时即包含, 非后补):

1. **ep 级中继保护** — 必须包含:
   - `_resume_path(year, seed)` → `<ckpt>.resume.pt`
   - `_save_resume(path, model, opt, epoch, best_state, best_r2, best_epoch, patience)` — 原子写入 `tmp → os.replace`
   - `train_one` 内: resume 检测优先于 warm-start, `start_epoch` 从 resume 恢复
   - 每 epoch 末 `_save_resume`, 正式 checkpoint 保存后 `resume.unlink(missing_ok=True)`

2. **GPU 全调度** — 必须包含:
   - `_GpuPack(pack, device)`: pack 常驻 GPU (fields/close/labels/scaler)
   - `_batch_gpu(gp, t)`: torch 版 sample 构建, 返回全 GPU tensor
   - 训练循环: GPU tensor 累积 loss, epoch 末 `.cpu()` 同步一次
   - CPU fallback: `device.type != "cuda"` 时走旧 numpy 路径 (selftest)

**CP2 smoke 扩展** (深度学习因子):
- smoke 须验证 resume 读写: 写 resume → 模拟中断 → 重启续训 → ep 号连续
- smoke 须验证 GPU 路径: `_batch_gpu` 输出与 `build_day_sample` (numpy) 数值一致 (<1e-5)

**参考实现**: 通用全 GPU 训练、原子断点续训与合成自测骨架见 [[agent/skills/compute/dl-train/references/pseudocode_trainer_loop.md|dl-train pseudocode_trainer_loop.md]]。

**上云前检查**: 统一执行 `/auto-compute:dl-train` 两道本地硬门禁 (`check_trainer.py` + `gpu_budget.py`) 及部署前检查清单；阿里云集群经 `/auto-aliyun:aliyun-cloud-run` + `/auto-aliyun:aliyun-gpu-queue`（先 `aqh-gpu smoke` 再 `submit`，禁止 `kubectl exec` / `sudo` / 自行 `nohup`），第三方租卡经 `/auto-compute:featurize`。

---

### §4.8 深度学习研究项目的三文件划分 (用户 2026-09-08 裁定, **新轮次强制**)

> **适用**: 含 `train_*.py` / `nn.Module` 的深度模型研究项目 (与 §4.7 同一适用面)。
> **生效范围**: **从新开的轮次起强制**; 已完成的历史轮次**不回改** —— 回改会让其
> pack / checkpoint 的代码指纹失效, 等于销毁既有产物 (见下方"为什么要带轮次号")。

深度模型研究项目的 exploration 代码按**职责**拆成三个文件, 且**文件名带轮次号**:

| 文件 | 职责 | 不该出现的东西 |
|---|---|---|
| `feature_r{N}.py` | 整理数据 + 构建 dataloader —— matrix 装载、特征面板拼装、标签构造、掩码/域判定、位置级 scaler 拟合、pack 落盘与校验 | 训练循环、模型前向、BaseFactor 类 |
| `train_r{N}.py` | 托管训练 / 验证 / 推理 —— 训练循环、早停、resume、checkpoint 读写、serving 推理、GPU 调度 | matrix 直接装载、特征构造逻辑、BaseFactor 类 |
| `factor_r{N}.py` | 构建因子 —— 模型结构 (`nn.Module`)、损失函数、纯函数算子层, 以及供 `factor.py` 消费的推理契约 | I/O、训练循环、matrix 装载 |

`exploration/factor.py` (BaseFactor 生产入口) **不带轮次号**, 始终指向当前对外发布的那一轮。

**★ 为什么文件名要带轮次号 (这是本规范的主要收益)**

深度模型项目普遍用 `_code_sha256()` 对训练器相关文件取**整文件指纹**, 并让
`load_pack()` / `_validate_checkpoint()` / serving loader 拿它做硬校验。后果是:
**改训练器任何一行, 既有的 pack 与全部 checkpoint 立刻被现行代码拒绝加载**。

2026-09-08 的 `us_abcm_research` r5 实测到这个代价: 为加 8 个风格通道而修改共用的
`train_r1.py` / `factor_r1.py`, 直接让 r3 + r4 的 **2 个正式 pack (各 1.7-2.9 GB) 与
96 个 checkpoint** 无法再被加载, `infer` / `diagnostic-infer` / `verify-serving` 全线阻断 ——
只能靠 `git checkout` 旧版文件才能回到那两轮。文件名带轮次号后, 新轮次写新文件,
旧轮次的三件套原样保留, **历史产物永久可加载**, 指纹天然隔离。

**实现要点**

- `_code_sha256()` 用 `Path(__file__)` / `Path(FM.__file__)` 动态取值 (不要硬编码文件名),
  这样新轮次的三文件自动构成新指纹, 无需改校验逻辑。
- 新轮次通常从上一轮**复制**三文件再改, 而不是继承/import —— 复制的冗余换来的是
  历史轮次的完全冻结, 在这个场景下是值得的。
- 轮次目录 (`rounds/r{N}/`) 与三文件的 `r{N}` 保持一致, 便于溯源。
- 参考实现: `factor/<factor_name>/exploration/` 的 `feature.py` / `train.py` /
  `factor.py` 已是三职责划分 (仅未带轮次号)。

## §5 下一步路由

construct 完成 (CP0-2 全 PASS + r{N} 创建) 后:

| 下一步 | 条件 | 说明 |
|---|---|---|
| [[agent/skills/factor/backtest/SKILL.md\|backtest]] | 默认 | FactorRunner 跑所有 Factor 类 → factors/ |

> **完整流程**: spec → construct → backtest → align → standard.
> **construct 边界**: 静态合规 (CP0) + 数据可达 (CP1) + calc 可跑通 (CP2) + r{N} 创建. **不构成因子有效性判断**.
> 数值对账归 align(full); 完整回测 + 业务嗅探归 backtest score+analysis 阶段.

---

## §6 关联资源

| 类型 | 资源 | 用途 |
|------|------|------|
| 脚本 (本 skill) | [[agent/skills/factor/construct/scripts/scaffold.py\|scaffold.py]] | SPEC.md → factor.py 骨架渲染 (§1.2 / §4.1) |
| 脚本 (本 skill) | [[agent/skills/factor/construct/scripts/run_checkpoints.py\|run_checkpoints.py]] | CP0-2 smoke + rounds/r{N} 创建 (§1.2 / §4.2 / §4.3) |
| 脚本 (跨 skill) | [[agent/skills/factor/spec/scripts/validate_spec.py\|validate_spec.py]] | SPEC 结构合规前置 (§1.1) |
| skill (上游) | [[agent/skills/factor/spec/SKILL.md\|spec]] | SPEC.md 来源 (Phase 1) |
| skill (下游) | [[agent/skills/factor/backtest/SKILL.md\|backtest]] | 完整 FactorRunner + 8 字段产物 (§5) |
| skill (跨插件) | [[agent/skills/data/matrix/SKILL.md\|matrix]] | 数据缺口补齐 (§2.1.A 路径 A) |
| skill (跨插件) | [[agent/skills/compute/featurize/SKILL.md\|featurize]] | 云 GPU 路由 (§2.3, >2h 阈值) |
| reference (跨 skill) | [[agent/skills/factor/experience/references/retrieval_protocol.md\|retrieval_protocol.md]] | CP 失败时经验辅助 (§4.4) |
| Skill | [[agent/skills/aliyun/aliyun-data-ops/SKILL.md\|aliyun-data-ops]] | 大批量数据盘点 (§2.1) |
| Python API | `quant_core.factor` (BaseFactor / Dependency / Mask / PostProcess / FieldMeta / FactorArtifactResponse + 预定义后处理) | factor.py 唯一允许的导入面 (§0 / §3.2) |
| Python API | `quant_core.factor.validators.validate_factor` | AST 静态扫描 (CP0, §4.3) |
| Python API | `quant_core.factor.factor_class_registry.load_factor_classes` / `FactorClassRegistry` | factor.py 加载 + 全局因子发现 (§0 / §3.1) |
| Python API | `quant_core.factor.templates.render_default_template` / `render_multi_factor_template` | factor.py 骨架模板 (§0 / §4.1) |
| Python API | `quant_core.factor.execute_factor` | 5-bar smoke 调度入口 (CP2, §4.3) |
| Python API | `quant_core.factor.runner.topological_layers` | 拓扑校验 (§3.1) |
| Python API | `quant_core.data.matrix.MatrixAdapter` (load_panel / load_state_panel / state_at) | exploration 脚本数据消费安全入口 (§0 数据消费硬约束) |
| Python API | `quant_core.utils.round_manager` (next_round_dir / save_round_metadata) | rounds/r{N} 创建 (§4.2) |
| 派生产物 | `factor/{name}/exploration/factor.py` | 主稳定本 (§4.5) |
| 派生产物 | `factor/{name}/rounds/r{N}/_metadata.json` | round 级 phases 状态 (§4.2) |
| 派生产物 | `exploration/{feature,train,factor}_r{N}.py` | 深度模型项目三文件划分 (§4.8, 新轮次强制) |
