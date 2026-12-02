# 炼金术师量化平台 — AlchemistQuantHub (AQH)

> agent + 人共治的量化研究平台

AI Agent 与研究员共同维护的端到端量化研究环境。**agent 主导长流程, 人在关键 checkpoint 审核**。平台标准化的是数据底座、runner、审计与最终因子/策略产物, 不强行标准化研究员的研究方法; 个性化因子/策略研究范式通过 private plugin 接入, 在开放研究过程中保留方法差异, 最终收敛成可追溯、可复用的 standard 产物。

```bash
bin/start.sh init      # 初始化环境 (uv sync + settings + agent 上下文)
bin/start.sh claude    # 启动 Claude 终端 (自动加载全部 plugin)
bin/start.sh codex     # 启动 Codex 终端 (同步 .agents/plugins marketplace)
bin/start.sh web       # 启动 Web 旁路由 (前端 :5173 + 后端 :8100)
```

---

## 项目是什么

一个把**量化研究流程交给 AI agent 长流程驱动**, 同时让研究员保留监督与决策权的项目工作台。它包含:

- **数据底座** — raw / matrix 双层准入 + factor|strategy 两域 (code|result) 数据池, 时间切分防未来信息, 命名 + 元数据强约束
- **因子 / 策略两层** — research 保留研究员方法个性, standard 统一产物契约, 两层严格分离
- **quant_core 横向收束** — BaseFactor 因子计算器 / 算子公式库 / 回测引擎 / 优化器 / 归因 / cache 全链路追溯
- **agent 编排层** — common / private plugin + 60+ skill 按 forward / align / backward 三步飞轮组织, 暴露给 Claude / Codex 自动发现
- **Web 旁路由** — 监控 / 查看 / 配置 / 轻编辑, 不取代 IDE 与终端
- **Frame 跟踪产物 (设计稿)** — 每个研究的定版结论封成独立的跟踪页面组, 各自以微服务存活, 随数据逐月更新 (规范 `frame/README.md`)
- **经验池** — 每轮 SPEC / 报告 / 失败教训沉淀, 跨用户跨会话 RAG 检索

## 为什么构建这个项目

量化研究天然存在四对张力, 本项目用一致的工程化方案把它们逐一收敛:

1. **探索 vs 复用** — research 层放任 agent 探索 (失败也无所谓), standard 层只保留通过审计的成熟产物
2. **算子封装 vs 公式自由** — 算子库不是函数包, 是已有 markdown 公式参考; agent 看公式自己写 pandas/numpy, 新公式优先留在 SPEC / 实现 / 经验记录中, 不再作为流程旁路由沉淀
3. **agent 自动 vs 人监督** — LLM 只判断与路由, 所有 deterministic 计算 (因子值 / IC / 优化 / 归因 / 打包) 由 quant_core runner 执行, 产物落 `.data/<mod>/result/` 与 `.data/cache/` 下由 `settings.yaml` 派生的子目录, 可追溯
4. **公共平台 vs 私域方法** — 公共能力沉淀为 common plugin / quant_core, 研究员自己的因子或策略研究范式沉淀为 private plugin; 平台统一管理输入、审计、产物与版本, 不吞掉方法差异

> 设计目标: 研究员从"手写每根 pipeline"中解放, 把精力投到"决策与审核"; agent 在严格的目录纪律 + SPEC 对齐 + 三步飞轮约束下, 长流程自跑而不失控。

---

## 模块

| # | 模块 | 路径 | 职责 |
|---|------|------|------|
| ① | 数据 | `data/` | 25+ 数据源接入脚本 (raw 维护); raw → matrix adapter 集中在 quant_core |
| ② | 因子 | `factor/` | 一级目录即 research (`factor/<author>/`); standard 入池 `.data/factor/code|result` 两域 |
| ③ | 策略 | `strategy/` | 一级目录即 research (`strategy/<author>/`); standard 入池 `.data/strategy/code|result` (RQAlphaPlus 风格 init+handle_bar) |
| ④ | Agent | `agent/` | common/private plugins + skills + gateway 集中管理, 60+ skill |
| ⑤ | Web | `web/` | 旁路由可视化 (三级菜单 + 多主题), 不替代 IDE |
| ⑥ | quant_core | `quant_core/` | 横向标准化收束 (factor BaseFactor + 算子公式 / data adapter / strategy 引擎 / scorer / optimizer / runtime) |
| ⑦ | logs | `logs/` | 长跑任务运行态与本地排障 (不入版本) |
| ⑧ | Frame **(设计稿, 未实施)** | `frame/` | 研究的固定跟踪产物: 路径与研究目录镜像对齐; 封板指向研究的 SPEC 版本与 round; 处理过程抽成 standalone 代码, 只读数据层; 每个 frame 自带 package.json, 独立起服务、更新数据、定时推送 (当前只本地) |

## 数据三层

