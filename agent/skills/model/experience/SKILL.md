---
name: model-experience
description: model backward 飞轮 — peer 增量 IC 排行 / 失败案例归档 / 数据飞轮反馈. 触发词：/auto-model:experience
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit]
phase: backward
depends-on: ["standard (PASS)" 或 "align (FAIL — 失败案例归档)"]
produces:
  - ".data/experience/model/{theme}/{model_code}.md"
  - ".data/experience/model/_pool_ranking.md (按 theme 增量 IC 排行)"
  - ".data/experience/model/_failure_cases.md (FAIL 案例聚合)"
next: (无, 飞轮闭环)
skip-allowed: true  # 可延后做, 不阻塞下一个 model 启动
---

# /auto-model:experience — model 经验沉淀 (backward 飞轮, beta)

## 概述

把单个 model (PASS 或 FAIL) 的关键经验沉淀到 `.data/experience/model/`, 供后续 model
启动时前视检索 (避免重复造轮 / 已知失败回避).

P7 三步飞轮 — 任何 forward (spec→standard) 必须有 backward 沉淀.

## §0 沉淀内容

| 文件 | 内容 | 触发条件 |
|---|---|---|
| `{theme}/{model_code}.md` | 单 model 的 spec / EVAL_REPORT 关键摘要 + peer_delta_ic_top3 + 训练窗 + scorer_hint | PASS / FAIL 都写 |
| `_pool_ranking.md` (派生) | 按 theme 分组, 排序 peer_delta_ic_top3[21], 列 top10 | standard PASS 后 rebuild |
| `_failure_cases.md` (派生) | FAIL model 聚合: 失败原因分类 (锚点未达 / 因子集错配 / 公式偏差 / source factor 版本未锁) | align FAIL 后 append |
| `_data_feedback.md` | 数据飞轮: 哪些 source factor 在 model 中被频繁使用 / 哪些被无效组合 / 提示 factor pool 增删建议 | standard PASS 后 append |

## §1 单 model md 模板

```markdown
# {model_code} v{version} — {model_name}

- **status**: PASS (in standard) / FAIL (round r{N} align)
- **theme**: <SPEC §2.2>
- **sub_logic**: <SPEC §2.2>
- **scorer_hint**: <SPEC §3>
- **factor_dependencies**: [MOM_20:v2 (rank), VOL_60:v1 (zscore)]
- **peer_delta_ic_top3**: {1: 0.012, 5: 0.008, 21: 0.005}
- **训练窗**: 2018-01 ~ 2022-12
- **评估窗**: 2023-01 ~ 2024-12
- **关键发现**: ...
- **失败原因 (FAIL only)**: ...
- **改进建议**: ...
```

## §2 流程 (3 步)

1. **加载 model 全部产物**: SPEC + ALIGN_REPORT + EVAL_REPORT + MANIFEST (PASS)
2. **写 `.data/experience/model/{theme}/{model_code}.md`**
3. **rebuild 派生索引** (可批量):
   - `_pool_ranking.md`: 扫 `.data/experience/model/*/*.md` PASS 状态, 按 theme 分组排 peer_delta_ic_top3[21]
   - `_failure_cases.md`: 扫 FAIL 状态, 按失败原因聚类
   - `_data_feedback.md`: 统计 source_factors 使用频次 + 增量贡献排行

## §3 与 model-spec 的前视联动

新 model spec 启动时 (`/auto-model:spec`), agent 应**先检索** `.data/experience/model/{theme}/`:
- 已有同 theme 的 PASS model — 避免重复
- 已有 FAIL 案例 — 避免踩坑
- pool_ranking 提示当前 theme 的 baseline (新 model 至少要超过 baseline 才有意义)

## §4 反模式

- ❌ standard PASS 后不写 experience — backward 飞轮断裂, 后续 model 无前视
- ❌ FAIL 后不归档 — 失败案例丢失, 容易重复踩坑
- ❌ 派生索引手改 — 必须 rebuild (派生 = 派生)

## §5 输出

`.data/experience/model/{theme}/{model_code}.md` + 3 个派生索引
