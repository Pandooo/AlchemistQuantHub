---
name: model
description: model 研究流程总控 (beta). 扫描所有 model 状态, 基于条件路由引导下一步. 触发词: /auto-model:model, model 流程, model 状态
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, AskUserQuestion]
---

# /auto-model:model — 流程总控 (beta)

> **beta 试验产品**, P0/P1 改动需额外问号询问用户.

## 用途

扫描 `model/research/` 下所有 model 的流程状态, 以仪表盘形式展示进度,
基于**条件路由**自动调度下一步.

## 执行入口 (orchestrator)

```bash
PYTHONPATH=. .venv/bin/python3 agent/plugins/private/auto-model/scripts/orchestrate.py \
    [--user <user>]           # 不指定即扫全部 user
    [--format table|json]     # 默认 table 表格输出
```

输出: 每个 model 一行 (user / name / model_code / phase / latest_round / next_action CLI).

状态机 (顺序判定, 取最深一档):

| Phase | 判定 | 下一步 next_action |
|---|---|---|
| MISSING | 目录空 | `mkdir + cp templates/model_spec_header.md` |
| SPEC_DRAFT | SPEC.md 存在 | `validate_model_spec.py` |
| SPEC_VALIDATED | SPEC 含 §2.1/§2.2/§3/§4 + model_code/theme/sub_logic | `scaffold_model.py` |
| CONSTRUCTED | model.py + validate_model PASS | `run_train.py` |
| TRAINED | rounds/r{latest}/TRAIN_REPORT 或 ROLLING_TRAIN_REPORT | `run_evaluate.py` |
| EVALUATED | rounds/r{latest}/EVAL_REPORT + eval_metrics.json | `run_align.py` |
| ALIGNED | rounds/r{latest}/ALIGN_REPORT 含 ✅ PASS | `standardize_model.py` |
| STANDARDIZED | model/catalog.yaml#models 含 MODEL_CODE | 入库完成 ✓, 沉淀 experience |

agent 主控调度: 读 orchestrator 输出 → 决策每个 model 是否 push 到下一 phase / FAIL 时
询问用户. orchestrator 本身只读不写 (read-only inspect).

## 执行模式

- **自动执行**: 检测到下一步后直接调用对应 skill, 不等待用户确认
- **中断条件** (使用 AskUserQuestion):
  1. 命中用户决策点 (路由表中标注 "询问用户" 节点)
  2. 执行过程中出现错误或异常
  3. **beta 模块 P0/P1 改动** (新增字段 / 修改 BaseModel 接口 / 改动 ModelRunner stage 行为)
  4. align FAIL 后改 SPEC 调低期望蒙混 — 必须问用户

每个 skill 执行完毕后自动重新扫描状态, 继续路由直到流程完成或中断.

## 流程图 (条件路由)

```
[入口 /auto-model:model]
    │
    ▼
spec (Phase 1) ←── 经验前视检索 (.data/experience/model/{theme}/)
    │
    ▼
construct (Phase 2)
    │
    ▼
train (Phase 3) ──→ rounds/r{N}/{TRAIN_REPORT, hyperparameters.json}
    │
    ▼
evaluate (Phase 4) ──→ rounds/r{N}/{EVAL_REPORT, eval_metrics.json}
    │
    ▼
align (Phase 5, hard gate) ──FAIL──→ AskUser → 回 spec/train + 增 round
    │ PASS
    ▼
standard (Phase 6) ──→ model/standard/{cat}/{name}/v{N}/ + catalog rebuild
    │
    ▼
experience (backward) ──→ .data/experience/model/{theme}/{model_code}.md
```

## 路由规则

| 当前状态 | 下一步 | 决策点 |
|---|---|---|
| `model/research/{user}/{name}/` 不存在 | spec | 询问用户 model_name + author |
| SPEC.md 存在, exploration/model.py 不存在 | construct | 自动 |
| model.py 存在, validate_model FAIL | (停, 报错) | AskUser: 修 model.py 还是回 spec? |
| model.py PASS, 无 rounds/ | train + 新建 r1 | 询问 SPEC §4 训练窗确认 |
| 有 TRAIN_REPORT, 无 EVAL_REPORT | evaluate | 自动 |
| 有 EVAL_REPORT, 无 ALIGN_REPORT | align | 自动 |
| ALIGN PASS, 不在 standard | standard | AskUser: 入库前最后确认 (5 文件包) |
| 在 standard, 无 .data/experience/model/{theme}/{code}.md | experience | 自动 (backward) |

## skill 状态扫描清单 (Bash 命令)

```bash
# 扫所有 research model
ls model/research/*/*/SPEC.md 2>/dev/null

# 单 model 状态
NAME=example_linear_combo
USER=panyue
test -f model/research/$USER/$NAME/SPEC.md && echo "[ ✓ spec ]"
test -f model/research/$USER/$NAME/exploration/model.py && echo "[ ✓ construct ]"
ls model/research/$USER/$NAME/rounds/r*/TRAIN_REPORT.md 2>/dev/null
ls model/research/$USER/$NAME/rounds/r*/EVAL_REPORT.md 2>/dev/null
test -f model/research/$USER/$NAME/ALIGN_REPORT.md && echo "[ ✓ align ]"
ls model/standard/*/$NAME/v*/MANIFEST.json 2>/dev/null && echo "[ ✓ standard ]"
ls .data/experience/model/*/$NAME.md 2>/dev/null && echo "[ ✓ experience ]"
```

## 反模式

- ❌ 跳过 align 直接 standard — hard gate
- ❌ FAIL 后改 SPEC 调低期望 — 必须 AskUser
- ❌ 不读 .data/experience/model/{theme}/ 前视检索就启动新 model — 容易重复造轮 / 踩坑
- ❌ beta 接口改动 (BaseModel / ModelRunner / ModelResult) 不问用户 — beta 硬约束
