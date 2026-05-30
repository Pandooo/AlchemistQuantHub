# factor/standard — 标准化因子库

成熟标准化因子, 入库后不可变。三种来源 (origin), 通过 factor.py 的 `origin` 类属性区分:

| origin | 流程 | 典型用例 |
|---|---|---|
| **research_replication** | spec → construct → backtest → align → standard 全流程 | 复现研报因子 (有 SPEC + ALIGN_REPORT + 锚点验证) |
| **matrix_derived** | 基于 matrix 公式衍生, 可走简化标准化路径, 跳过研报 align | 经典基本面 / 量价因子; 因子库的基础设施层. 构建标准详见 `.platform/design_docs/matrix_derived_factor_architecture.md` |
| **self_built** | spec → construct → backtest → standard, 无研报锚点则不跑 align | 自研因子 |
| **third_party_score** | 外部 score → 虚拟 BaseFactor 包 → cache seed, 不走 FactorRunner 重算 | 第三方购买/授权因子, 只有 score.parquet, 无可复算公式或模型代码 |

---

## 因子分类 (Barra 风格)

standard 因子按 **Barra 风格分类**, 不按研报标题聚类。风格目录名 = 分类 key:

| 风格 | 目录名 | Barra 因子 | 方向 |
|---|---|---|---|
| 规模 | `size/` | SIZE | 因子值大 = 大盘 |
| 市场 β | `beta/` | BETA | 因子值大 = 高 β |
| 动量 | `momentum/` | MOMENTUM | 因子值大 = 强动量 |
| 反转 | `reversal/` | REVERSAL | 因子值大 = 反转 |
| 波动率 | `volatility/` | RESIDUAL_VOLATILITY | 因子值大 = 高波动 |
| 价值 | `value/` | BOOK_TO_PRICE | 因子值大 = 估值低 |
| 流动性 | `liquidity/` | LIQUIDITY | 因子值大 = 高流动性 |
| 成长 | `growth/` | GROWTH | 因子值大 = 高成长 |
| 质量/盈利 | `profit/` | PROFITABILITY | 因子值大 = 高盈利 |
| 情绪 | `sentiment/` | SENTIMENT | 因子值大 = 预期乐观 |
| 兜底 | `other/` | — | 所有 Barra 风格暴露均不显著时归类 |

风格分类配置由 `_tags_schema.yaml` 定义, 默认 Barra 体系。每个风格指定 reference (基准因子或 matrix 公式), 通过截面 rank IC + OLS β + zscore 暴露三维度判定归属。分类工具: `agent/skills/factor/standard/scripts/classify_by_barra.py`。

后续可替换为更好的分类体系, 只需更新 `_tags_schema.yaml` 即可。

---

## 文件结构约束 (3 层 + latest)

```
factor/standard/<风格>/<因子名>/
├── v1/
│   └── factor.py          继承 BaseFactor, calc 必返 pd.Series (最小计算契约)
├── v2/                    (版本升级时新增, v1 保留不可变)
│   └── factor.py
└── latest -> v1           symlink 指向当前活跃版本
```

**硬约束**:
- 路径深度 3 层: `standard/<风格>/<因子名>/v{N}/产物`
- `latest` 软链指向活跃版本, 供人工/Web 快速定位; FactorClassRegistry 以 `v{N}/factor.py` 版本目录为事实源
- 即便一次复现了多个因子, 也必须打平并分配到各个风格类型中, 不以报告名作为聚类标签
- 因子名用 lowercase (macOS APFS case-insensitive 兼容), factor_code 类属性仍可大写
- 旧版本目录保留不可变, 新版本入新 v{N+1}/ 目录

**示例**: 研究项目含多个因子 → 入库时拆为独立目录, 按风格分散:
```
factor/standard/momentum/my_momentum_factor/v1/factor.py
factor/standard/momentum/my_momentum_factor/latest -> v1
```

---

## 包结构 (强制, 每个 v{N}/ 内)

| 文件 | 内容 | 写入方 |
|---|---|---|
| `factor.py` | 单类 BaseFactor 子类 (必须显式声明 factor_code / origin / category / version / dependencies 等计算契约字段; 审计状态、依赖索引等运行状态进入 StateIndex) | factor-standard skill 入库时从 research 拆散 |

最小契约字段由 `quant_core.state_index.scanner.scan_factors()` 扫描写入 StateIndex; 审计状态与运行状态通过 StateIndex actions / pipeline 写入, **不手改索引**。

---

## 入库注册

因子入库时, factor.py 只保留计算所需的稳定契约字段; 审计状态、活跃版本、依赖索引与 cache 状态由 StateIndex 统一管理:

