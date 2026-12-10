# 核心架构原则（P1–P15）与数据层级规范

> 从根 `CLAUDE.md` 迁出的完整细则，与个人云上优先 + 扁平化插件架构对齐。

---

## 一、核心原则（P1–P15）

- **P1 — Agent / Runner 严格分离**：LLM 只判断和路由，deterministic 计算（因子值/IC/优化/归因/打包）由 `quant_core` runner 执行。
- **P2 — 两个事实源**：代码文件（`factor.py` / `strategy.py`）=「怎么算」；统一状态库（`settings.yaml#state_db.url`，工作区留空 fallback `.data/state_index.sqlite`）=「有什么、状态如何、产物在哪」，统一走 `quant_core.state_index.query` 读写。
- **P3 — 数据使用三规范**：
  - 原始数据（本地 `.data/raw/`、云上 PolarDB 与 `/lakebase/public/data/`·`public/raw/`）**不可在 factor / strategy / artifacts 中直接消费**；
  - 所有消费必经标准化层（`matrix` / `pool` / `feature`），统一格式 + 双 index PIT 时间切分防未来信息；
  - 因子/策略轮次产物落云上 `/lakebase/<user>/workspace/<project>/{factor,strategy}/.../rounds/rN/`（本地仅回拉轻量报告）；写入标准资产走 runner / `aliyun-data-build` / `CacheWriter`。
- **P4 — 模块内闭环，模块间引用**：跨模块只通过标准数据层（`matrix` / `pool` / `feature`）或已提交包引用，不串他人或他项目的 research 内部细节。
- **P5 — Research 与 Submit 分离 + Standalone 铁律**：研究探索在 `{factor,strategy}/` 下完成并沉淀经验；需要进入公共流水线维护时由用户显式调用 `aliyun-submit` 打包至 `/lakebase/<user>/submit/`。提交包代码必须 **standalone**（零 research 内部 import、个人算子经 `quant_core.factor.ops_inline` 自动内联、无私人绝对路径或凭据）。
- **P6 — 轻量可视化出口**：不维护重型前后端一体化 Web 服务；可视化结果（看板 / 跟踪页 / 评估报告）统一按 P15 归档至 `artifacts/`，经 `artifacts/server.mjs` 路由访问。
- **P7 — 三步飞轮**：任何流程必须完成 `forward`（写代码/跑回测/转数据）→ `align`（对照 SPEC/锚点/一致性校验）→ `backward`（经验沉淀/索引更新）三步闭环；禁止跳过 `align` 直接 `backward`。
- **P8 — 算子分层**：公共级算子 `quant_core/factor/ops/operators/*.md` 为公式文档参考；个人级算子放根目录 `ops/<user>/`（纯函数、禁 I/O、禁 import `quant_core` 与 research，见 `ops/README.md`），提交打包时自动内联。
- **P9 — 信任靠文档**：每模块 `<module>/README.md`（及路口 `AGENTS.md` 路标）与每 skill `SKILL.md` 必须维护准确、可追溯。
- **P10 — 数据由 Agent 驱动，人监督**：主 agent 直接负责数据盘点（`aliyun-data-ops`）、构建（`aliyun-data-build`）与质检（`dq`/`align`），人在缺口决策与边界 case 监督。
- **P11 — 项目独立性（零外部仓库依赖）**：
  - ❌ 禁止任何 Python `import` / `from` 引用项目根目录之外的业务模块
  - ❌ 禁止 `sys.path` 添加项目外路径、YAML/JSON/SH 含项目外绝对路径作运行依赖、symlink 指向项目外目录
  - ✅ 允许 pip/uv 安装的第三方包；始终在 AQH 工作目录运行（必要时显式 `PYTHONPATH`）
- **P12 — StateIndex 统一状态管理**：读写入口 `quant_core/state_index/`（`query.list_entities` / `scanner.scan_*` / `drift.detect_all` / CLI `python -m quant_core.state_index {list,search,drift,rebuild,summary,registry-import,registry-export}`）；不直接手改 SQLite。
- **P13 — 回测口径铁律（时点 + 费率）**：
  - **时点**：一律 **T0 出信号，T+1 收盘（close）调仓**（禁止信号日当日成交，杜绝未来信息）。月度：月末最后交易日出信号，次月第一交易日收盘调仓；周度：每周最后交易日出信号，下周第一交易日收盘调仓（均按交易日历顺延）。
  - **费率**：单边综合费率 **千 1.5（0.0015）**，买卖对称、含印花税、纯比例无最低佣金（round-trip = `0.003`）；策略回测与因子分层回测统一适用（IC 不受影响）。落地源 `quant_core.data.rqalpha_bridge.cost.SINGLE_SIDE_COST`，经 `RQAlphaPlusRunner(use_flat_rate_cost=True)` 统一注入。任何偏离须先 `AskUserQuestion` 并在 SPEC 标注。
