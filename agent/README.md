# ④ Agent 模块 (agent/)

## 用途

集中管理项目所有 plugin / skill / gateway。Agent 是项目核心 (构建者/运维者/调度者/辅助研究者), 与人共治。

## 目录

```
agent/
├── README.md                        本文档 (含操作规范 — 给人 + agent 共读)
├── plugins/                         插件编排 (common 公共能力 + private 私域研究范式)
│   ├── common/
│   │   ├── auto-data/               数据 forward/align/backward
│   │   ├── auto-compute/            云 GPU 计算
│   │   ├── auto-quant-core/         quant_core 自迭代
│   │   ├── auto-literature/         文献筛选 / 粗读
│   │   ├── auto-web/                Web 图表 / 框架管理
│   │   └── auto-scaffold/           全局脚手架 + 治理
│   └── private/
│       ├── auto-factor-replicate/   因子复现 private plugin
│       └── auto-strategy-replicate/ 策略复现 private plugin
├── skills/                          skill 源码 (按业务分组)
│   ├── data/
│   ├── factor/
│   ├── strategy/
│   ├── compute/
│   ├── web/
│   ├── scaffold/                    plugin-build / audit / contract-audit / workflow-audit / evolve
│   ├── core/                        quant_core improve / align / archive
│   ├── literature/                  文献筛选 / 粗读 + 三池 PoolManager (literature domain)
│   └── handoff/                     研究交付 pack / unpack (gitignore 的 research + matrix 依赖点对点交付; 设计 DESIGN.md)
├── subagents/                       Claude/Codex 共用 subagent profile
├── mcp/                             自托管 MCP 服务 (aqh-obsidian: .data vault 语义检索, 见 mcp/README.md)
└── gateway/                         调度网关
    ├── scheduler.py
    └── task_queue.py                M3 升级
```

## 三步飞轮 (P7) skill 矩阵

| 模块 | forward | align | backward |
|------|---------|-------|---------|
| 数据 | data-fetch / matrix | data-align / dq | matrix-update / catalog-rebuild / data-pool-update |
| 因子 private | auto-factor-replicate: spec / construct / backtest | align / plugin-contract-audit / workflow-audit | experience |
| 因子 standard | factor-standardize | factor-standard-audit | factor-pool-update |
| 策略 research | strategy / construct / backtest | align (7 层) | experience |
| 策略 standard | strategy-standardize | strategy-standard-audit | strategy-pool-update |
| quant_core | auto-quant-core: improve | align | archive |
| 全局脚手架 | plugin-build | audit / plugin-contract-audit / workflow-audit | evolve |

总 skill 数 ≈ 30+ (含 literature 2 + data 10 + factor 7 + strategy 6 + model 7 + web 2 + compute 2 + scaffold 5 + handoff 2)

## skill 路径约定

```
agent/skills/<domain>/<skill-name>/
├── SKILL.md                入口文档 (用途/入口指令/参数/输出/上下游)
├── scripts/                (可选) Python 脚本
└── templates/              (可选) 文档模板
```

`<domain>` ∈ data / factor / strategy / model / compute / web / scaffold / core / literature / handoff

## plugin 路径约定

```
agent/plugins/<common|private>/auto-<stem>/
├── commands/<cmd>.md       一个或多个入口指令
├── agents/                 (可选) 专属 subagent
├── skills/                 Claude/本地阅读用 symlink → agent/skills/<domain>/<skill>
├── codex-skills/           Codex 可打包 wrapper (由 sync 脚本生成, 指回 canonical skill)
├── .codex-plugin/plugin.json  Codex plugin manifest (由 sync 脚本生成)
└── marketplace.json        Claude/Codex 自动发现
```

目录层级和 `marketplace.json#tier` 必须一致: common plugin 放 `agent/plugins/common/`, private plugin 放 `agent/plugins/private/`。`marketplace.json` 仍是机读事实源, 必须声明 `tier`, `research_domain`, `workflow_kind`, `input_contracts`, `output_contracts`, `required_skills`, `web_monitor`。private plugin 必须有 `standard` skill, 输入只允许 `.data/matrix` / `.data/cache` / standard 产物, 输出必须收敛到 standard factor / strategy / model。

顶层发现面:
- Claude: `.claude-plugin/marketplace.json` + `.claude/skills/` + `.claude/agents/`
- Codex: `.agents/plugins/marketplace.json` + `agent/plugins/{common,private}/*/.codex-plugin/plugin.json`

## 三步飞轮判断 (给 agent 自我检查)

| 我在做什么? | 属于 |
|----------|------|
| 写代码 / 跑回测 / 转换数据 | forward |
| 检查结果是否符合 SPEC / 锚点验证 / 一致性 | align |
| 沉淀经验 / 更新池索引 / 数据飞轮迭代 | backward |

任何 forward 必须有对应 align (审计闭环)。

## 信任模型

- agent 主导长流程, 关键 checkpoint 人审核
- 信任靠 结果对象 全程可追溯 + 模块 README 文档体系 (P9) + 流程透明
- forward 失败 → align 必须捕捉 → backward 沉淀 (经验池 .data/experience/)

## 操作规范 (给 agent / 自己)

1. **任何流程必须三步飞轮** (forward/align/backward), 缺一不可
2. **LLM 不直接做计算** (P1) — 所有 deterministic 计算必须通过 quant_core runner
3. **跨 skill 共享逻辑** → 真正跨域复用下沉 `quant_core/`; 某业务域内部共享 (如 `agent/skills/literature/literature/` 的 PoolManager) 放该 domain 的 Python lib 子包, 不在多处重复
4. **plugin 只编排不实现** — 实现在 skill 内, plugin 只组合
5. **每个 skill 必须有 SKILL.md** — 含: 用途、入口指令、参数、输出、上下游
6. **Codex 兼容不替换 Claude** — 新增 `.codex-plugin/plugin.json` / `.agents/plugins/marketplace.json` 时, 必须保留原 `commands/` 与 `marketplace.json`
7. **Codex skill 不读 symlink** — Codex manifest 指向 `codex-skills/` 真实 wrapper; 业务事实源仍只在 `agent/skills/`

## 调用约定

- skill 内部调 `quant_core.<module>` 完成 deterministic 计算
- skill 内部调 `quant_core.runtime.结果对象` 产出可追溯记录
- skill 跨工坊只通过 standard 包 + matrix 引用 (P4)
- skill 不直接读 raw (P3)

## 禁忌

- 禁止 LLM 在 skill 内直接拍数值 (P1)
- 禁止跳过 align 直接 backward
- 禁止 plugin 内写业务逻辑 (那是 skill 的职责)
- 禁止跨 plugin 直接调用 (用户指令路由层做)

## 上下游

- 上游: 用户指令 / cron / web 触发
- 下游: 各业务模块 (data / factor / strategy) + quant_core runner

## 路线图

- M0: 仅骨架 ✅
- M1: quant_core runner 底座就位 ✅
- M1.5b: auto-data plugin + 6 数据 skill 物理复制改造 (P11) (★ 即将启动)
- M2: 60+ skill 全面迁移 + 新建, 5 个 plugin 完整
- M3+: gateway 升级任务队列 + experience 自动 RAG
