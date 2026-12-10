# r4 Review And Fix List

## Current Result

- Full-period replay: 2024-01-02 to 2025-12-31.
- First rebalance: 2024-01-31; the strategy is cash before this date.
- Full-period strategy NAV: 1.7007.
- Full-period CSI800 NAV: 1.3708.
- Full-period excess NAV: 1.2406.
- Full-period annual strategy return: 31.77%.
- Full-period annual benchmark return: 17.81%.
- Full-period arithmetic annual excess return: 13.97%.
- Full-period strategy max drawdown: -10.47%.
- Full-period benchmark max drawdown: -15.70%.
- Full-period tracking error: 16.40%.
- Full-period information ratio: 0.85.

Fair comparison from first rebalance, rebased at 2024-01-31:

- Strategy NAV: 1.7007.
- CSI800 NAV: 1.4779.
- Excess NAV: 1.1507.
- Annual strategy return: 33.43%.
- Annual benchmark return: 23.63%.
- Arithmetic annual excess return: 9.79%.
- Tracking error: 16.26%.
- Information ratio: 0.60.

## Gate Status

- AI committee run: PASS, 24/24 rebalance dates completed.
- Decision process record: PASS, 24/24 dates recorded.
- Replay artifacts: PASS, 24/24 rebalances applied.
- Static/PIT audit: PASS, `align_audit.py --round-dir --require-decision-process` returned no issues.
- Max holdings: PASS, every rebalance has 100 target holdings.
- Active optimizer: PASS, 24/24 committee reports use `active_long_only_convex_optimized_top_alpha`.
- Relative return target: MIXED.
  - Full-period arithmetic annual excess return is 13.97%, above 10%.
  - First-rebalance rebased arithmetic annual excess return is 9.79%, still slightly below 10%.
- Max drawdown target: FAIL, strategy max drawdown is -10.47%, still worse than the 10% target.

## Issues Found

1. Feature pack includes withdrawn/retracted factors.
   - Evidence: manager opened extra discussion rounds on 2024-09-30, 2024-10-31, and 2025-08-29 because initial candidates included withdrawn/retracted RECON factors.
   - Impact: value and large-cap sleeves can anchor on unavailable standard factors unless manager catches it.
   - Fix: feature-pack must include lifecycle state and default-filter non-active factors before prompts are rendered. Align should hard fail if final candidates include non-active factors.

2. Ledger directory has multiple append-only versions per rebalance date.
   - Evidence: 110 ledger files for 24 dates after iterative r4 runs; the latest 24 records are the convex-optimized active portfolio versions.
   - Impact: replay/audit tools must use a deterministic current-record policy.
   - Fix already applied: replay NAV, monthly decision process, research audit index, and generated replay strategy now select latest ledger by `(mtime, filename)`.
   - Follow-up: add a `current_ledger_index.json` pointer file so Web and standard packaging never need to infer latest files.

3. Prompt and transcript payloads are too large.
   - Evidence: several researcher calls exceeded 100k tokens, and one small-cap call exceeded 300k tokens.
   - Impact: long runtime and high model cost; risk of unstable latency.
   - Fix: add a compressed dossier layer and manager transcript summarizer. Keep raw full transcript for audit, but pass compact evidence tables into later stages.

4. Replay is close-to-close deterministic, not full realistic execution.
   - Impact: current NAV does not model ST, suspension, limit-up/down execution, transaction cost, slippage, or order fill failures.
   - Fix: next run should execute `exploration/strategy.py` through `StrategyRunner` or `RQAlphaPlusRunner` with realistic constraints and compare to close-to-close replay.

5. Performance gate depends on start-date normalization.
   - Evidence: full-period benchmark includes January 2024 drawdown while the strategy is cash before first rebalance.
   - Impact: full-period excess return is optimistic versus first-rebalance rebased comparison.
   - Fix: standard report must publish both full-period and first-investable-date rebased metrics; gate policy should use the rebased metric unless cash-before-first-rebalance is intentional.

6. Max drawdown target is not met.
   - Evidence: replay max drawdown is -10.47% versus 10% target.
   - Impact: r4 should not enter standard without risk-control changes or explicit target relaxation.
   - Fix options: add volatility scaling, drawdown budget, cash sleeve, stop-risk policy, or lower exposure after adverse regime diagnostics.

7. Active portfolio construction is now optimizer-based but still single-objective.
   - Evidence: 24/24 target portfolios use `convex_alpha_l2_top_alpha` with `max_holdings=100`, `max_weight=5%`, and `active_l2_reg=1e-3`.
   - Impact: this fixes the earlier heuristic weighting issue, but does not yet include turnover, drawdown, industry, or style exposure constraints.
   - Fix: r5 should add turnover-aware previous-weight input and optional industry/style exposure constraints before claiming production readiness.

## Alpha Test Plan

1. Deterministic non-AI baseline.
   - Use the same factor universe, same rebalance dates, same max holdings, and same portfolio builder.
   - Build baselines from equal-weight factors, trailing IC-weighted factors, style momentum rule, and static r4 average weights.

2. Placebo committee.
   - Randomly sample factor sets with the same factor count and weight concentration as manager outputs.
   - Run at least 500 to 1000 replay paths and compare r4 excess NAV and IR percentile.

3. Timing ablation.
   - Keep the same factors but shuffle monthly factor weights across rebalance dates.
   - If performance disappears, alpha is more likely from regime timing; if it remains, alpha is mostly factor selection/static exposure.

4. Factor lifecycle-safe ablation.
   - Re-run feature packs with only active factors.
   - Compare r4 original versus lifecycle-clean r5 to measure contamination from withdrawn factors.

5. Exposure attribution.
   - Regress active returns on CNE5 beta, size, value, growth, residual volatility, and industry returns.
   - Treat residual alpha and timing contribution separately from style beta.

6. Cost and capacity stress.
   - Apply realistic transaction cost and turnover constraints.
   - Report net excess return, max drawdown, and IR after cost.

7. Walk-forward stability.
   - Freeze prompt/template and data contract after r4 fixes.
   - Run a later unseen period before using any result as evidence of alpha.

## Next r5 Checklist

- Add factor lifecycle state to feature packs and prompt-visible factor summaries.
- Hard-filter withdrawn/retracted factors from default candidate pool.
- Add `current_ledger_index.json` after ledger append.
- Add compact transcript/dossier mode to reduce manager prompt size.
- Run realistic StrategyRunner replay with execution constraints.
- Add rebased metric gate from first investable date.
- Add turnover-aware active optimizer constraints using previous weights.
- Add industry/style exposure constraints and drawdown-control layer if 10% max drawdown remains a hard target.
- Build alpha baselines and placebo distribution before claiming strategy alpha.