- **P14 — 深度学习训练工程标准**：任何含 `train_*.py` 的深度模型研究项目，训练器必须实现两项工程能力，不可降级：
  1. **ep 级中继保护**：每 epoch 末原子写入 `.resume.pt`（`tmp → os.replace`，含 model + optimizer + early-stop 状态）；重启自动检测续训（优先于 warm-start），正式 checkpoint 落盘后删除 resume。无此保护不得上云。
  2. **GPU 全调度**：训练数据常驻 GPU（`_GpuPack` 模式一次性 `to(device)`），per-step 采样/前处理全 torch GPU 算子完成，epoch 内指标在 GPU 累积、epoch 末同步一次；CPU 路径仅作 selftest fallback。
  - 完整门禁与检查脚本见 `agent/skills/compute/dl-train/SKILL.md`（参考实现 `factor/abcm_research/exploration/train_r2.py`）。
- **P15 — Artifacts 可视化产物中心**：可视化产物按 `artifacts/<category>/<name>/<version>/` 归档（`board`/`factor`/`strategy`/`report`），配 `artifact.json`，由 `artifacts/server.mjs`（默认 `:8800`）统一路由与 redirect；静态页不依赖外链 CDN；临时草稿（`_preview_*`、`*_template.html`）不入 `artifacts/`。规范见 `artifacts/README.md`。

---

## 二、数据层级与双 Index 架构

### 云上优先数据层（Lakebase）

| 层级 | 云上路径 | 读写与消费规则 | 负责 Skill |
|---|---|---|---|
| 公共标准数据（优先） | `/lakebase/public/{matrix,factors,ext_factor}/`（固定 `DATA_RELEASE.json` 指向的 `releases/<ver>`） | **只读消费**，不复制、不写入；先读 `DATA_RELEASE.json` 与同名 `.md` | `aliyun-data-ops` / `aliyun-environment` |
| 个人标准数据 | `/lakebase/<user>/private/{matrix,pools,features}/` | 个人可写；命名严禁带项目名/轮次号；更新写**新版本路径**（禁原地 `os.replace` 覆盖 GPU Pod 缓存目录） | 构建规则：`matrix`/`pool`/`feature`；落地：`aliyun-data-build` |
| 云上原始数据源 | PolarDB 只读库（`gild_normal_quant` / `gogoal_normal_quant`）+ `/lakebase/public/data/`（`minData` 等）+ `/lakebase/public/raw/` | **仅用于构建标准数据**，严禁在 factor / strategy 中直接消费；云上**废弃 `private/raw/`** | 字典查询：`gild`/`gogoal`；只读查库：`aliyun-db-readonly`；直连构建：`aliyun-data-build` |
| 本地原始与矩阵层（保留） | `.data/raw/<source>/` · `.data/matrix/` | 仅承接 ricequant / ifind / fmp 等 API 或本地数据；遵循原 class-base 管线 | `auto-data` 各数据源 skill + `matrix` |

### 双 Index 架构与反模式

- **双 Index（`MultiIndex(ann_date, biz_date)`）**：所有时序 matrix 保留公告/可见日 `ann_date` 与业务/报告期 `biz_date`（行情类 `ann == biz`）。消费端 `MatrixAdapter.get_matrix(name, T=截面日期)` 自动 PIT 切片（`ann_date <= T` + `groupby biz_date.last`）。`Dependency.pit_anchor` 已废弃。
- **严禁反模式**：
  - ❌ 在 factor / strategy 代码中直接读取原始表/文件或 `import MatrixAdapter` 绕过 `Dependency`
  - ❌ 直接 `df.to_parquet('.../matrix/xxx.parquet')` 跳过 class-base 管线（导致 `.md` 缺失、catalog 漂移）
  - ❌ 在 `data/pipeline/` 写 matrix/pool/feature 构建脚本（构建脚本按类型归口 `data/{matrix,pool,feature}/`）
  - ❌ 在单项目 `cache/` 中存放通用矩阵/股票池/特征，或在命名中混入项目名/轮次号
