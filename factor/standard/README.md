# factor/standard — 标准化因子库

成熟标准化因子, 入库后不可变。三种来源 (origin), 通过 MANIFEST.json 的 `origin` 字段区分:

| origin | 流程 | 典型用例 |
|---|---|---|
| **research_replication** | spec → construct → backtest → align → standard 全流程 | 复现研报因子 (有 SPEC + ALIGN_REPORT + 锚点验证) |
| **matrix_derived** | 基于 matrix 公式衍生, 可走简化标准化路径, 跳过研报 align | 经典基本面 / 量价因子; 因子库的基础设施层. 构建标准详见 `.platform/design_docs/matrix_derived_factor_architecture.md` |
| **self_built** | spec → construct → backtest → standard, 无研报锚点则不跑 align | 自研因子 |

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
│   ├── factor.py          继承 BaseFactor, calc 必返 pd.Series
│   └── MANIFEST.json      因子元信息 (origin / category / dependencies / audit_status)
├── v2/                    (版本升级时新增, v1 保留不可变)
│   ├── factor.py
│   └── MANIFEST.json
└── latest -> v1           symlink 指向当前活跃版本
```

**硬约束**:
- 路径深度 3 层: `standard/<风格>/<因子名>/v{N}/产物`
- `latest` 软链指向活跃版本, 供人工/Web 快速定位; FactorRegistry 以 `v{N}/factor.py` 版本目录为事实源
- 即便一次复现了多个因子, 也必须打平并分配到各个风格类型中, 不以报告名作为聚类标签
- 因子名用 lowercase (macOS APFS case-insensitive 兼容), factor_code 类属性仍可大写
- 旧版本目录保留不可变, 新版本入新 v{N+1}/ 目录

**示例**: 研究项目 `hf_tech_factor` 含 108 个因子 → 入库时拆为独立目录, 按风格分散:
```
factor/standard/momentum/hf_tech_money_flow_hf_decay/v1/factor.py
factor/standard/momentum/hf_tech_money_flow_hf_decay/latest -> v1
```

---

## 包结构 (强制, 每个 v{N}/ 内)

| 文件 | 内容 | 写入方 |
|---|---|---|
| `factor.py` | 单类 BaseFactor 子类 (必须显式声明 origin) | factor-standard skill 入库时从 research 拆散 |
| `MANIFEST.json` | 元信息: factor_code / origin / category / version / source_path / audit_status / upstream factor_codes / matrix_inputs | 同上 |

`catalog.yaml` 由 `FactorRegistry.rebuild_catalog()` 派生重建, **不手改**。

---

## 入库注册

因子入库时需写入两个列表配置文件:

| 配置文件 | 用途 | 消费方 |
|---|---|---|
| `factor/standard/catalog.yaml` | standard 因子全量索引 (派生, FactorRegistry 重建) | 全局查询 / web 展示 |
| `data/pipeline/sources/factor_standard/registry.yaml` | 运维管线投影 (factor_code / standard_path / indicators / schedule / matrix_inputs) | `FactorStandardPipeline` 读取 → 跑 FactorRunner → 落 cache |

`.data/cache/` 第三层产物由管线自动维护, 根路径从 `config/settings.yaml` 的 `paths.cache.factor` 读取, 不写入 `registry.yaml`, 不手动管理:

```
.data/cache/factor/<风格>/<因子名>/
├── score.parquet          factor_values (date × symbol)
├── ic.parquet             IC 时序
├── groups.parquet         分组净值
├── meta.md                lineage + 指标
└── _registry.json         cache 边界 (init_start/init_end/last_date)
```

运维 CLI: `python -m data.pipeline.sources.factor_standard.cli {list|init|update|update-all|status}`

---

## matrix_derived 因子

matrix_derived 因子基于 matrix 字段公式衍生, 是因子库的基础设施层。详细架构设计见 `.platform/design_docs/matrix_derived_factor_architecture.md`, 要点:

- factor score **不进 `.data/matrix/`**, 走 cache 路径 (`.data/cache/factor/<风格>/<因子名>/score.parquet`)
- 构建期: 作为 research_replication 因子的上游依赖, 先跑 matrix_derived → 注册 → 下游引用
- 落库期: 与 research_replication **一视同仁**, 全局命名注册器防重
- 因子间引用通过 `Dependency("<FACTOR_CODE>")`, FactorRunner 的 data_loader 自动识别 factor_code vs matrix 名 (FactorRegistry 优先 > MatrixCatalog)

---

## FactorRegistry (注册器)

`quant_core.factor.registry.FactorRegistry` 是因子体系的动态索引中枢。

**注册什么**: BaseFactor 子类 — 通过扫盘 `factor/standard/` 和 `factor/research/` 两条路径, 动态 import factor.py, 为每个 Factor 类生成一个 FactorEntry (含 factor_code / category / origin / factor_cls 等)。

**运行边界**:
- **Lazy 初始化**: `FactorRegistry()` 构造时不扫盘, 首次 `discover()` 或 `get()` 时触发
- **进程内缓存**: 扫盘结果缓存在实例内 (`_discovered` 标志), 同实例不重复扫; `refresh=True` 强制重扫
- **不持久化**: registry 是内存索引, 不写文件; `catalog.yaml` 是独立的派生操作 (`rebuild_catalog()`)
- **调用时机**: FactorRunner 跑因子时 / 依赖图构建时 / standard 入库时 / align 校验时

**核心接口**:

```python
from quant_core.factor import FactorRegistry

reg = FactorRegistry().discover()
print(len(reg))                           # 当前因子数

entry = reg.get("BP_MRQ", source="standard")
factor_cls = entry.factor_cls             # → BaseFactor 子类

reg.rebuild_catalog()                     # → factor/standard/catalog.yaml
reg.assert_no_matrix_collision()          # factor_code 不与 matrix 名冲突
```

**全局命名校验**: factor_code 跨 source (standard vs research) 跨 category 必须唯一。同 source 内重复 → 报错; 跨 source 重复 → 警告 (升级期短暂共存)。

详见 `quant_core/factor/README.md`。

---

## 上游 → 下游

- 上游 (research_replication): `factor/research/<user>/<name>/` → factor-standard skill 拆散入库
- 上游 (matrix_derived): 直接基于 matrix + factor-construct skill 入库
- 上游 (self_built): 用户自建 BaseFactor 子类经 backtest gate 后入库
- 下游: strategy/standard/ (因子消费) / web Factor 页面 / 复合因子 (通过 Dependency 引用 cache)

---

## 风格分类 schema

详见 `_tags_schema.yaml`, 定义 Barra 风格分类的完整配置: 每个风格的 reference (基准因子或 matrix 公式)、经济学语义关键词、分类阈值。
