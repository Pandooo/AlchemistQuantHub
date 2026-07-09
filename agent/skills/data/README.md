# Agent skills: data

## 用途

data domain 下的 skill 集合。详见各 skill 子目录的 SKILL.md。

## 三步飞轮归类

参见 agent/README.md 总矩阵。data domain 主要负责:

- 源接入: gild / ricequant / ifind / wind / mysteel / gogoal / mkt
- matrix 层: matrix (统一调度 `quant_core.data.matrix`)
- standard factor 运维: factor-standard
- 审计与质量: align / dq
- raw 更新后的血缘调度 (matrix → factor → strategy 全局增量): 已从 data-pipeline-update skill 内联到 `/auto-data` 的 `commands/data.md` §血缘更新流程 (脚本落 `agent/plugins/common/auto-data/scripts/`)

## 路径约定

```
agent/skills/data/<skill-name>/
├── SKILL.md           入口文档
├── scripts/           (可选) Python 脚本
└── templates/         (可选) 文档模板
```
