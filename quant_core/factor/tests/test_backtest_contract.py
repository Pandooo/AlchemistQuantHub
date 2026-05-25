from pathlib import Path

import pytest

from quant_core.factor.backtest_contract import FactorBacktestContract, parse_factor_backtest_contract


def test_parse_factor_backtest_contract_explicit_spec(tmp_path: Path) -> None:
    spec = tmp_path / "SPEC.md"
    spec.write_text(
        """
start_date_repro: 2017-01-01
end_date_repro: 2023-12-31
horizons: 10
n_groups: 20
entry_lag: 1
收益字段: `ricequant_cn_eq_stock_quote_1d_close`
复权字段: `ricequant_cn_eq_stock_quote_1d_adj_factor`
""",
        encoding="utf-8",
    )

    contract = parse_factor_backtest_contract(spec)

    assert contract.start == "2017-01-01"
    assert contract.end == "2023-12-31"
    assert contract.horizons == (10,)
    assert contract.n_groups == 20
    assert contract.entry_lag == 1
    assert contract.close_field == "ricequant_cn_eq_stock_quote_1d_close"
    assert contract.adj_factor_field == "ricequant_cn_eq_stock_quote_1d_adj_factor"
    assert [issue for issue in contract.validate() if issue.severity == "ERROR"] == []


def test_contract_rejects_missing_required_fields() -> None:
    contract = FactorBacktestContract(start="2020-01-01", end="2020-12-31")

    with pytest.raises(ValueError, match="horizons"):
        contract.require_valid()
