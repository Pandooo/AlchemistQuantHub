# ALIGN REPORT - r9 source formula recheck

- round: r9
- date: 2026-06-03
- mode: source-recheck
- status: source_formula_confirmed_not_standard_ready
- standard_ready: false

## 1. Scope

r9 rereads the original report only. It does not use r8 performance or p36 mismatch to infer formula direction, and it does not change SPEC, code, matrix data, or signal signs.

Checked pages:

- p20: fund factor to industry factor mapping flow
- p21: fund leading-effect factor construction
- p22: industry factor mapping diagram
- p24-p26: T factor long/short strategy result pages
- p36: latest indicator rank appendix

## 2. Source Findings

### p20: Final Mapping Direction

p20 explicitly defines contribution direction:

- fund adding a stock/industry is positive contribution, `DeltaW=+1`;
- fund reducing a stock/industry is negative contribution, `DeltaW=-1`;
- industry factor is `mean(DeltaW * FundScore)`.

This source evidence does not support reversing the final `delta_w` sign.

### p21: T Factor Formula

p21 explicitly defines stock hotness and the leading-effect formula:

- `SH_T = holding fund count share - float market value share`;
- leading effect uses previous-period holding weights and current-period stock-hotness improvement;
- `IFL_T = MA3{W_{T-1} * DeltaSH_T}`.

This source evidence supports the current strict formula direction used in r7/r8. It does not support replacing stock hotness with `float market value share - holding fund count share`.

### p22: Fund Score Interpretation

p22 states that `fund_factor` is larger when the fund score is higher. The diagram places high fund score plus add-industry behavior in the high industry score quadrant. This supports the positive `FundScore` interpretation in SPEC.

### p24-p26: Strategy Sort Direction

p24-p26 report that the industry factor `T(leading effect)` is used to build long and short industry portfolios, with the long portfolio outperforming the short portfolio. These pages do not introduce a separate inverse ranking rule.

### p36: Latest Rank Table

p36 is titled as latest industry indicators standardized by cross-sectional ranking. The table itself does not disclose an additional reverse-sort convention for the active equity fund manager expectation column. Therefore p36 alone cannot override the explicit formula signs on p20-p22.

## 3. Decision

Do not change symbols based on r8 alignment results.

The source report confirms:

- current `delta_w` sign convention is source-consistent;
- current `SH_T` sign convention is source-consistent;
- current `W_{T-1}` and MA3 structure is source-consistent;
- current interpretation that larger fund score is better is source-consistent.

The remaining strategy 3 mismatch should be treated as an implementation/data-detail gap, not as permission to flip signs.

## 4. Remaining Plausible Gaps

These gaps require further audit without changing the source formula:

1. Vendor field equivalence: report uses Wind, current implementation uses Gild `negotiablemv`; exact float-market-value timing/unit/universe may differ.
2. Fund factor sample construction: report says public active equity funds, but may have hidden fund-history, transformation, or manager-tenure treatment not visible in the slides.
3. Period alignment: report may use disclosure date, report date, or next trading day in a subtly different stage of fund T computation.
4. Stock universe in market-value share denominator: report may compute float-market-value share over a different stock universe than current all-A matrix.
5. Data frequency: p21 describes fund reports broadly, while current T matrix uses key quarterly holdings; semiannual/annual full holdings may be involved in the original fund factor construction.

## 5. Next Step

Recommended r10 direction:

1. Keep SPEC signs unchanged.
2. Audit only data-equivalence and hidden-implementation details:
   - Wind versus Gild float market value;
   - float market value denominator universe;
   - quarterly top-10 versus semiannual/annual full holdings;
   - disclosure-date versus report-date alignment at each stage.
3. If no source-supported correction is found, mark strategy 3 as source-formula-consistent but data/vendor-not-reproducible, and keep it out of standard.
