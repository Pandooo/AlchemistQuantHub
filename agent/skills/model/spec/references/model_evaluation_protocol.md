# model 评估协议 — peer_delta_ic_top3 判定语义

> 与 `quant_core.model.runner.ModelRunner._compute_peer_delta` + `agent/skills/model/evaluate`
> + `agent/skills/model/align` 共享语义. align skill 用本协议做 hard gate 判定.

## §1 peer_delta_ic_top3 是什么

```
peer_delta_ic_top3[h] = ic_model[h].ic_mean − mean(top3 ic_source[*][h].ic_mean)
```

- `ic_model[h]`: model.score 与 h 日 forward returns 的横截面 spearman IC mean
- `ic_source[code][h]`: 同 evaluator 跑每个 source factor 单独 IC mean
- `top3`: 取 source factors 中 IC mean 最高的 3 个 (不足 3 取全部)

直观: **"model 比 top3 单因子 baseline 多提供多少 IC"**.

## §2 阈值判定 (model-align hard gate)

| peer_delta_ic_top3[h] | 判定 | 处置 |
|---|---|---|
| **≤ 0** | **SUSPECT — model 不如单因子 baseline** | sanity_check_model 强标; align FAIL; 必询问用户 |
| `0 < x < 0.002` | 边缘 (model 几乎无增量) | WARN; 询问 "是否值得保留 model 层?" |
| `0.002 ≤ x < 0.005` | 可接受 | OK, 但建议加 source factor 或换 scorer 试增量 |
| `0.005 ≤ x < 0.010` | GOOD | 入 standard 候选 |
| `x ≥ 0.010` | EXCELLENT | 强烈推荐入 standard |

## §3 多 horizon 一致性

跨 horizon (1d / 5d / 21d) 应大致单调或平稳:
- ✅ `peer_delta_ic_top3[1] ≈ [5] ≈ [21]` (期望) — 稳健 model
- ⚠ `peer_delta_ic_top3[1] >> [5] >> [21]` (衰减) — 短期独占, 可能是高换手 / 微结构
- ❌ `peer_delta_ic_top3[1] ≤ 0` 但 `[21] > 0.01` — 长短矛盾, 检查训练目标 horizon

## §4 训练-评估 IC 衰减

```
degradation = (ic_train - ic_eval) / max(|ic_train|, 1e-6)
```

| degradation | 判定 |
|---|---|
| `≤ 0.3` | OK — 泛化稳健 |
| `0.3 < x ≤ 0.5` | WARN — 中等衰减, 检查样本外稳定性 |
| `x > 0.5` | SUSPECT — 过拟合嫌疑 |
| `x < 0` (eval 比 train 还好) | WARN — 可能样本不足 / 偶然性, 不可贪 |

## §5 与 factor 单因子的对比 (peer)

model 入 standard 的本质条件:
> **model 必须显著优于其 source factors 的最强组合** — 即 peer_delta_ic_top3 > 0.

如果做不到, 那 model 这一层是冗余的, 用户应直接用单 factor.

## §6 align skill 用法

align skill spec_diff 应:
1. 读 SPEC §4.3 锚点期望 `peer_delta_ic_top3 ≥ X`
2. 读 evaluate 产物 `eval_metrics.json.peer_delta_ic_top3`
3. 对每个 horizon 跑判定表 §2 → 输出 ✅/⬇️/❌/SUSPECT
4. SUSPECT 或 多个 horizon FAIL → align FAIL → 询问 (a) 调超参重训 / (b) 加 source factor / (c) 放弃此 model
