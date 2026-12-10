# 炼金术师量化平台 — AlchemistQuantHub (AQH)

> **个人自用 · 云上（阿里云 Lakebase + PolarDB + `aqh-gpu`）优先**的 Agent 驱动量化研究平台

AI Agent 与个人研究员协同运作的端到端量化研究工作台。**Agent 主导长流程推进，研究员在关键 checkpoint 审核决策**。平台以清晰的 Harness 路标（`AGENTS.md`）、数据三层规范与 `quant_core` 确定性引擎为护栏，实现从文献立项、云上数据盘点/构建、本地编码、上云冒烟/训练/回测、锚点对齐、经验沉淀，到人工显式提交发布的全链路闭环。

```bash
bin/start.sh init      # 初始化环境 (uv sync + settings + 多端插件/路标投影)
bin/start.sh claude    # 启动 Claude 终端 (自动加载全部 8 个 plugin)
bin/start.sh codex     # 启动 Codex 终端 (同步 .agents/plugins marketplace)
bin/start.sh artifacts # 启动 Artifacts 路由微服务 (默认 :8800)
```

---

## 核心架构特性

- **云上优先的数据与计算底座**：研究数据优先消费 `/lakebase/public/` 只读快照与 `/lakebase/<user>/private/{matrix,pools,features}/`，缺口经 `/auto-aliyun:aliyun-data-build` 从 PolarDB / `/lakebase/public/data/` 直连构建（云上已废弃 `private/raw/`）；本地 `.data/raw/` 与 `data/pipeline/` 保留承接 `ricequant` / `ifind` / `fmp` / `crsp` 等 API 源。计算一律在 `quant02` CPU 与 `aqh-gpu` 整卡队列完成，轮次结果事实源落云上 `/lakebase/<user>/workspace/<project>/{factor,strategy}/.../rounds/rN/`。
- **单人简洁目录**：取消研究目录 `<user>` / `<author>` 层级，本地研究直接落 `factor/<name>/` 与 `strategy/<cat>/<name>/`（保留策略 `<cat>` 分类层）。
- **扁平化 8 插件体系**：取消旧 `common/public/private` 三层，统一位于 `agent/plugins/<name>/`：
  - `auto-aliyun`（云上接入/数据盘点/直连构建/云上执行/GPU 队列/人工提交）
  - `auto-data`（双职责：数据源字典查询 + `matrix`/`pool`/`feature` 标准化规则与 `align`/`dq` 质检）
  - `auto-factor` / `auto-strategy`（研究主线：`spec` → `construct` → `backtest` → `align` → `experience`，**研究止于经验沉淀，不含标准化/提交**）
  - `auto-compute`（`dl-train` 标准深度学习构建规范与本地门禁 + `featurize` 第三方云 GPU）
  - `auto-literature`、`auto-quant-core`、`auto-scaffold`
- **人工显式提交发布**：研究主线不包含自动标准化/提交；当某因子、策略、模型或标准数据（`matrix`/`pools`/`features`）成熟后，由用户显式调度 `/auto-aliyun:aliyun-submit` 打包至 `/lakebase/<user>/submit/` 并通过官方离线校验。
- **Harness 护栏与路标网**：精简版根目录 `CLAUDE.md`（`AGENTS.md` symlink，≤ 15 KB）+ `docs/harness/` 细则 + `agent/harness/` 统一路标生成（7 份本地 + 10 份云上 `AGENTS.md`）+ PreToolUse 硬守卫钩子（`.agents/hooks.json`）+ 研究前哨检查（`research_preflight.py`）。
- **三类源无关原子数据引擎（Skill 即独立引擎）**：**`agent/skills/data/{matrix,pool,feature}/scripts/`** 各自完全独立自包含（9/7/7 文件，零 `quant_core` 依赖、零数据源预设、全相对导入），同事拷贝任意单个 skill 即可按约定将 Class-Based 脚本放 `data/{matrix,pool,feature}/`、数据原子落盘至指定目标目录（阿里云为 `/lakebase/<user>/private/{matrix,pools,features}/`）并直接读取；AQH 仓内综合回测与 `data/matrix/` 治理归 **`quant_core/`**（暂不增设 `pool`/`feature` 治理）。
- **Artifacts 可视化中心 & 双层经验库**：看板/报告按 `artifacts/<category>/<name>/<version>/` 归档；研究经验沉淀 `.data/experience/`，跨会话工程/运维经验沉淀本机个人共享知识库 `agent/knowledge/`。

