# ALIGN REPORT - r8 fund T factor sub-step audit

- round: r8
- date: 2026-06-03
- mode: fund-factor-audit
- status: needs_fund_t_formula_checkpoint
- standard_ready: false

## 1. Audit Scope

r8 does not change `strategy.py`, matrix data, signal sign or portfolio rules.

The audit reruns the strategy 3 fund T factor chain as a read-only decomposition:

1. active equity fund holdings after r7 pool repair;
2. `stock_hot`;
3. `delta_stock_hot`;
4. fund raw IFL;
5. fund MA3 T score;
6. industry `mean(delta_w * fund_score)`;
7. p36 latest fund rank comparison.

The latest p36 comparison uses the same diagnostics convention as r7: rank is computed with `ascending=True`, and the latest available fund disclosure event before `2026-05-22` is `2026-04-22` for report date `2026-03-31`.

## 2. Input Reproduction

| item | value |
|---|---:|
| holdings rows | 1,273,050 |
| funds | 5,401 |
| report periods | 383 |
| mapped significant delta records | 190,818 |
| industries | 30 |
| stock hot base rows | 98,512 |
| latest report date | 2026-03-31 |
| latest disclosure date | 2026-04-22 |

The rebuilt current pipeline exactly matches the matrix:

| variant | Spearman vs p36 | MAE | top5 overlap | bottom5 overlap |
|---|---:|---:|---:|---:|
| matrix current as-of end | -0.8079 | 13.21 | 0 | 0 |
| rebuilt current signed MA3 | -0.8079 | 13.21 | 0 | 0 |

## 3. Stage-Level Findings

| audit variant | Spearman vs p36 | MAE | interpretation |
|---|---:|---:|---|
| current `delta_w * MA3(IFL)` | -0.8079 | 13.21 | current strategy 3 industry signal is nearly inverse to p36 |
| reverse `delta_w` sign only | 0.8079 | 3.50 | flipping the final sign chain restores p36 alignment |
| unsigned MA3 fund score | -0.1221 | 10.29 | fund score alone does not explain p36 |
| signed raw IFL before MA3 | -0.6628 | 13.29 | inversion already exists before MA3 |
| reverse signed raw IFL | 0.6628 | 4.86 | raw stage also flips if sign chain is reversed |
| unsigned raw IFL | 0.5369 | 6.43 | raw magnitude has some information, but not enough |
| `delta_w` only | 0.8905 | 2.43 | simple significant调仓方向 matches p36 best |
| `mv_share - holding_fund_share` hotness | 0.8079 | 3.50 | reversing `stock_hot` sign is equivalent to restoring alignment |
| `holding_weight_share - mv_share` hotness | -0.8161 | 13.21 | using holding weight share does not solve inversion |
| `mv_share - holding_weight_share` hotness | 0.8161 | 3.50 | reversed weight-share hotness also restores alignment |
| count-only hotness | -0.8079 | 13.21 | dropping float-mv share does not solve inversion |
| weight-only hotness | -0.8161 | 13.21 | dropping float-mv share does not solve inversion |
| use current W(t), signed | -0.8123 | 13.50 | using current holdings instead of W(t-1) is not the root cause |
| use current W(t), reverse sign | 0.8123 | 3.71 | same sign-chain behavior |

## 4. Latest Cross-Section Error Concentration

Worst current errors:

| industry | p36 rank | current rank | abs error | current score |
|---|---:|---:|---:|---:|
| `CI005001` | 28 | 1 | 27 | -0.02046 |
| `CI005002` | 27 | 2 | 25 | -0.01887 |
| `CI005022` | 2 | 27 | 25 | 0.02677 |
| `CI005028` | 1 | 24 | 23 | 0.00912 |
| `CI005017` | 26 | 5 | 21 | -0.01332 |
| `CI005025` | 4 | 25 | 21 | 0.00939 |
| `CI005016` | 7 | 28 | 21 | 0.02953 |
| `CI005003` | 6 | 26 | 20 | 0.01334 |
| `CI005004` | 23 | 3 | 20 | -0.01439 |
| `CI005027` | 5 | 23 | 18 | 0.00691 |
| `CI005014` | 3 | 21 | 18 | 0.00337 |
| `CI005019` | 24 | 10 | 14 | -0.00817 |

Latest industry contribution diagnostics show that the top current-ranked industries are dominated by negative signed values, while several p36 top-ranked industries sit at the bottom of the current score ordering.

## 5. Diagnosis

r8 rules out several candidate causes:

- Not a fund pool issue: r7 pool repair is already reflected and the rebuilt matrix matches the consumed matrix.
- Not a PIT industry-mapping issue: `delta_w` only has strong positive p36 alignment.
- Not an MA3-only issue: raw signed IFL is already directionally wrong.
- Not a W(t-1) versus W(t) issue: W(t) keeps the same inverse behavior.
- Not count share versus holding weight share alone: both are inverse unless the stock-hot sign is reversed.

Current evidence points to a sign-chain / formula interpretation ambiguity in the p21 T factor:

- `stock_hot = holding_fund_share - mv_share` gives inverse p36 ranks.
- `stock_hot = mv_share - holding_fund_share` gives positive p36 alignment.
- Reversing final `delta_w` sign gives the same positive alignment.
- Pure `delta_w` direction has the strongest p36 alignment, suggesting p36 fund rank may be closer to significant调仓方向 than to current T-weighted direction.

## 6. Checkpoint

Do not change symbols or formula automatically.

The next change would alter the SPEC-defined formula, so it requires an explicit checkpoint. Candidate r9 directions:

1. Re-read the source report around p20-p22 and p36, and verify whether `SH_T` / `delta_w` rank direction is documented in the chart or footnotes.
2. If the report confirms the sign chain, amend SPEC first, then rebuild the four fund matrices and rerun r9 backtest/align.
3. If the report remains ambiguous, keep current strict formula and mark strategy 3 as source-ambiguous / not standard-ready.
