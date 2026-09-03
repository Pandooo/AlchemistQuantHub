---
name: handoff-pack
description: 研究交付打包工具。把 research 项目 (因子/策略) 连同 matrix 依赖打成自描述 tar.gz 点对点交付给同事 (research 文档型文件已入 git, 但 matrix 数据依赖 / 运行产物 / ops 个人算子仍在 git 之外)。base matrix 默认走 contract 轻交付。触发词：/handoff-pack、打包研究、分享研究、研究交付、交付给同事
argument-hint: <factor/<author>/<name> | strategy/<author>/<cat>/<name> | 裸名> [--data-mode hybrid|bundle|contract] [--include-rounds] [--include-result] [--extra-matrix NAME]
allowed-tools: [Read, Glob, Grep, Bash]
phase: forward
depends-on:
  - "quant_core.factor.dep_scan (三层依赖发现)"
  - "统一状态库 matrix_contract 表 (hybrid/contract 模式契约预检)"
---

# handoff-pack — 研究交付打包

> 把一个 research 项目 (因子/策略) 连同 matrix 数据依赖打成单个自描述 `tar.gz`,
> 点对点交付给同事。**2026-09-03 起 research 的文档型文件 (`.py` `.md` `.sh`
> `.yaml` + `manifest.json`) 已入 git**, 同事可直接 pull; 本 skill 交付的是仍在
> git 之外的部分 —— matrix 数据依赖、运行产物 (parquet / pt / 逐轮 results)、
> `ops/<user>` 个人算子, 以及一份带校验和与区间声明的自描述快照。
> 设计决策记录: [DESIGN.md](../DESIGN.md)。三步飞轮: 本 skill = forward, 接收侧 unpack 验收门 = align。

## 用途

- 发送方一条命令打包: research 目录镜像 (保持 BaseFactor/BaseStrategy 结构) +
  matrix 依赖 (contract 轻交付 / bundle 重交付) + `BUNDLE_MANIFEST.json` (校验和/版本/区间)
- 依赖发现走 `quant_core.factor.dep_scan` 三层 (AST + 因子类加载 + SPEC 兜底), 与
  auto-compute 云打包同一套逻辑
- **ops/&lt;user&gt; 个人算子自动携带**: 自动扫描 research 代码的 `from ops.<user> import ...`,
  被引模块 (含跨文件闭包 + 命名空间 `__init__.py`, 经 `quant_core.factor.ops_inline.collect_ops_module_files`)
  进 bundle (arcname = repo 相对路径 `ops/<user>/...`), manifest 记 `ops_modules` 字段
- **不打包**: quant_core 源码 (接收方有 AQH checkout)、raw 层 (走 OSS 共享)、standard 包

## 入口指令

```bash
.venv/bin/python3 agent/skills/handoff/handoff-pack/scripts/pack.py <target> [选项]
```

`<target>`: research 相对路径 (`factor/<author>/<name>`、`strategy/<author>/<cat>/<name>`) 或裸名搜索。

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--data-mode hybrid\|bundle\|contract` | `hybrid` | hybrid: base matrix 走 contract (接收侧 `build --from-registry` 重建); bundle: 全部 parquet 进包 (开箱即用, 包大); contract: 全契约 |
| `--include-rounds` | 关 | rounds 全量 (默认只带 `rounds/**/*.md` 报告) |
| `--include-result` | 关 | 打包 result 域 `.data/<mod>/result/research/<author>/<name>/` (raw score 等; 默认不带, 接收方重算) |
| `--extra-matrix <name>` | — | 依赖发现遗漏时手工补充 (可多次) |
| `--extra-data-path <path>` | — | 手工补充数据路径 (matrix/raw; raw 仅警告不入包) |
| `--deps-confirmed` | 关 | strategy 确认门放行 (见下) |
| `--out <dir>` | `tmp/handoff_out/` | 包输出目录 (gitignore) |

## 门控 (LLM 介入点)

- **strategy 确认门** (退出码 3): StrategyBase 无声明式 Dependency, 依赖发现只能靠
  AST + SPEC 启发, 不完备。脚本打印候选清单后停下 — agent 必须 `AskUserQuestion`
  让用户确认/补充 (`--extra-matrix`), 确认后加 `--deps-confirmed` 重跑。
  factor 目标依赖来自类属性声明, 可信, 无此门。
- **contract 预检自动降级**: 契约缺失、非 `auto_ready`、或不可自动回放 (build 节缺失
  且 contract_id 不在 executor `CUSTOM_BUILDER_CONTRACTS` custom builder 白名单 —
  如 event-stream 类依赖 owner 管线) 的 base matrix 自动降级 bundle 并记录
  `downgraded_reason` (避免接收侧才发现重建不了); 摘要中的降级警告须转告用户。
  白名单内的无 build 节契约 (universe membership / trading calendar / 行业矩阵等)
  正常走 contract 交付。

## 输出

- `tmp/handoff_out/aqh_handoff_<type>_<author>_<name>_<时间戳>.tar.gz`
- 包结构: `BUNDLE_MANIFEST.json` + `research/` + `contracts/matrix_contracts.yaml` + `data/{matrix,result}/` + `ops/<user>/...` (被引个人算子模块, 有则带)
- 终端摘要: 包大小 / 依赖分流 (contract vs bundle) / 降级清单

## 上下游

- 上游: 用户 "把 XX 研究打包给同事" / private plugin 研究完成后的交付动作
- 依赖: `quant_core.factor.dep_scan` (依赖发现) + `quant_core.data.matrix.executor.MatrixBuildRegistry` (契约匹配) + domain lib `agent/skills/handoff/handoff/`
- 下游: 接收方 [handoff-unpack](../handoff-unpack/SKILL.md) 解包落位 + L0-L4 验收
- 经验沉淀 (backward): 交付遇陷阱写 `.data/experience/handoff/`
