# ② 因子模块 (factor/)

## 用途

因子两层架构 (2026-06-10 重构后):
- **research** (git 层): `factor/<author>/<name>/` — 一级目录即 research, agent 驱动的因子探索, 关注 IC + 简单因子策略化回测; 个人研究过程不入主仓库 git
- **standard** (数据池层): `.data/factor/code/` (因子包) + `.data/factor/result/` (raw score) 两域 — 标准化因子库, 只关注 IC + 标签化

## 目录

```
factor/                                git 层 — 整个目录即 research (author 直隔离)
├── README.md                          本文档 (含操作规范 — 给人 + agent 共读)
└── <author>/<name>/                   每个因子一目录 (个人研究过程; 文档型入 git)
    ├── manifest.json                  研究项目机读元信息 (pipeline_method 等)
    ├── SPEC.md                        规约 (源/公式/锚点/IC 阈值)
    ├── ALIGN_REPORT.md                全局 SPEC 对齐审计
    ├── rounds/                        多轮迭代
    │   └── r{N}/{BACKTEST,DEBUG,ALIGN}_REPORT.md + results/ + snapshots/
    └── exploration/
        ├── factor.py                  因子代码 (任意风格)
        ├── notebook.ipynb             (可选)
        └── notes.md                   (可选)

.data/factor/                          数据池层 — standard 唯一落点 (settings paths.factor.*)
├── code/<style>/<factor_name>/        standard 因子包, 按 Barra 风格分类
│   ├── v{N}/                          版本目录 (不可变)
│   │   ├── factor.py                  BaseFactor 子类 (单类, 类属性声明元信息, 从 research 拆散)
│   │   └── artifacts/                 模型类因子可选: checkpoints / plans / logs
│   └── latest -> v{N}                 symlink 指向活跃版本
└── result/
    ├── <factor_code>/                 raw score.parquet + meta.md (锚定 code v{N} + quant_core 版本)
    └── research/<author>/<name>/      探索期临时结果 (research 为保留字)

(2026-09-18: 三个域 code / result / analysis 都已去掉 Barra 风格分类层 —— 直接以
 factor_code 命名一级目录; category 保留为 factor.py 的纯标注类属性, 只用于筛选/展示,
 不再参与路径构造, 入库时也不再自动跑 Barra 暴露判定)
```

## git 收录范围 (2026-09-03 起)

research 目录**文档型文件入 git**, 运行产物排除 (`.gitignore` 内 `factor/**` /
`strategy/**` 段):

| 入库 | 排除 |
|------|------|
| `.py` `.md` `.sh` `.yaml` `.yml` + `manifest.json` | `parquet` `pt` `npz` `npy` `png` `csv` `jsonl` `log` `html`, 以及除 `manifest.json` 外的 `json` (`score_summary` / `warnings` / `params` / `leakage_audit` 等逐轮产物) |

`manifest.json` 入库是因为它是 CLAUDE.md 要求的 `pipeline_method` 声明, 由 StateIndex
聚合。模型权重与逐轮结果继续走 handoff-pack 点对点交付, 不入 git。

新增文件类型前先确认它落在哪一侧 —— `.gitignore` 是先 `**` 全排除再按扩展名逐项
放行, 未列入的扩展名默认**不入库**。

## 两层分离的原因

1. research 非标可能不达标, 失败也无所谓
2. 不污染成熟因子库
3. 关注点不同: research 关注"能不能用", standard 关注"标签和质量"
4. agent 角色不同: research 主观参与, standard 客观执行

## Private Plugin 边界

因子研究过程不再由平台强行标准化。`auto-factor-replicate` 只是一个 private plugin, 负责“因子复现”这一套研究范式；未来可以并存其他因子研究 plugin。平台层只约束:

- 输入只能来自 `.data/matrix` / `.data/cache` / 已入库 standard 产物
- 中间过程必须写入 `manifest.json#pipeline_method`, 并能被 StateIndex (`scanner.scan_research()`) 发现
- 最终入库必须走 `standard` skill, 落 `.data/factor/code/` (包) 与 `.data/factor/result/` (raw score), 由 `data/pipeline/sources/factor_standard/` 维护增量
- plugin 只能单向依赖 `quant_core`, 禁止 `quant_core` 反向依赖任意 plugin

## 三步飞轮 (forward / align / backward)

| 步骤 | research 层 | standard 层 |
|------|-----------|-----------|
| forward | factor-research / factor-quick-test | factor-standardize (research → standard) |
| align | factor-align (本轮 + 全局) | factor-standard-audit |
| backward | factor-experience | factor-pool-update |