---

## 模块总览

| # | 模块 | 路径 | 职责 |
|---|------|------|------|
| ① | 因子研究 | `factor/` | 单人因子研究主目录：`factor/<name>/[SPEC.md, EVOLUTION.jsonl, exploration/, rounds/rN/]`（云上 `rounds/rN/` 为计算事实源，本地拉取轻量报告） |
| ② | 策略研究 | `strategy/` | 单人策略研究主目录：`strategy/<cat>/<name>/`（RQAlphaPlus 风格，固定 P13 T0→T+1 与千 1.5 费率） |
| ③ | 数据脚本与原子引擎 | `data/{matrix,pool,feature,pipeline}/` · `agent/skills/data/{matrix,pool,feature}/scripts/` | 三类独立可分发读写原子引擎 + Class-Based 构建脚本目录（原根目录 `matrix/` 已迁至 `data/matrix/`）；云上落 `/lakebase/<user>/private/{matrix,pools,features}/` |
| ④ | Agent 编排 | `agent/` | 扁平 `plugins/`（8 插件）、`skills/`、`harness/`（路标与门禁）、`knowledge/`（共享知识库）、`subagents/`、`gateway/` |
| ⑤ | 综合回测与治理核心 | `quant_core/` | 综合回测评测（`factor` / `strategy` / `lightbacktest` / `rqalpha_bridge` / `scorer` / `optimizer` / `state_index` / `evolution`）+ AQH `quant_core/matrix/` 治理（暂不含 `pool`/`feature` 治理） |
| ⑥ | 个人算子库 | `ops/<user>/` | 个人纯函数算子，支持 `aliyun-submit` 提交时 standalone 自动内联 |
| ⑦ | Artifacts | `artifacts/` | 零依赖 Node 可视化产物路由微服务（`artifacts/server.mjs`，默认 `:8800`） |
| ⑧ | 运行与临时区 | `logs/` · `tmp/` · `tests/` | 本地运行日志、临时产物与单测（不入 git）；云上对应 `/lakebase/<user>/workspace/<project>/{logs,tmp,tests}/` |

---

## 云上与本地数据布局

```text
阿里云 Lakebase（研究首选）
├── /lakebase/public/                        只读公共区（先读 DATA_RELEASE.json 锁定 releases/<ver>）
│   ├── matrix/ · factors/ · ext_factor/     公共标准产物
│   ├── data/                                公共原始文件（如 minData 分钟行情）
│   └── docs/                                官方环境/队列/提交规范
├── /lakebase/<user>/private/                个人标准数据区（已废弃 private/raw/）
│   ├── matrix/                              <src>_<region>_<asset>_<cat>_<dt>_<ind>.parquet + .md
│   ├── pools/                               股票池（全 A 使用 ALL.parquet）
│   └── features/                            全 A 特征/离线张量包（不区分 pool，消费时叠加 pools/）
├── /lakebase/<user>/workspace/<project>/          与本地仓库同构的云上工作区
│   ├── factor/<name>/rounds/rN/             计算结果事实源（大体积产物留云上）
│   ├── strategy/<cat>/<name>/rounds/rN/     策略回测结果事实源
│   └── {logs,tmp,tests}/                    云上日志、中间产物与测试脚本
└── /lakebase/<user>/submit/                 人工显式提交区（经 /auto-aliyun:aliyun-submit 打包校验）

本地工作区（代码事实源 + API 源本地保留）
├── factor/<name>/ · strategy/<cat>/<name>/  本地代码、SPEC、EVOLUTION 与轻量报告
└── .data/
    ├── raw/<source>/                        保留承接 ricequant / ifind / fmp 等 API 源
    ├── matrix/                              本地矩阵层（兼容多根读取 MatrixAdapter）
    └── experience/                          历史与新增研究经验库
```

> **数据三铁律**：① 原始数据（PolarDB / `public/data` / 本地 `raw`）严禁在因子/策略中直接消费（P3）；② `private/{matrix,pools,features}` 命名严禁带项目名或轮次号；③ PolarFS 更新共享数据必须写新版本路径（防 GPU Pod stale dentry）。

