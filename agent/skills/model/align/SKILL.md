---
name: model-align
description: 对照 SPEC.md 验证 model.py + 评估指标 + source factor 版本 (hard gate). 触发词：/auto-model:align
argument-hint: [model_name]
allowed-tools: [Read, Glob, Grep, Bash, Write, Edit, AskUserQuestion]
phase: 5
depends-on: ["evaluate"]
produces:
  - "model/research/{user}/{name}/rounds/r{N}/ALIGN_REPORT.md"
  - "model/research/{user}/{name}/ALIGN_REPORT.md (全局 — 多轮汇总)"
next: /auto-model:standard (PASS 时) 或 回 spec/construct/train (FAIL 时)
skip-allowed: false  # standard 入库 hard gate
---

# /auto-model:align — model 对齐审计 (Phase 5 hard gate, beta)

## 概述

逐项对照 SPEC.md 与 model.py / TRAIN_REPORT / EVAL_REPORT, 任一 FAIL 阻塞 standard.

## §-2 经验后视检索 (align 之后, standard 之前)

align hard gate PASS (或 FAIL 后准备重训) 时, 扫同主题 peer 增量 IC 经验, 帮助:
- PASS 时: 与 peer 对比, 评估本 model 在主题分位中的位置
- FAIL 时: 查 peer 的成功路径, 借鉴超参 / 因子集 / scorer 选择

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/experience/scripts/retrieve_experience.py \
    --phase align \
    --user {当前 model 作者} \
    --theme {SPEC §2.2 theme} \
    --sub-logic {SPEC §2.2 sub_logic} \
    --keywords "peer_delta_ic_top3, {scorer_hint}, {actual peer_delta 值附近}" \
    --max-results 5
```

将结果摘要写入 ALIGN_REPORT.md 末尾 (run_align.py 当前不自动追加, 后续可集成).

## §-1 执行入口 (一键)

```bash
PYTHONPATH=. .venv/bin/python3 agent/skills/model/align/scripts/run_align.py \
    --spec model/research/<user>/<name>/SPEC.md \
    --model-path model/research/<user>/<name>/exploration/model.py \
    --round-dir model/research/<user>/<name>/rounds/r{N} \
    [--mode pre-standard]   # 入 standard 前的严格模式
```

退出码: 0 PASS / 1 ≥1 check FAIL / 2 sanity severe (peer_delta ≤ 0) / 3 输入缺失.

5 check 子脚本 (全部在 `scripts/`):

| # | 脚本 | 职责 |
|---|---|---|
| 1 | `model_spec_diff.py` | SPEC §4.3 锚点 vs eval_metrics.peer_delta_ic_top3, 缺产物 exit(2) |
| 2 | `check_factor_dependencies.py` | 5 维度 dep: registry / source==standard (pre-standard 强制) / version 锁定 / cache 第三层 / 不依赖另一 model |
| 3 | `check_train_eval_split.py` | 训练窗 < 评估窗 不交叉 + 评估窗 ≥ 60 交易日 |
| 4 | `check_hyperparameters_writeback.py` | TRAIN_REPORT.weights vs model.py hyperparameters['weights'] 浮点容忍一致 |
| 5 | sanity_report.json (复用 evaluate 产物) | peer_delta_threshold + train_eval_degradation severe 标 |

聚合 → `rounds/r{N}/ALIGN_REPORT.md` + `results/align_summary.json` (含 hard gate 判定 + 路由建议).

## §0 5 类对齐项

| 类别 | 检查 | FAIL 条件 |
|---|---|---|
| **A. 字段对齐** | SPEC §2.1 header 8 字段 = `BaseModel` 类属性 | 任一不匹配 |
| **B. 因子集对齐** | SPEC §3 source_factors 列表 = `BaseModel.factor_dependencies` (factor_code 顺序与 normalize) | 任一不匹配 |
| **C. 公式对齐** | SPEC §3 组合规则 (linear weights / tree 结构 / custom 公式) = model.py predict 实现 | 公式语义偏离 (人工判定 + AskUserQuestion) |
| **D. 锚点对账** | EVAL_REPORT.peer_delta_ic_top3[h] ≥ SPEC §4.3 期望 (允许小幅偏差, 阈值 SPEC 显式声明) | 低于阈值 |
| **E. source factor 版本固定** | SPEC §3 source_factors 含的 factor 都在 `factor/standard/` 已入库 + 版本号锁定 | 引用 research factor / 版本未锁定 |

## §1 流程 (4 步)

1. **加载 SPEC + model.py + TRAIN_REPORT + EVAL_REPORT** (4 文件全 Read)
2. **逐类对齐审计** (A → E), 任一 FAIL 立即停止后续 + 落 ALIGN_REPORT
3. **D 锚点对账细节**: 每个 horizon 写"实测 vs 期望 vs 偏差%", 偏差 > 阈值 FAIL
4. **落 ALIGN_REPORT.md** (全局) + `rounds/r{N}/ALIGN_REPORT.md` (本轮)

## §2 ALIGN_REPORT 模板

```markdown
# ALIGN_REPORT — {model_code} v{version}

## A. 字段对齐
| SPEC | model.py | 状态 |
|---|---|---|
...

## B. 因子集对齐
SPEC §3: [MOM_20 (rank), VOL_60 (zscore)]
model.py: [MOM_20 (rank), VOL_60 (zscore)]
状态: PASS

## C. 公式对齐
SPEC §3: linear, weights={MOM_20: 0.6, VOL_60: -0.4}
model.py predict: 0.6 * factors['MOM_20'] - 0.4 * factors['VOL_60']
状态: PASS

## D. 锚点对账
| h | 实测 peer_delta_ic_top3 | SPEC 期望 | 偏差 | 状态 |
|---|---|---|---|---|
| 1 | 0.012 | 0.010 | +20% | PASS |
| 5 | 0.008 | 0.012 | -33% | FAIL |  # → 整体 FAIL

## E. source factor 版本
- MOM_20: v2 (factor/standard/momentum/MOM_20/v2/)
- VOL_60: v1 (factor/standard/volatility/VOL_60/v1/)
状态: PASS

## 结论
状态: FAIL (D 锚点未达期望)
下一步: 回 train 重新调超参 / 或回 spec 调整期望
```

## §3 反模式

- ❌ 跳过任一类别 — A/B/C/D/E 必须全过
- ❌ D 偏差阈值不写 SPEC — 默认 ±10%, 但 SPEC 应显式声明
- ❌ E 引用 research factor 进 standard — research factor 未冻结, 不可入库 (向后兼容风险)
- ❌ FAIL 后改 SPEC 调低期望蒙混过关 — 必须 AskUserQuestion 触达用户

## §4 输出

- `rounds/r{N}/ALIGN_REPORT.md` (本轮)
- `ALIGN_REPORT.md` (全局, 多轮汇总)

PASS 后 → `/auto-model:standard {model_name}`
FAIL 后 → 回 spec / construct / train 修, 重跑 align
