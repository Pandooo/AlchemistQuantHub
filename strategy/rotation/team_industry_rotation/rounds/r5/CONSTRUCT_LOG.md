# r5 construct log

- round: r5
- phase: construct
- date: 2026-06-03
- scope: align-driven crowd factor formula update.

## Changes

- Updated SPEC §4.1.2 and §5.2 to make crowd volatility and beta stock-level components.
- Updated `exploration/strategy.py` `_build_crowd()`:
  - turnover remains RiceQuant stock turnover month aggregated by PIT CITIC industry and 3-month rolling average.
  - volatility now uses RiceQuant stock close to compute 63-trading-day stock return volatility, then PIT industry equal-weight aggregation.
  - beta now uses RiceQuant stock close to compute 63-trading-day stock beta versus all-A equal-weight stock return, then PIT industry equal-weight aggregation.
- Kept fund T sign unchanged per r3/r4 user checkpoint.

## Checks

- `python -m py_compile exploration/strategy.py exploration/diagnostics.py`: PASS.