```
.data/
├── raw/<source>/...                       第 1 层: 原生路径, 不可直接消费
├── matrix/<unique_name>.parquet + .md     第 2 层: 唯一消费入口, 5 形态强约束
├── factor/                                第 3 层 (因子两域):
│   ├── code/<cat>/<name>/v{N}/            standard 因子包 (factor.py + 模型 artifacts)
│   └── result/{<cat>/<name>/, research/<author>/<name>/}   raw score + meta (锚定 code 版本)
├── strategy/                              第 3 层 (策略两域, 对称)
└── cache/<user>_<module>_<name>/          杂项临时 (factor/strategy 之外)
```

| 层 | 命名 | 谁能写 | 谁能读 |
|----|------|-------|-------|
| raw | 按数据源原生路径 | data/pipeline/<source>/ 接入脚本 | 仅 adapter |
| matrix | `<src>_<region>_<asset>_<cat>_<dt>_<ind>.parquet` + 同名 `.md` (4 节强制) | `quant_core.data.matrix.MatrixBuilder` | `quant_core.data.matrix.MatrixAdapter` |
| factor/strategy 两域 | code: `.data/<mod>/code/<cat>/<name>/v{N}/`; result: `.data/<mod>/result/<cat>/<name>/score.parquet` (standard) 或 `result/research/<author>/<name>/` (探索期) | standardize 写 code; pipeline/runner/CacheWriter 写 result | 全模块 (经 `quant_core.runtime.paths` 解析) |
| cache (杂项) | `<user>_<module>_<name>/<indicator>.parquet` + `meta.md` | CacheWriter | 全模块 |

> raw 不可被因子/策略/Web 直接消费; 所有消费必经 matrix 层 (统一格式 + 时间切分防未来信息)。

## 项目结构

```
AlchemistQuantHub/
├── data/               ① 数据接入脚本 (25+ 数据源 raw 落地) + registry.yaml (编辑格式, registry-sync 入库)
├── factor/             ② 因子 research (一级即 research, factor/<author>/<name>/)
├── strategy/           ③ 策略 research (strategy/<author>/<cat>/<name>/)
├── agent/              ④ Agent 编排层
│   ├── plugins/        common + public + private 三层 (平台能力 / 团队标准范式 / 个人自留)
│   ├── skills/         skill 源码, 按 domain 分组 (data / factor / strategy / scaffold / shared / compute / web)
│   ├── subagents/      专属 subagent (quant-spec-auditor / auto-data-ops)
│   └── gateway/        scheduler + task_queue
├── web/                ⑤ React + FastAPI 旁路由
├── frame/              ⑧ 研究定版结论的固定跟踪页 (设计稿; 每个 frame 独立微服务, 规范见 frame/README.md)
├── quant_core/         ⑥ 横向收束工具 (factor / data / strategy / scorer / optimizer / runtime / spec / version)
├── config/             settings.example.yaml → settings.yaml
├── bin/                start.sh + sync_agent_context.py
├── logs/               运行日志
├── tests/              单测 (合成数据)，定时清理
├── scripts/            standalone脚本区，定时清理
├── tmp/                临时产物区，定时清理
│
│── 本地数据 / 产出 ─────────────────────────────
└── .data/              (状态快照与注册声明统一收口 PostgreSQL aqh_state — state_db.url)
    ├── raw/            数据源原生落地
    ├── matrix/         统一格式 (唯一消费入口)
    ├── factor/         因子两域 (code: standard 包 / result: raw score)
    ├── strategy/       策略两域 (对称)
    ├── cache/          杂项临时 (factor/strategy 之外)
    └── experience/     经验池 (每轮失败/成功记录)
```

## Plugin 分层

plugin 按物理目录三层: `agent/plugins/common/` 平台能力, `agent/plugins/public/` 团队公开维护的标准范式 (aqh-plugins 注册表分发), `agent/plugins/private/` 个人自留。`marketplace.json#tier` 与目录一致:

- **common plugin**: 公共 AI 能力, 如 `auto-data` / `auto-scaffold` / `auto-literature` / `auto-compute` / `auto-web`
- **private plugin**: 研究范式插件, 如 `auto-factor-replicate` / `auto-strategy-replicate`; 过程开放, 但输入只能来自 `.data/matrix` / `.data/cache` / standard 产物, 输出必须收敛到 standard factor / strategy
- **research 流程路由**: private plugin 必须在 `factor|strategy/<author>/.../manifest.json#pipeline_method` 写明 `plugin / method / workflow_kind / entry_command`, 再由 StateIndex 聚合

## 个性化研究方法接入

AQH 的核心边界是: **研究方法开放, 标准产物统一**。研究员可以把自己认可的因子/策略研究范式封装成 private plugin, 例如当前的 `auto-factor-replicate`, 以及未来可能出现的 `auto-factor-*` / `auto-strategy-*` 方法插件。

private plugin 不直接把某个研究流派写死进平台内核, 也不替代 `quant_core` 做计算; 它只负责调度、门控、监控与经验沉淀, 实际任务由 skill 组织, deterministic 计算仍由 `quant_core` runner 执行。

