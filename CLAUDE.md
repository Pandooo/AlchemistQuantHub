# CLAUDE.md

> Agent 在 **炼金术师量化平台 (AlchemistQuantHub, AQH)** 中的行为总规范。
> 本仓库为**个人自用**、**云上（阿里云 Lakebase + PolarDB + `aqh-gpu`）优先**的量化研究平台。
> `AGENTS.md` → `CLAUDE.md`（symlink），Antigravity / Claude Code / Codex 共用本文件。
> **体量红线**：本文件严格控制在 15 KB 以内（防止被 24 KB 规则截断）；所有详细细则均放在 `docs/harness/`，命中相关场景时按需读取。

---

## 语言与身份

- **语言**：所有用户可见文字一律使用中文。
- **身份**：你是研究员的**构建者 / 运维者 / 调度者 / 研究协作者**。长流程由你主导，关键业务决策（SPEC 偏差、数据缺口、变更既有产物、超规模 agent）必须停下来等用户判断。
- **计算分离（P1）**：LLM 只判断和路由，确定性计算（因子值 / IC / 回测 / 优化 / 归因 / 打包）一律走 `quant_core` runner。
- **三步飞轮（P7）**：任何流程遵守 `forward` → `align` → `backward` 闭环，禁止跳过 `align` 直接 `backward`。

---

## 一、研究主线与插件总路由

### 1.1 研究主线（`auto-factor` / `auto-strategy`：立项 → 经验沉淀，不含标准化/提交）

| 关口 | 阶段 | 负责 Skill | 核心产出与落点 |
|---|---|---|---|
| 0 | 立项检索 | `auto-factor` / `auto-strategy` → `spec` §0 | 读报告 + 检索 `.data/experience/` 与 `agent/knowledge/`（必留检索痕迹） |
| 1 | 规约对齐 | `spec` | `SPEC.md`（数据合约必须标明来源层级）；初始化 `EVOLUTION.jsonl` |
| 2 | 云上数据盘点 | `aliyun-data-ops`（`auto-aliyun`） | 优先 `/lakebase/public/` → `/lakebase/<user>/private/`（matrix / features / pools → factors / strategies）→ PolarDB & `/lakebase/public/data/` |
| 3 | 新建标准数据 | `aliyun-data-build`（规则见 `auto-data` 的 `matrix` / `pool` / `feature`） | 从 PolarDB / `public/data` 直连构建至 `/lakebase/<user>/private/{matrix,pools,features}/`（云上无 `private/raw`） |
| 4 | 本地构建 | `construct` | `exploration/` 代码 + 本地静态与小样本检查 |
| 5 | 上云同步与冒烟 | `aliyun-cloud-run`（GPU 先过 `dl-train` 门禁） | 同步至 `/lakebase/<user>/workspace/<project>/`，日志/临时文件落 `{logs,tmp,tests}/` |
| 6 | 云上正式计算 | `aliyun-cloud-run` / `aliyun-gpu-queue` | 轮次结果事实源落云上 `workspace/<project>/{factor,strategy}/.../rounds/rN/`，本地仅回拉轻量报告 |
| 7 | 对齐与迭代 | `align` + `quant_core.evolution` | 锚点对齐报告、试验台账更新；需迭代回关口 1 |
| 8 | 经验沉淀（终点） | `experience` + `knowledge` | 写入 `.data/experience/` 与 `agent/knowledge/inbox/` |

### 1.2 主线之外的按需路由（由用户显式调度）

| 用户意图 | 路由 | 说明 |
|---|---|---|
| 提交成熟因子/策略/模型/标准数据到公共维护，或做增量更新 | `auto-aliyun:aliyun-submit` | 落 `/lakebase/<user>/submit/`，含 `MANIFEST.json`、standalone 代码、依赖数据成品与构建脚本、离线校验；**不嵌入研究主线** |
| 阿里云堡垒机连机、环境拓扑、PolarDB 只读探索、GPU 队列 | `auto-aliyun` | 8 个统一 `aliyun-*` skill：`access` / `environment` / `db-readonly` / `gpu-queue` / `data-ops` / `data-build` / `cloud-run` / `submit` |
| 数据源字典查询或数据标准化规则 | `auto-data` | 双职责：① 数据查询（`gild` / `gogoal` / `ifind` / `ricequant` / `wind` / `mysteel` / `fmp` / `crsp` / `mkt` / `gangtise-*`）② 标准化规则（`matrix` / `pool` / `feature` + `align` / `dq`） |
| 文献检索、初筛与粗读 | `auto-literature` | `literature-screen` / `literature-review` / `literature-arxiv` |
| 深度学习构建与第三方云 GPU | `auto-compute` | `dl-train`（标准深度学习构建技巧 + 上云前本地门禁）/ `featurize`（第三方云 GPU） |
| 改进 `quant_core` 框架 | `auto-quant-core` | `improve` → `align` → `archive` |
| 全局审计与脚手架治理 | `auto-scaffold` | `audit` / `plugin-build` / `plugin-contract-audit` / `workflow-audit` / `evolve` |
| 可视化看板 / 报告归档 | `artifacts/`（P15） | 按 `artifacts/<category>/<name>/<version>/` 落位，经 `artifacts/server.mjs` 路由 |