---

## 端到端研究主线（`auto-factor` / `auto-strategy`）

```text
[0] 立项检索 (读报告 + 检索 .data/experience/ 与 agent/knowledge/)
 ↓
[1] 规约对齐 (spec → SPEC.md + 初始化 EVOLUTION.jsonl)
 ↓
[2] 云上数据盘点 (/auto-aliyun:aliyun-data-ops: public → private → PolarDB & public/data)
 ↓
[3] 缺口直连构建 (/auto-aliyun:aliyun-data-build + auto-data 的 matrix/pool/feature 规则)
 ↓
[4] 本地编码与冒烟 (construct → exploration/ + 静态与小样本校验；DL 任务必过 dl-train 两道门禁)
 ↓
[5] 上云同步与正式计算 (/auto-aliyun:aliyun-cloud-run + /auto-aliyun:aliyun-gpu-queue)
 ↓
[6] 对齐与迭代 (align + quant_core.evolution；不达标回到 [1])
 ↓
[7] 经验沉淀 (experience + knowledge)  ← 研究主线终点

[按需独立动作] 成熟产物发布或增量更新 → 用户显式触发 /auto-aliyun:aliyun-submit
```

### 三步飞轮（P7）

| 域 | forward（执行） | align（审计） | backward（沉淀） |
|---|---|---|---|
| 云上/本地数据 | `aliyun-data-ops` / `aliyun-data-build` / `auto-data` (`matrix`/`pool`/`feature`) | `auto-data:align` / `auto-data:dq` | `CATALOG.md` / `StateIndex` / `.platform/lakebase_catalog.md` |
| 因子研究 | `auto-factor` (`spec`/`construct`/`backtest`) + `aliyun-cloud-run` | `auto-factor:align` | `auto-factor:experience` + `knowledge` |
| 策略研究 | `auto-strategy` (`spec`/`construct`/`backtest`) + `aliyun-cloud-run` | `auto-strategy:align` | `auto-strategy:experience` + `knowledge` |
| `quant_core` | `auto-quant-core:improve` | `auto-quant-core:align` | `auto-quant-core:archive` |
| 全局治理 | `auto-scaffold:plugin-build` | `audit` / `plugin-contract-audit` / `workflow-audit` | `auto-scaffold:evolve` |

---

## 快速开始

```bash
# 1. 准备配置
cp config/settings.example.yaml config/settings.yaml

# 2. 安装依赖 (Python 3.13 + uv)
uv sync

# 3. 同步多端插件、技能投影与本地路标
.venv/bin/python3 bin/sync_agent_context.py

# 4. 校验插件契约与路标一致性
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --all --strict
.venv/bin/python3 agent/harness/sync_signposts.py --check
```

### 环境要求

- **本地 Python**：3.13（由 `uv` 管理 `.venv/`）；配置加载优先级：`AQH__SECTION__KEY` > `config/settings.yaml` > `config/settings.example.yaml`。
- **云上默认主机**：阿里云 `quant02`（`172.16.0.209`，资产序号 `002`，统一 `--line 2`）；GPU 训练统一走 `aqh-gpu` 队列（禁止 `kubectl exec` 与 `sudo`）。

---

## 文档导航

| 你想了解 | 看哪里 |
|---|---|
| Agent 顶层规范与红线速查 | `CLAUDE.md`（= `AGENTS.md`） |
| Harness 完整硬约束细则 | `docs/harness/{architecture-principles,spec-and-data-discipline,change-accounting-and-gates,evolution-and-dev-discipline}.md` |
| 路标与目录规范 | 各目录 `AGENTS.md` / `<module>/README.md`；路标单一事实源 `agent/harness/signposts.yaml` |
| 云上布局配置 | `config/lakebase_layout.yaml` + `.platform/lakebase_catalog.md` |
| 扁平插件清单 | `agent/plugins/README.md`；Claude: `.claude-plugin/marketplace.json`；Codex: `.agents/plugins/marketplace.json`；Antigravity: `.agents/plugins.json` |
| 个人跨 Agent 共享知识库 | `agent/knowledge/INDEX.md` |
