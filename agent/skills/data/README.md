# Agent skills: data

## 用途

data domain 下的 skill 集合。详见各 skill 子目录的 SKILL.md。

## 三步飞轮归类

参见 agent/README.md 总矩阵。data domain 主要负责:

- 源接入与字典: gild / gogoal / ricequant / ifind / fmp / crsp / wind / mysteel / mkt / gangtise-*
- 标准化规则与独立引擎: `matrix` / `pool` / `feature`（各自内置独立自包含 `scripts/`，零 `quant_core` 依赖，均可单独拷贝分发给同事；脚本放 `data/{matrix,pool,feature}/`，云上落地执行见 `auto-aliyun:aliyun-data-build`）
- 审计与质量: align / dq
- 本地 raw 更新后的血缘调度: 已从 data-pipeline-update skill 内联到 `/auto-data` 的 `commands/auto-data.md` §血缘更新流程 (脚本落 `agent/plugins/auto-data/scripts/`)
- 成熟资产提交与标准因子更新: 原 `factor-standard` 已并入 `/auto-aliyun:aliyun-submit`（由用户显式调度）

## 路径约定

```
agent/skills/data/<skill-name>/
├── SKILL.md           入口文档
├── scripts/           (可选) Python 脚本
└── templates/         (可选) 文档模板
```