| 注册入口 | 用途 | 消费方 |
|---|---|---|
| `quant_core.state_index.scanner.scan_factors()` | 扫描 factor.py 最小契约字段 → 写入 StateIndex 实体表 | 全局查询 / web 展示 / 依赖图构建 |
| `quant_core.state_index.query.list_entities()` | 查询因子列表、状态、依赖关系 | FactorRunner / 管线调度 / align 校验 |

`.data/cache/` 第三层产物由管线自动维护, 根路径从 `config/settings.yaml` 的 `paths.cache.factor` 读取, 不手动管理:

```
.data/cache/factor/<风格>/<因子名>/
├── score.parquet          factor_values (date × symbol)
├── meta.md                lineage + shape + 覆盖率
└── analysis_{h}d_{g}g/    可重复派生分析产物 (IC / 分组 / 覆盖率 / 图表)
```

运维 CLI: `python -m data.pipeline.sources.factor_standard.cli {list|init|update|update-all|status}`

---

## matrix_derived 因子

matrix_derived 因子基于 matrix 字段公式衍生, 是因子库的基础设施层。详细架构设计见 `.platform/design_docs/matrix_derived_factor_architecture.md`, 要点:

- factor score **不进 `.data/matrix/`**, 走 cache 路径 (`.data/cache/factor/<风格>/<因子名>/score.parquet`)
- 构建期: 作为 research_replication 因子的上游依赖, 先跑 matrix_derived → 注册 → 下游引用
- 落库期: 与 research_replication **一视同仁**, 全局命名注册器防重
- 因子间引用通过 `Dependency("<FACTOR_CODE>")`, FactorRunner 的 data_loader 自动识别 factor_code vs matrix 名 (FactorClassRegistry 优先 > MatrixCatalog)

## third_party_score 因子

`third_party_score` 用于沉淀外部已授权、仅交付因子值的标准因子。标准包仍落
`factor/standard/<style>/<factor_code_lower>/v{N}/factor.py`, 但 `factor.py`
只声明元信息、`origin="third_party_score"`、`incremental_ready=False` 与
`score_only=True`; `calc()` 会显式拒绝重算。因子值事实源是
`.data/cache/factor/<style>/<factor_code_lower>/score.parquet`, 由标准化入口从
外部 score seed 初始化。下游仍通过 standard factor code / cache 消费, 不区分其来源。

---

## FactorClassRegistry (因子类注册表)

`quant_core.factor.factor_class_registry.FactorClassRegistry` 是因子体系的动态类索引中枢。

**注册什么**: BaseFactor 子类 — 通过扫盘 `factor/standard/` 和 `factor/research/` 两条路径, 动态 import factor.py, 为每个 Factor 类生成一个 FactorEntry (含 factor_code / category / origin / factor_cls 等)。

**运行边界**:
- **Lazy 初始化**: `FactorClassRegistry()` 构造时不扫盘, 首次 `discover()` 或 `get()` 时触发
- **进程内缓存**: 扫盘结果缓存在实例内 (`_discovered` 标志), 同实例不重复扫; `refresh=True` 强制重扫
- **不持久化**: registry 是内存索引, 不写文件; 持久化状态由 StateIndex 管理
- **调用时机**: FactorRunner 跑因子时 / 依赖图构建时 / standard 入库时 / align 校验时

**核心接口**:

```python
from quant_core.factor import FactorClassRegistry

reg = FactorClassRegistry().discover()
print(len(reg))                           # 当前因子数

entry = reg.get("BP_MRQ", source="standard")
factor_cls = entry.factor_cls             # → BaseFactor 子类

reg.assert_no_matrix_collision()          # factor_code 不与 matrix 名冲突
```

**全局命名校验**: factor_code 跨 source (standard vs research) 跨 category 必须唯一。同 source 内重复 → 报错; 跨 source 重复 → 警告 (升级期短暂共存)。

详见 `quant_core/factor/README.md`。

---

## 上游 → 下游

- 上游 (research_replication): `factor/research/<user>/<name>/` → factor-standard skill 拆散入库
- 上游 (matrix_derived): 直接基于 matrix + factor-construct skill 入库
- 上游 (self_built): 用户自建 BaseFactor 子类经 backtest gate 后入库
- 上游 (third_party_score): 外部授权 score seed → 虚拟 BaseFactor 包 + cache seed 入库
- 下游: strategy/standard/ (因子消费) / web Factor 页面 / 复合因子 (通过 Dependency 引用 cache)

---

## 风格分类 schema

详见 `_tags_schema.yaml`, 定义 Barra 风格分类的完整配置: 每个风格的 reference (基准因子或 matrix 公式)、经济学语义关键词、分类阈值。