## <author>/<name>/ 内部结构 (强制)

```
SPEC.md                   规约 (源/公式/锚点/IC 阈值)
manifest.json             研究项目机读元信息 (domain / author / path / pipeline_method)
ALIGN_REPORT.md           全局 SPEC 对齐 (跨 round)
rounds/r{N}/
  ├── BACKTEST_REPORT.md   含业务嗅探节 (单调性 / 极端 IC/Sharpe SUSPECT, 阻 standard)
  ├── ALIGN_REPORT.md
  ├── results/             中间产物 + 结果
  └── snapshots/           本轮代码快照
exploration/
  ├── factor.py            因子代码 (任意风格, agent 协助)
  ├── notebook.ipynb       (可选) 测试
  └── notes.md             (可选) 笔记
```

## standard 包结构 (.data/factor/code/<factor_code>/v{N}/, 强制 2 层 + latest)

```
v{N}/
├── factor.py              单因子声明 (class BaseFactor 子类 或 @factor_def 装饰函数; calc 返 pd.Series; 元信息在类属性/装饰器 keyword; ops 引用已内联)
└── artifacts/             (模型类) checkpoints / plans / logs — checkpoint 随 code 包 (§0.5 例外)
latest -> v{N}             symlink 指向活跃版本
```

元信息 (origin / matrix_inputs / upstream_factor_codes / audit_status) 通过 factor.py 类属性声明, 由 StateIndex scanner 扫描写入 `.data/state_index.sqlite`。

多因子项目入库时拆散为多个独立目录, 按 Barra 风格分配, 不以报告名聚类。版本升级时新建 v{N+1}/, 旧版本保留不可变。

## factor.py 双形态 (class / function 等价)

factor.py 有两种等价声明形态, **单一执行路径** (function 形态内部 `type()` 生成 BaseFactor 子类, FactorRunner/execute_factor 全链路一致), standard 池双形态并存:

| | class 形态 | function 形态 (`@factor_def`, XRQ 风格) |
|---|---|---|
| 写法 | `class Factor(BaseFactor)`: 类属性 + `calc(self, data)` | `@factor_def(factor_code=..., dependencies=(...), ...)` 装饰纯函数 |
| 参数 | `data` = dict[field → 窗口 DataFrame] | 位置参数按 dependencies 声明顺序解包 (或单一 `data` 参数收整包 dict) |
| 返回 | 当日截面 `pd.Series` | 同左 |
| 适用 | 需要 `handle_artifacts` hook / 复杂多方法 / 中间基类 | 单表达式 / 无状态因子, 快速迭代 |
| 模板 | `render_default_template` | `render_function_factor_template` (`scaffold.py --form function`) |

**function 形态可解析子集约束** (StateIndex AST 扫描 / standard 拆包 / meta 同步依赖静态可见性, CP0 与 standard 门禁强制):

| 装饰器参数 | 约束 |
|---|---|
| factor_code / factor_name / author / version / category / market / frequency / description / origin | str 字面量, 或模块级 str 常量 Name |
| dependencies | 内联 Tuple/List (元素 `Dependency(...)` / str 字面量), 或模块级 tuple 常量 Name |
| masks / post_processing / inject_universe / universe / arg_mode / class_name | 不受限 (不进静态视图) |

keyword-only 参数 `data_meta` / `universe` (inject_universe=True 时) 由 wrapper 自动转发; 装饰后名字绑定的是生成类, 不能再被其他函数直调 — 因子间依赖走 `Dependency("<FACTOR_CODE>")`, 逻辑复用抽 `_` helper 或 `ops/<user>/`。

## 算子使用 (P8 分层)

- **公共级**: 算子是 markdown 公式描述, 不是封装函数 — agent 看公式自己写 pandas/numpy。完整算子目录: `quant_core/factor/ops/` (34 个公式 markdown)。
- **个人级**: `ops/<author>/` 纯函数库 (自编自管, 平台不评审), factor.py 内 `from ops.<author> import fn` 引用; standard 入库自动内联 (`quant_core.factor.ops_inline`), handoff 随包携带。编写约束见 `ops/README.md`。

## Mask 过滤器 (声明式数据过滤)

★ **核心语义** — Mask 是 "left-join right 项": **只把 dep 数据里 (date, symbol) 位置改为 NaN, 不改 columns / index 结构**, calc 端对此完全无感知。mask 字段本身不进 calc 的 data dict.