```
研究员方法
  -> private plugin (调度 / 门控 / 监控)
  -> factor|strategy/<author>/.../manifest.json#pipeline_method
  -> StateIndex 聚合 (quant_core.state_index)
  -> spec / construct / backtest / align / experience
  -> standard skill
  -> .data/factor|strategy/code|result 两域 + data/pipeline
```

落地约束:

- **输入统一**: private plugin 只能消费 `.data/matrix` / 两域 result / 杂项 cache / standard 产物, 不直接消费 raw
- **过程开放**: research 目录允许保留不同研究员、不同方法、不同轮次的探索痕迹
- **路由可追溯**: 每个 research 项目的 `manifest.json#pipeline_method` 记录 `plugin / method / workflow_kind / entry_command / skills`
- **出口统一**: 每个 private plugin 必须有 `standard` skill, 最终只能产出标准 factor / strategy
- **依赖单向**: plugin / skill 可以依赖 `quant_core`, `quant_core` 不反向依赖任何 plugin / skill

## 多人多方案治理

平台用目录命名空间 + manifest + StateIndex 管理不同人、不同研究方案:

- **不同人**: `factor/<author>/<factor_name>/` 与 `strategy/<author>/<cat>/<strategy_name>/` 以 `<author>` 隔离研究过程, 研究员可以保留自己的 SPEC、rounds、对齐报告与经验记录
- **不同方法**: 同一个研究主题可以由不同 private plugin 或不同 `pipeline_method.method` 推进, 差异写入 manifest, 由 StateIndex 聚合展示
- **不同成熟度**: research 是探索事实源; standard 是通过审计后的稳定产物库, 用不可变版本管理, 可被其他研究员、策略、Web 与数据管线复用
- **不同视角**: `auto-scaffold:audit` 检查目录 / manifest / StateIndex 一致性, `plugin-contract-audit` 检查 private plugin 契约, `workflow-audit` 检查研究工作流语义
- **不同入口**: Web 后续按 factor / strategy 下的研究插件二级菜单展示监控页; 终端仍通过 plugin command + skill 执行深度研究

## Agent 编排速查

```
forward (执行) ── align (审计) ── backward (沉淀)
   │                  │                  │
   写代码/跑回测     检查 SPEC / 锚点    沉淀经验 / 更新池
```

| 模块 | forward | align | backward |
|------|---------|-------|---------|
| 数据 | data-fetch / matrix | data-align / dq | matrix-update / catalog-rebuild |
| 因子 research | factor-research / factor-quick-test | factor-align (本轮+全局) | factor-experience |
| 因子 standard | factor-standardize | factor-standard-audit | factor-pool-update |
| 策略 research | strategy / construct / backtest | align (7 层) | experience |
| 策略 standard | strategy-standardize | strategy-standard-audit | strategy-pool-update |

> 任何 forward 必须有对应 align (审计闭环) — 不允许跳过。

## Web 旁路由

```bash
bin/start.sh web     # 前端 :5173 + 后端 :8100
```

三级菜单 (顶部 6 模块 / 侧边子功能 / 右侧详情) + 多主题, 上收**配置 / 触发 / 监控 / 查看 / 轻编辑**, 深度对话和代码调试仍在 IDE + Claude / Codex 终端完成。

---

## 快速开始

```bash
# 1. 准备配置
cp config/settings.example.yaml config/settings.yaml   # 按需修改数据库 / API 密钥

# 2. 安装依赖
uv sync                                                # 核心
uv sync --all-extras                                   # 全量 (含可选)

# 3. 初始化
bin/start.sh init                                      # 创建 .venv + 注册 agent 上下文

# 4. 启动
bin/start.sh claude                                    # Claude 终端 (推荐)
bin/start.sh codex                                     # Codex 终端 (代码介入模式)
bin/start.sh web                                       # Web 平台 (后台研究 + 监控)
```

### 环境要求

- **Python ≥ 3.13** (≥ 3.14 暂不支持, rqalpha 依赖冲突)
- **uv** 管理虚拟环境与依赖, venv 路径 `.venv/`
- 配置加载优先级: 环境变量 `AQH__SECTION__KEY` > `config/settings.yaml` > `config/settings.example.yaml`

---

## 文档导航

| 你想了解 | 看哪里 |
|---------|--------|
| 顶层架构 / 设计原则 | 本文件 |
| agent 行为规范 / 约束 | `CLAUDE.md` (= `AGENTS.md`) |
| 模块用途与操作规范 | `<module>/README.md` (data / factor / strategy / agent / web / quant_core) |
| 数据源元数据 (机读) | `data/registry.yaml` (编辑格式) → 统一状态库 `aqh_state.raw_registry` (运行时读取口, `registry-sync` 导入) |
| matrix 元数据 | `.data/matrix/<name>.md` (4 节强制) + `.data/matrix/CATALOG.md` |
| skill 入口文档 | `agent/skills/<domain>/<skill>/SKILL.md` |
| 插件清单 | Claude: `.claude-plugin/marketplace.json`; Codex: `.agents/plugins/marketplace.json` + `agent/plugins/{common,private}/*/.codex-plugin/plugin.json` |