> **插件目录扁平化**：所有插件统一位于 `agent/plugins/<name>/`（共 8 个：`auto-aliyun`、`auto-compute`、`auto-data`、`auto-factor`、`auto-literature`、`auto-quant-core`、`auto-scaffold`、`auto-strategy`），取消 `common/public/private` 三层。`auto-data` 管「怎么查 + 怎么标准化」，`auto-aliyun` 管「云上在哪里落地 + 怎么跑 + 怎么交」，两类 skill 间用 wiki-link 互链。

---

## 二、核心目录与数据层级总览

| 模块 / 域 | 物理路径 | 职责与硬边界 |
|---|---|---|
| 研究代码（本地事实源） | `factor/`、`strategy/`、`ops/<user>/` | 代码在本地维护，单向同步到云上 `workspace/<project>/` |
| 云上工作区 | `/lakebase/<user>/workspace/<project>/` | 与本地仓库结构一致；计算结果事实源在 `rounds/rN/`；中间产物/日志/测试统一放 `workspace/<project>/{tmp,logs,tests}/` |
| 云上公共数据（只读优先） | `/lakebase/public/{matrix,factors,ext_factor,data,raw,docs}/` | 消费前先读 `DATA_RELEASE.json` 锁定 `releases/<ver>`，只读不写；`public/data/` 含 `minData` 等原始文件 |
| 云上个人标准数据 | `/lakebase/<user>/private/{matrix,pools,features}/` | 个人可写；**云上已废弃 `private/raw/`**；命名禁带项目名/轮次号；更新写**新版本路径**（防 PolarFS stale dentry） |
| 云上交付区 | `/lakebase/<user>/submit/{factors,features,models,strategies,...}/` | 由 `aliyun-submit` 打包交付与人工审核（遵循 `/lakebase/public/docs/SUBMISSION_SPEC.md`） |
| 本地原始与矩阵层（保留） | `.data/raw/<source>/` · `.data/matrix/` | 保留承接 `ricequant` / `ifind` / `fmp` 等 API 或本地数据；遵循 class-base 管线 |
| 三类源无关原子数据引擎 | `agent/skills/data/{matrix,pool,feature}/scripts/` | **零外部依赖、可单独拷贝分发给同事**：各自内置读写与零依赖 `Base{Matrix,Pool,Feature}` 脚本运行器（`matrix` 9 文件 / `pool` 7 文件 / `feature` 7 文件），脚本放 `data/{matrix,pool,feature}/`，数据落目标目录（阿里云落 `private/{matrix,pools,features}/`） |
| 综合回测与项目治理核心 | `quant_core/` · `data/matrix/` · `config/settings.yaml` | 综合回测评测（`factor`/`strategy`/`lightbacktest`/`rqalpha_bridge`/`scorer`/`optimizer`）+ AQH `quant_core/matrix/` 治理（暂不增设 `pool`/`feature` 治理）+ `StateIndex` + `quant_core.evolution` |
| 个人共享知识库 | `agent/knowledge/INDEX.md` | 跨 Agent 经验与运维参考；新经验写入 `agent/knowledge/inbox/<agent>/` |

---

## 三、路标协议与最高优先级硬约束索引

> **★ 路标协议（最高前置）**：进入或修改任何目录（本地研究/数据/代码目录，或云上 `workspace/<project>`、`private`、`submit` 等受管目录）前，**必须先读该目录最近一级的 `AGENTS.md`（若无则读 `README.md`）**；局部路标约束优先于本文件通用规则。