**生效位点**: `execute_factor` 在 `_build_window_data` 之后、calc 之前注入. 同 (date, symbol) 在 mask 矩阵中命中规则 → dep window 对应位置写 NaN. NaN 在 calc 内的 `pct_change` / `rank` / `mean` 等 NaN-aware 运算中自然传播.

**与 PostProcess 的区分**: Mask 作用在 calc **输入** (二维 T×symbols DataFrame, 防脏数据进入计算); PostProcess 作用在 calc **输出** (一维截面 Series, 调整因子值分布). 两者职责正交, 可叠加.

### 声明语法

```python
from quant_core.factor import BaseFactor, Dependency, Mask

class MyFactor(BaseFactor):
    factor_code = "MOM_20_CLEAN"
    dependencies = (Dependency("close", window=21), Dependency("high", window=21))
    masks = (
        # 全局 mask: ST 股在所有 dep 中改 NaN
        Mask(field="st_flag", rule="eq", value=1, name="st_excl"),
        # 限定 mask: 仅 mask close, 不动 high
        Mask(field="trade_status", rule="ne", value="trading", applies_to=("close",)),
    )
    def calc(self, data):
        return data["close"].pct_change(20).iloc[-1]
```

### rule 清单

| rule (str) | 含义 | value 类型 | 示例 |
|---|---|---|---|
| `"eq"` | mask == value → NaN | scalar | `Mask("st_flag", "eq", 1)` |
| `"ne"` | mask != value → NaN | scalar | `Mask("trade_status", "ne", "trading")` |
| `"gt"` / `"lt"` / `"ge"` / `"le"` | 比较 → NaN | scalar | `Mask("turnover", "lt", 1e6)` (流动性) |
| `"isin"` | mask ∈ value → NaN | list/tuple/set | `Mask("special_type", "isin", ["ST", "*ST"])` |
| `"notna"` / `"isna"` | 缺失性 → NaN | — | `Mask("suspend_event", "notna")` |
| `Callable[[DataFrame], DataFrame]` | 自定义 bool 矩阵 | — | `Mask("st_flag", rule=lambda df: df > 0)` |

### 设计约束

- **mask 字段走 MatrixAdapter 加载**: 与 Dependency 同一命名空间, 自动复用双 index PIT 扁平化 + CQ 日历对齐 (OTV 风格 mask 如 ST 事件自动 ffill 到日历).
- **mask 字段与 Dependency.field 不可重名**: 重名会让"是数据 vs 是过滤器"语义崩塌, 框架报 `ValueError`.
- **`applies_to=()` 默认全局**: 对 `dependencies` 中所有字段生效 (不含 `intraday_1min` dep — 日频 mask 与 1min 索引不兼容, 当前版本跳过).
- **mask 自动跟 dep window 对齐**: Dependency.window=w 时, mask 也切到 [T-w+1, T] 窗口, 同位置 NaN 化 dep (T-5 当天 ST 仅 NaN 化 T-5 切片, 不影响 T-4..T).
- **NaN 缺失视为不 mask**: mask 矩阵有 NaN 时保守处理为 False (不过滤), 数据缺失不应反过来去掉因子值.

### 推荐的常用 mask matrix (需数据层 build 后即用)

| Mask 用途 | matrix 字段 (建议命名) | 数据来源 | 当前状态 |
|---|---|---|---|
| ST/退市 | `gild_cn_eq_stock_st_flag` (OTV→日历 ffill, value=1) | `raw/gild/cn_eq_stock_st` | **缺** matrix, 需 build |
| 停牌 | `ricequant_cn_eq_stock_suspended_1d` (dense 0/1) | `raw/ricequant/cn_cs_suspended_1d` | **缺** matrix |
| 跌停价 | `gild_cn_eq_stock_price_limit_down_limit` | gild | ✅ 已就绪 |
| 涨停价 | `gild_cn_eq_stock_price_limit_up_limit` | gild | **缺** matrix |
| 涨/跌停一字板 | callable rule (high==low & close==up_limit) | 派生 | 用 callable rule + 上述价格字段 |

> 缺失的 mask matrix 需要按 `/auto-data:matrix` 流程 build, 不在 factor 框架范围内.

## Result 输出 (入池只落 raw score, §0.5 简化原则)

入库时由 `data/pipeline/sources/factor_standard/` 管线自动跑 `FactorRunner` 落 raw score:

```
.data/factor/result/<factor_code>/
├── score.parquet           因子值矩阵 (date × symbol) — raw score, calc 原始输出
└── meta.md                 lineage + code_path/code_version/quant_core_ver 锚定 + 覆盖率
```

