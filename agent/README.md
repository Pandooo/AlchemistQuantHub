# ④ Agent 模块 (agent/)

## 用途

集中管理 AQH 的扁平插件体系、规范 Skills、Harness 路标与门禁、个人共享知识库、Subagents 与调度网关。Agent 负责主导长流程推进，研究员在关键 checkpoint 做业务决策。

## 目录结构

```text
agent/
├── AGENTS.md                        本目录路标（由 agent/harness/sync_signposts.py 生成）
├── README.md                        本文档（Agent 编排总览与操作规范）
├── harness/                         Harness 路标与门禁单一事实源
│   ├── signposts.yaml               7 份本地 + 10 份云上 AGENTS.md 路标定义
│   ├── sync_signposts.py            生成/校验/部署本地与云上路标
│   └── research_preflight.py        研究关口自动前哨检查（SPEC / 数据源 / Evolution / dl-train）
├── knowledge/                       本机跨 Agent 个人共享知识库（Claude/Codex/Antigravity 共用）
├── plugins/                         扁平化插件目录（共 8 个，已取消 common/public/private 三层）
│   ├── auto-aliyun/                 阿里云接入、环境、DB、GPU 队列、云上盘点/构建/运行与人工提交（8 个 aliyun-* skill）
│   ├── auto-data/                   双职责：① 数据源查询字典 ② matrix/pool/feature 标准化规则与 align/dq 质检
│   ├── auto-factor/                 因子研究主线（spec → construct → backtest → align → experience）
│   ├── auto-strategy/               策略研究主线（spec → construct → backtest → align → experience）
│   ├── auto-compute/                深度学习构建标准与本地门禁（dl-train）+ 第三方云 GPU（featurize）
│   ├── auto-literature/             文献检索（arXiv）、清单筛选与粗读评估
│   ├── auto-quant-core/             quant_core 框架自迭代（improve / align / archive）
│   └── auto-scaffold/               全局审计、插件脚手架与契约校验
├── skills/                          Canonical Skill 源码（按业务域分组）
│   ├── aliyun/                      8 个统一 aliyun-* skill
│   ├── data/                        数据源查询 + matrix / pool / feature / align / dq
│   ├── factor/                      spec / construct / backtest / align / experience
│   ├── strategy/                    spec / construct / backtest / align / experience
│   ├── compute/                     dl-train / featurize（原 autodl 已合并入 featurize 并卸载）
│   ├── core/                        improve / align / archive
│   ├── literature/                  literature-screen / literature-review / literature-arxiv
│   └── scaffold/                    plugin-build / audit / plugin-contract-audit / workflow-audit / evolve / knowledge
├── subagents/                       专属 Subagent Profile（如 quant-spec-auditor；原 auto-data-ops 已废止并入 aliyun-data-ops）
├── mcp/                             自托管 MCP 服务（如 aqh-obsidian）
└── gateway/                         调度网关与 PreToolUse 硬守卫钩子（cc_hooks/agy_pre_tool_guard.py）
```

> 历史多人协作能力 `handoff` 已归档至 `archive/multi_user/handoff/`。

## 三步飞轮 (P7) Skill 矩阵

| 域 | forward（执行） | align（审计） | backward（沉淀） |
|---|---|---|---|
| 云上与本地数据 | `aliyun-data-ops` / `aliyun-data-build` / `auto-data`（源 skill + `matrix`/`pool`/`feature`） | `auto-data:align` / `auto-data:dq` | `CATALOG.md` / `StateIndex` / `.platform/lakebase_catalog.md` |
| 因子研究 | `auto-factor`（`spec` / `construct` / `backtest`）+ `aliyun-cloud-run` | `auto-factor:align` | `auto-factor:experience` + `knowledge` |
| 策略研究 | `auto-strategy`（`spec` / `construct` / `backtest`）+ `aliyun-cloud-run` | `auto-strategy:align` | `auto-strategy:experience` + `knowledge` |
| 成熟产物交付（人工触发） | `auto-aliyun:aliyun-submit`（打包 standalone + 依赖标准数据） | 官方离线校验 `validate_submission.py` | 人工审核与增量水位更新 |
| `quant_core` | `auto-quant-core:improve` | `auto-quant-core:align` | `auto-quant-core:archive` |
| 全局治理 | `auto-scaffold:plugin-build` | `audit` / `plugin-contract-audit` / `workflow-audit` | `auto-scaffold:evolve` |

