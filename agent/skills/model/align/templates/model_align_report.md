# ALIGN_REPORT 模板 (model 域)

> **使用**: ALIGN_REPORT.md 由 `scripts/run_align.py` 自动生成 — 本文件描述其骨架供人工二次审计参考.

```markdown
# ALIGN_REPORT — model align (mode=<research|pre-standard>)

- model_path: `model/research/{user}/{name}/exploration/model.py`
- round_dir: `model/research/{user}/{name}/rounds/r{N}`
- mode: `<research|pre-standard>`

## Hard Gate 判定

> ✅ PASS / ⚠ PASS w/ WARN / ❌ FAIL / ❌ FAIL (severe) — 由聚合自动写

## Check 明细

| # | check | status | message |
|---|---|---|---|
| 1 | model_spec_diff | ✓/✗ | SPEC §4.3 锚点 vs eval_metrics |
| 2 | check_factor_dependencies | ✓/✗ | 5 维度 dep 合规 |
| 3 | check_train_eval_split | ✓/✗ | 训练 / 评估窗合规 |
| 4 | check_hyperparameters_writeback | ✓/✗ | TRAIN_REPORT vs model.py 一致 |
| 5 | sanity_check_model | ✓/✗ | 业务嗅探 (peer_delta / degradation) |

## 路由建议

- severe → 调超参 / 加 factor / 放弃
- FAIL → 修后重跑 /auto-model:align
- PASS → /auto-model:standard
```

## 二次审计要点 (人工补充)

如自动 check 全过, 但仍需 human review 的:
- 业务逻辑合理性: SPEC §1 经济逻辑是否站得住 (e.g. theme 与 sub_logic 一致)
- 因子集独立性: source factors 是否同源 / 高相关
- 多 horizon 一致性: peer_delta 跨 1d/5d/21d 是否稳定 (突然衰减 vs 全衡定)
- 训练-评估 IC 衰减是否在可解释范围内