analysis_{h}d_{g}g (IC/分组/图表) 与 backtest 结果为 deterministic 派生物, **不入池**, 由 pipeline `backtest`/`analysis` 命令按需重算 (standardize 默认不生成, `--run-standard-backtest` opt-in)。模型 checkpoint 随 code 包 `v{N}/artifacts/`。

result 路径与 code 路径对齐 (都是 2 层 `<style>/<factor_name>/`)。result 边界信息 (init_start/init_end/last_date) 由 StateIndex 管理。

## 注册与状态管理

```
factor.py 类属性 (per-factor 代码事实源)
  ↓ quant_core.state_index.scanner.scan_factors()
.data/state_index.sqlite (统一状态索引, 聚合身份+状态+产物位置)
```

research 层:

```
factor/<author>/<name>/manifest.json + SPEC.md + rounds/r*/_metadata.json
  ↓ quant_core.state_index.scanner.scan_research()
.data/state_index.sqlite (research 实体同样纳入 StateIndex)
```

`manifest.json#pipeline_method` 是 private plugin 多方法并存的路由事实源。当前默认:

```json
{
  "plugin": "auto-factor-replicate",
  "method": "research_replication",
  "workflow_kind": "replication",
  "entry_command": "/auto-factor-replicate:factor"
}
```

未来新增 `auto-factor-*` plugin 时, 由对应 plugin 写入自己的 `pipeline_method`; StateIndex 只聚合, 不覆盖已有决策。

**触发时机**:
1. `standardize.py` 入库最后一步 — 自动触发 `scanner.scan_factors()`
2. CLI 手动: `python -m quant_core.state_index rebuild`
3. StateIndex 可随时从文件系统重建, 丢了不怕

## 操作规范 (给 agent / 自己)

1. **research / standard 严格分离**: 不能跨层混放代码或缓存
2. **research 重产物不入杂项 cache** — 在 `factor/<author>/<name>/rounds/r{N}/results/` 沉淀; 需跨 round 复用的临时结果落 `.data/factor/result/research/<author>/<name>/`
3. **standard 入库前必须**: factor.py 类属性完整; `research_replication` 需通过 align, `self_built` 需通过 backtest gate, `matrix_derived` 需确认 matrix 字段就绪
4. **入 standard 即自动写 result**: StateIndex 驱动 FactorRunner → 落 `.data/factor/result/<factor_code>/` (raw score + meta 锚定)
5. **StateIndex 是唯一状态索引**: 实体注册、状态查询统一走 `quant_core.state_index`
6. **research manifest 是流程路由事实源**: `pipeline_method` 记录由哪个 private plugin / 哪套方法驱动; StateIndex 从 manifest 扫描聚合
7. **复杂模型因子先规划后更新**: `model_update_policy` 因子由 `ModelUpdatePlanner` 判断直接推理 / 需要训练 / 阻塞, 不允许 standard update 隐式冷启动训练；模型权重必须通过 checkpoint registry 的 PIT manifest 审计，缺 universe/label/serving 时间戳或时间穿越的 checkpoint 不能进入推理
8. **BaseFactor 结构冻结**: 未经用户明确指令和审核意见, agent 严禁修改 `BaseFactor` 结构、生命周期、调度入口或返回值契约。因子必须通过逐 bar `calc()` 计算当期截面 `pd.Series`; 不得新增 panel 级快捷方法或绕过逐 bar 物理切片。逐 bar calc 是量化金融中防止前视风险的最佳实践, 性能优化必须保持该语义不变。

## 禁忌

- 禁止 standard 层直接读 raw (必须经 matrix)
- 禁止 research 跨用户 (`factor/<author>/` 一级隔离)
- 禁止跳过 align 直接 pack (factor-align hard gate)
- 禁止 standard 包内 factor.py 残缺 (类属性声明元信息, 不可省略)
- 禁止直接改 `.data/state_index.sqlite` (由 scanner 扫描写入, 可从文件系统重建)
- 禁止为提速修改 `BaseFactor` 基类契约或让因子自行输出整段 date × symbol 面板

## 上下游

- 上游: `.data/matrix/` (因子计算输入), `quant_core/factor/` (BaseFactor + 算子公式), `quant_core/runtime/paths.py` (两域路径唯一解析)
- 下游: `strategy/` (策略消费 standard 因子), `web/` 因子模块页面

## 路线图

- M0: 仅骨架 ✅
- M1: quant_core 因子底盘就位 ✅
- M2: 5 个 AAQ 因子物理复制改造 (P11) 演练 (research → standard)