## Skill 与 Plugin 路径约定

```text
agent/skills/<domain>/<skill-name>/
├── SKILL.md                   入口文档（用途 / 入口指令 / 参数 / 输出 / 上下游 / wiki-link 互链）
├── scripts/                   (可选) 确定性 Python 脚本
├── references/                (可选) 详细口径文档
└── templates/                 (可选) 报告或配置模板
```

`<domain>` ∈ `aliyun` / `data` / `factor` / `strategy` / `compute` / `core` / `literature` / `scaffold`。

```text
agent/plugins/auto-<stem>/
├── commands/<plugin>.md       入口命令路由文档
├── skills/                    symlink → ../../../skills/<domain>/<skill>
├── codex-skills/              Codex 兼容 wrapper（由 bin/sync_agent_context.py 自动生成）
├── .codex-plugin/plugin.json  Codex manifest（自动生成）
├── plugin.json                Antigravity manifest（自动生成）
└── marketplace.json           插件契约事实源（声明 skills / input_contracts / output_contracts）
```

> **重要**：`auto-factor` 与 `auto-strategy` 的研究主线以 `experience` 为终点，**不包含** `standard` skill 或自动提交步骤；所有提交与增量维护由用户显式调用 `auto-aliyun:aliyun-submit` 执行。`auto-data` 与 `auto-aliyun` 之间通过 wiki-link 明确权责边界（`auto-data` 管查与标准化规则，`auto-aliyun` 管云上盘点、落盘执行与交付）。

### 多端自动发现投影

修改任何 `SKILL.md`、`marketplace.json`、`commands/*.md` 或 `agent/harness/signposts.yaml` 后，一律运行：

```bash
.venv/bin/python3 bin/sync_agent_context.py
.venv/bin/python3 agent/skills/scaffold/plugin-contract-audit/scripts/audit_contract.py --all --strict
```

顶层发现面由上述脚本自动维护：
- **Claude**：`.claude-plugin/marketplace.json` + `.claude/skills/` + `.claude/agents/`
- **Codex**：`.agents/plugins/marketplace.json` + `agent/plugins/*/.codex-plugin/plugin.json`
- **Antigravity**：`.agents/plugins.json` + `.agents/skills.json` + `.agents/hooks.json` + `.agents/plugin-commands/<plugin>/SKILL.md` + `agent/plugins/*/plugin.json`
- **路标网**：7 份本地 `AGENTS.md`（同步检查）+ 10 份云上 `AGENTS.md`（按需 `sync_signposts.py --deploy-cloud`）

## 共享个人知识库 (`agent/knowledge/`)

- **定位**：本机跨 Agent（Claude Code / Codex / Antigravity）共享的全局个人知识库，沉淀跨项目偏好、AQH 运维参考、排障踩坑与口径约定（详见 `agent/knowledge/README.md`）。
- **检索与写回**：先读 `agent/knowledge/INDEX.md`；新经验写入 `agent/knowledge/inbox/<agent>/<slug>.md`（严禁明文密钥），定期执行 `kb_cli.py lint && kb_cli.py index`。
- **与 `.data/experience/` 分工**：`.data/experience/` 沉淀具体因子/策略研究结论；`agent/knowledge/` 沉淀跨会话工程/运维/排障/平台约定。

## 核心操作规范与禁忌

1. **三步飞轮（P7）**：任何 `forward` 必须配对 `align` 审计，严禁跳过 `align` 直接 `backward`。
2. **计算分离（P1）**：LLM 严禁在 skill 内手拍数值，确定性计算一律走 `quant_core` runner 或脚本。
3. **单向依赖（P11）**：plugin / skill 可依赖 `quant_core`，`quant_core` 绝不反向 import 任何 plugin / skill；严禁外部仓库依赖。
4. **plugin 只编排不实现**：业务逻辑与脚本放 `agent/skills/<domain>/<skill>/`，不在 `agent/plugins/` 重复实现。
5. **严禁直接消费原始数据（P3）**：skill 指导或生成的因子/策略代码必须经标准 `matrix` / `pools` / `features` 消费，禁止直连 PolarDB、`public/data` 或本地 `raw`。
6. **禁止绕开硬护栏**：严禁 `kubectl exec`、堡垒机 `sudo`、写入 `/lakebase/public/` 或创建 `/lakebase/panyue/private/raw/`。
