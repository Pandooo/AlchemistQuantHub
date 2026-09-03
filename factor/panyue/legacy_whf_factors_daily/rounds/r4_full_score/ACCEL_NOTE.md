# r4 中途提速改造记录 (state panel)

> 时间: 2026-06-11 | 改造时已完成 45/246 因子 (旧路径), 改造后其余因子走新路径

## 变更内容

- 28 个重型 PIT 因子改为消费 54 张 dense 日频 state panel (12 BS + 42 consensus):
  - BS "最新报告期最新可见值": `EV_SLHTZB`, `REC_TO_PAY_SLHTZB`, `EBEV_SLHTZB`, `EBITEV_SLHTZB` (EV 负债侧)
  - consensus 预测年 pick: 16 个 `_calc_consensus_select` 因子 + PEGP 家族 6 个 + PNPG_YOY×2 + PEP_ROLL_ZSCORE
- `JOR_SLHTZB` / `JOR_NEUTRAL_SLHTZB` 为公告事件语义, **不转 panel**, 保持原 PIT 路径
- 已完成的 45 个因子 (含 `EBITDA_SLHTZB`) 用旧路径计算, 不重算

## 等价性验证

| 验证 | 结果 |
|---|---|
| 三窗口新旧路径逐 cell 比对 (w1 2012-06, w2 2019-04/05 跨 base year 切换, w3 2024-10/11) | 见 smoke 输出 |
| 报告季截止日 panel vs 原 helper 抽查 (4 panel × 4 日期) | 16/16 PASS |
| 模块加载: 431 类, 28 目标零 `preserve_pit_history`, 非目标零影响 | PASS |

## 产物与脚本

- panel 构建: `exploration/build_state_panels.py` (经 `MatrixBuilder.build_factor_frame`, owner=`legacy_whf_factors_daily`)
- 等价 smoke: `exploration/smoke_state_panels.py`
- 改造前快照: `exploration/factor_r4ref.py` (smoke 参照, 验证通过后可删)
- SPEC 记录: SPEC.5 r4 提速 state panel 条目

## 审计提示

- score 数值与旧路径逐 cell 等价 (rtol 1e-9), 对 align / IC 无口径影响: 26 因子 × 3 窗口比对 **78/78 PASS** (2026-06-11)
- `EBEV`/`EBITEV` 未直接 smoke (kill 后本 session 不再跑因子), 但其 EV 侧走与 `EV_SLHTZB` 完全相同的 `_calc_ev_debt_no_cash` 分发路径 (3/3 窗口 PASS), EBITDA/TTM 侧路径未改动 — 组合覆盖成立; 如需直接验证, 重启后跑 `smoke_state_panels.py run/compare --targets EBEV_SLHTZB,EBITEV_SLHTZB`
- panel 与 `build_factor_matrices.py` 被禁用的 TTM/Q/growth precomp (last-revision 缺陷) 语义无关

## 重启命令 (下次续跑 r4)

```bash
nohup .venv/bin/python3 agent/skills/factor/backtest/scripts/run_factor.py \
    --factor-py factor/panyue/legacy_whf_factors_daily/exploration/factor.py \
    --round-dir factor/panyue/legacy_whf_factors_daily/rounds/r4_full_score \
    --spec-md factor/panyue/legacy_whf_factors_daily/SPEC.md \
    --filter-list-file factor/panyue/legacy_whf_factors_daily/rounds/r4_full_score_filter.txt \
    --workers 2 \
    --progress-every 50 \
    --collect-post-steps --post-output-mode public \
    --skip-temp-matrix-preflight \
    --skip-existing \
    > /tmp/r4_run_factor.log 2>&1 &
```
