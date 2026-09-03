# Anchor Alignment Summary — round r2

Generated from standard backtest artifacts. Anchors come from SPEC.8.2/8.3.

| Factor | RankIC actual | RankIC anchor | Top10 ann actual | Top10 ann anchor | Card | Open items |
|---|---:|---:|---:|---:|---|---:|
| BETA_TCN | 0.0681 | 0.0969 | +16.44% | +27.73% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_BETA_TCN.md` | 5 |
| ALPHA_TRANSFORMER | 0.0231 | 0.1137 | +8.39% | +32.66% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_ALPHA_TRANSFORMER.md` | 7 |
| THETA_RESMLP | 0.0504 | 0.0485 | +16.39% | +23.88% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_THETA_RESMLP.md` | 3 |
| DTLC_EQUAL | 0.0876 | 0.1202 | +16.56% | +32.46% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_DTLC_EQUAL.md` | 5 |
| DTLC_LINEAR | 0.0873 | 0.1239 | +17.30% | +32.95% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_DTLC_LINEAR.md` | 5 |
| DTLC_RL | 0.0810 | 0.1250 | +17.59% | +34.77% | `factor/panyue/dtlc_rl_decoupled_contrastive/rounds/r2/ALIGN_DIFF_DTLC_RL.md` | 9 |

## Cross-Factor Anchors

- A5 fusion gain: DTLC_LINEAR IC 0.0873 vs best single 0.0681.
- A6 PPO annualized gain: DTLC_RL +17.59% vs DTLC_LINEAR +17.30%.
- A6 PPO IC gain: DTLC_RL 0.0810 vs DTLC_LINEAR 0.0873.

## Next Gate

Open items remain. Do not standardize; run the next fix/train/infer/backtest cycle and regenerate these cards.