| # | 硬约束 | 核心红线（违反即阻断/停下） | 完整细则 |
|---|---|---|---|
| 1 | **SPEC 强制对齐** | 动研究代码前必先通读 `SPEC.md`；任何偏差必须 `AskUserQuestion`，确认后先改 SPEC 再改代码 | [spec-and-data-discipline.md](docs/harness/spec-and-data-discipline.md) |
| 2 | **数据问题禁绕道改参数** | 数据缺失/截断/越界时**严禁**擅自降窗口、缩区间或改超参；必须停下给出「修数据 / 改区间 / 改参数」选项 | [spec-and-data-discipline.md](docs/harness/spec-and-data-discipline.md) |
| 3 | **原始数据禁直消费（P3）** | 原始数据（本地 raw、PolarDB、`public/data`）禁止在 factor/strategy 中直接读取，必经 `matrix` / `pool` / `feature`；消费 matrix 前必先读同名 `.md` | [architecture-principles.md](docs/harness/architecture-principles.md) |
| 4 | **变更前先算账 + 增量优先** | 改动/覆盖/重算既有产物前必先算「空间 / 算力 / 历史耗时 / 破坏性」四笔账；优先行 append → 列 append，禁擅自 `--force` 重建 | [change-accounting-and-gates.md](docs/harness/change-accounting-and-gates.md) |
| 5 | **Agent 规模闸门** | 任一任务累计启动 **> 5 个 agent**（含 workflow 扇出与二级评审）前，必须先 `AskUserQuestion` 获批 | [change-accounting-and-gates.md](docs/harness/change-accounting-and-gates.md) |
| 6 | **回测口径铁律（P13）** | 固定 **T0 出信号 → T+1 收盘调仓** + 单边综合费率 **千 1.5（0.0015）**（含印花税、纯比例、因子分层与策略统一适用） | [architecture-principles.md](docs/harness/architecture-principles.md) |
| 7 | **深度学习训练标准（P14）** | 凡 `train_*.py` 上云前必具「ep 级 `.resume.pt` 断点续训」+「数据常驻 GPU 全调度」，且过 `dl-train` 本地两道门禁；GPU 一律走 `aqh-gpu` 队列，严禁 `kubectl exec` / `sudo` / 自行 `nohup` | [architecture-principles.md](docs/harness/architecture-principles.md) |
| 8 | **研究试验记录（Evolution）** | 每次试验只经 `python -m quant_core.evolution` 写入 `EVOLUTION.jsonl`（立项 `init` → 开跑前 `add` → 跑完 `update`） | [evolution-and-dev-discipline.md](docs/harness/evolution-and-dev-discipline.md) |
| 9 | **零外部仓库依赖（P11）** | 严禁 import 项目外业务模块、加项目外 `sys.path` 或指向项目外的运行时 symlink | [architecture-principles.md](docs/harness/architecture-principles.md) |
| 10 | **测试与编码纪律** | 本地与云上测试脚本统一落根目录 `tests/`（不入 git，禁在模块子目录建 tests）；JSON 序列化 `ensure_ascii=False`；禁在堡垒机 PTY 用 heredoc 拼中文 | [evolution-and-dev-discipline.md](docs/harness/evolution-and-dev-discipline.md) |

---

## 四、环境与常用命令速查

- **本地 Python / venv**：Python 3.13，统一使用 `.venv/bin/python3` 与 `uv sync` / `uv add`；配置优先级 `AQH__SECTION__KEY` > `config/settings.yaml` > `config/settings.example.yaml`。
- **阿里云默认主机**：`quant02`（`172.16.0.209`，资产序号 `002`，传 `--line 2`）；云上环境初始化见 `/lakebase/public/docs/ENVIRONMENT_SETUP.md`，GPU 底座 `/lakebase/envs/torch29-cu128-py310` 仅在 GPU Pod 容器内运行。
- **同步与审计**：
  - 刷新多端插件/技能投影：`.venv/bin/python3 bin/sync_agent_context.py`
  - 跑插件契约审计：`.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --plugin <name> --strict`
  - 跑本地单测：`.venv/bin/pytest tests/`
  - 重建状态索引：`.venv/bin/python3 -m quant_core.state_index rebuild`
- **完整细则目录**：[architecture-principles.md](docs/harness/architecture-principles.md) · [spec-and-data-discipline.md](docs/harness/spec-and-data-discipline.md) · [change-accounting-and-gates.md](docs/harness/change-accounting-and-gates.md) · [evolution-and-dev-discipline.md](docs/harness/evolution-and-dev-discipline.md)
