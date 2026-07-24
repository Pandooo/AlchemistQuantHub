from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
DRIVER_PATH = ROOT / "factor" / "panyue" / "us_abcm_research" / "cloud_deploy" / "run_r2_backtest.py"


def _load_driver():
    spec = importlib.util.spec_from_file_location(
        "us_abcm_backtest_driver_test_module",
        DRIVER_PATH,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _minimal_execution_policy(driver, *, symbols=("AAPL",)):
    dates = pd.to_datetime(["2026-06-01", "2026-06-02"])
    columns = pd.Index(symbols, dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=columns)
    return driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=columns,
        exit_signal=empty,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in columns
        },
    )


def _legal_execution_frame(
    run_dates: pd.DatetimeIndex,
    symbols: pd.Index,
    positions_by_symbol: dict[str, list[int]],
) -> pd.DataFrame:
    frame = pd.DataFrame(False, index=run_dates, columns=symbols, dtype=bool)
    for symbol, positions in positions_by_symbol.items():
        for position in positions:
            frame.iloc[int(position), frame.columns.get_loc(symbol)] = True
    return frame


class _FakePosition:
    def __init__(self, account, symbol, quantity=0):
        self.account = account
        self.symbol = symbol
        self.order_book_id = symbol
        self.quantity = int(quantity)
        self.dividend_receivable = 0.0

    @property
    def market_value(self):
        return float(self.quantity) * float(self.account.prices[self.symbol])

    @property
    def equity(self):
        return self.market_value + float(self.dividend_receivable)


class _FakeAccount:
    def __init__(self, *, cash, prices, quantities=None):
        self.total_cash = float(cash)
        self.prices = {str(symbol): float(price) for symbol, price in prices.items()}
        self.positions = {
            str(symbol): _FakePosition(self, str(symbol), quantity) for symbol, quantity in (quantities or {}).items()
        }

    @property
    def total_value(self):
        return self.total_cash + sum(position.equity for position in self.positions.values())

    def get_position(self, symbol):
        symbol = str(symbol)
        if symbol not in self.positions:
            self.positions[symbol] = _FakePosition(self, symbol)
        return self.positions[symbol]

    def get_positions(self):
        return list(self.positions.values())


def _fake_context(account, *, now="2026-06-01"):
    return SimpleNamespace(
        stock_account=account,
        portfolio=SimpleNamespace(positions=account.positions),
        now=pd.Timestamp(now),
        next_idx=0,
    )


def _handle_bar_with_cash_observation(strategy, context, bar_dict):
    strategy.before_trading(context)
    strategy.handle_bar(context, bar_dict)


def _empty_dividend_events(driver):
    return pd.DataFrame(columns=driver.DIVIDEND_EVENT_COLUMNS)


def _empty_consumed_dividend_events(driver):
    return pd.DataFrame(columns=driver.DIVIDEND_CONSUMED_COLUMNS)


def _install_minimal_dividend_identity(monkeypatch, driver):
    matrix_sha = "d" * 64
    consumer_events = _empty_dividend_events(driver)
    consumer_sha = driver._dividend_events_sha256(consumer_events)
    monkeypatch.setattr(driver, "_US_DIVIDEND_MATRIX_SHA256", matrix_sha)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_SHA256", consumer_sha)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_ROWS", 0)
    return matrix_sha, consumer_sha


def _minimal_matrix_identity(driver, policy):
    consumer_events = _empty_dividend_events(driver)
    return {
        "execution_policy": policy,
        driver.FMP_DIVIDEND_EVENT: {"storage_sha256": "d" * 64},
        "dividend_consumer_view": {
            "matrix_name": driver.FMP_DIVIDEND_EVENT,
            "consumer_values_sha256": driver._dividend_events_sha256(
                consumer_events
            ),
            "consumer_rows": 0,
        },
    }


def _cash_evidence_portfolio(dates):
    index = pd.DatetimeIndex(pd.to_datetime(dates), name="date")
    return pd.DataFrame(
        {
            "cash": [100.0] * len(index),
            "total_value": [200.0] * len(index),
            "market_value": [100.0] * len(index),
            "previous_session": [
                None,
                *index[:-1].strftime("%Y-%m-%d").tolist(),
            ],
            "previous_cash_after_bar": [np.nan, *([100.0] * (len(index) - 1))],
            "cash_before_trading": [100.0] * len(index),
            "observed_overnight_cash_change": [
                np.nan,
                *([0.0] * (len(index) - 1)),
            ],
            "observed_dividend_receivable": [0.0] * len(index),
            "position_equity_minus_market_value": [0.0] * len(index),
            "cash_after_bar": [100.0] * len(index),
        },
        index=index,
    )


def _bar(*, close=10.0, volume=1.0, open_=None, high=None, low=None):
    open_value = close if open_ is None else open_
    high_value = close if high is None else high
    low_value = close if low is None else low
    return SimpleNamespace(
        open=float(open_value),
        high=float(high_value),
        low=float(low_value),
        close=float(close),
        volume=float(volume),
    )


def _install_fake_rqalpha_apis(monkeypatch, driver, account):
    import rqalpha.apis as rqalpha_apis

    order_calls = []
    universe_calls = []

    def order_shares(symbol, quantity):
        assert type(quantity) is int
        symbol = str(symbol)
        price = float(account.prices[symbol])
        position = account.get_position(symbol)
        if quantity > 0:
            account.total_cash -= float(quantity) * price * (1.0 + driver.SINGLE_SIDE_COST)
        else:
            account.total_cash += float(-quantity) * price * (1.0 - driver.SINGLE_SIDE_COST)
        position.quantity += quantity
        order_calls.append((symbol, quantity))
        return SimpleNamespace(
            order_id=f"order-{len(order_calls)}",
            avg_price=price,
        )

    def update_universe(symbols):
        universe_calls.append(tuple(symbols))

    monkeypatch.setattr(rqalpha_apis, "order_shares", order_shares)
    monkeypatch.setattr(rqalpha_apis, "update_universe", update_universe)
    return order_calls, universe_calls


def test_backtest_params_preserve_monthly_and_weekly_contract():
    driver = _load_driver()

    monthly = driver.backtest_params("monthly", "^IXIC")
    weekly = driver.backtest_params("weekly", "SOXX")

    assert monthly.rebalance_mode == "month_end"
    assert monthly.rebalance_period == 20
    assert weekly.rebalance_mode == "week_end"
    assert weekly.rebalance_period == 5
    for params in (monthly, weekly):
        assert params.n_groups == 20
        assert params.entry_lag == 1
        assert params.benchmark in {"^IXIC", "SOXX"}
        assert params.benchmark_field == (
            "fmp_global_benchmark_dividend_adjusted_eod_1d_close"
        )
        assert params.close_field == "fmp_us_acs_eod_1d_close"
        assert params.adj_factor_field is None
        assert params.min_listing_days is None
        assert params.exclude_st is False
        assert params.exclude_suspended is False
        assert params.exclude_untradeable is False
        assert params.long_methods == ("group_top",)
    assert driver.EXPECTED_GROUP_TASKS == 20
    assert driver.GROUP_TASK_CONTRACT_VERSION == (
        "us_abcm_r2_backtest_v14_non_pit_oracle_10d_last_legal_gross_dividend"
    )
    assert driver.OUTPUT_CONTRACT_VERSION == (
        "us_abcm_r2_backtest_v15_non_pit_oracle_10d_last_legal_gross_dividend"
    )
    assert driver.US_EXECUTION_POLICY_VERSION == (
        "us_abcm_execution_policy_v8_non_pit_oracle_10d_last_legal_gross_dividend"
    )
    assert driver.BACKTEST_VARIANT == (
        "NON_PIT_ORACLE_10D_LAST_LEGAL_GROSS_DIVIDEND"
    )
    assert driver.ORACLE_LEAD_SESSIONS == 10
    assert driver.FMP_EXECUTION_POLICY_FIELDS == (
        "fmp_us_acs_info_static_delisted_date",
    )
    assert driver.POSITION_LIFECYCLE_AUDIT_VERSION == (
        "us_abcm_position_lifecycle_audit_v4"
    )
    assert driver.ROUND_LOT == 1
    assert driver.FMP_DIVIDEND_EVENT == "fmp_us_acs_dividend_event"
    assert driver.TASK_ARTIFACT_FILENAMES == (
        "nav.parquet",
        "portfolio.parquet",
        "trades.parquet",
        "positions.parquet",
        "execution_events.parquet",
        "consumed_dividend_events.parquet",
        "dividend_receivables.parquet",
        "execution_audit.json",
        "position_lifecycle_audit.json",
        "dividend_audit.json",
    )
    assert "equal_weight" not in monthly.to_dict().values()
    assert "equal_weight" not in weekly.to_dict().values()


def test_formal_outputs_do_not_advertise_equal_weight_baseline():
    source = DRIVER_PATH.read_text(encoding="utf-8")
    driver = _load_driver()

    assert '"equal_weight_baseline"' not in source
    assert "Equal-weight baseline" not in source
    assert [spec["symbol"] for spec in driver.BENCHMARK_SPECS] == ["^IXIC", "SOXX"]
    assert [spec["slug"] for spec in driver.BENCHMARK_SPECS] == [
        "nasdaq_composite",
        "soxx_proxy",
    ]


def test_standard_output_json_uses_file_specific_root_schema(tmp_path):
    driver = _load_driver()
    warnings_path = tmp_path / "warnings.json"
    params_path = tmp_path / "params.json"

    for payload in ([], ["warning"], [{"message": "warning"}]):
        warnings_path.write_text(json.dumps(payload), encoding="utf-8")
        assert driver._read_standard_output_json(
            warnings_path,
            name="warnings.json",
        ) == payload

    warnings_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="warnings.json.*list"):
        driver._read_standard_output_json(warnings_path, name="warnings.json")

    params_path.write_text('{"status": "PASS"}', encoding="utf-8")
    assert driver._read_standard_output_json(
        params_path,
        name="params.json",
    ) == {"status": "PASS"}
    params_path.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="params.json.*dict"):
        driver._read_standard_output_json(params_path, name="params.json")
    with pytest.raises(ValueError, match="JSON 根对象必须是 dict"):
        driver._read_json(params_path)

    params_path.write_text("not-json", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        driver._read_standard_output_json(params_path, name="params.json")


def test_exact_share_artifacts_and_canonical_order_book_id_fail_closed():
    driver = _load_driver()
    maximum = (1 << 53) - 1

    exact = driver._artifact_integer_values(
        pd.Series([maximum], dtype="object"),
        name="quantity",
        strictly_positive=False,
    )
    assert exact.tolist() == [maximum]
    with pytest.raises(OverflowError, match="exact"):
        driver._artifact_integer_values(
            pd.Series([maximum + 1], dtype="object"),
            name="quantity",
            strictly_positive=False,
        )

    dotted = pd.DataFrame(
        {"order_book_id": ["BRK.B"], "symbol": ["BRK"]}
    )
    assert driver._artifact_symbols(dotted, name="trades").tolist() == ["BRK.B"]
    for invalid in (None, np.nan, "", " "):
        with pytest.raises(ValueError, match="order_book_id"):
            driver._artifact_symbols(
                pd.DataFrame({"order_book_id": [invalid]}),
                name="trades",
            )
    with pytest.raises(ValueError, match="symbol"):
        driver._artifact_symbols(
            pd.DataFrame({"order_book_id": ["BRK.B"], "symbol": [np.nan]}),
            name="trades",
        )

    account = SimpleNamespace(
        get_position=lambda symbol: SimpleNamespace(quantity=maximum + 1)
    )
    with pytest.raises(driver.UsExecutionInvariantError, match="精确整股域"):
        driver._position_quantity(account, "AAPL")


def test_dividend_event_symbol_must_match_engine_canonical_form():
    driver = _load_driver()
    calendar = pd.date_range("2024-01-02", "2024-01-05", freq="B")
    event = pd.DataFrame(
        {
            "order_book_id": ["aapl"],
            "announcement_date": [pd.Timestamp("2024-01-02")],
            "ex_dividend_date": [pd.Timestamp("2024-01-03")],
            "book_closure_date": [pd.Timestamp("2024-01-02")],
            "payable_date": [pd.Timestamp("2024-01-05")],
            "dividend_cash_before_tax": [0.24],
            "round_lot": [1],
        }
    )

    with pytest.raises(ValueError, match="非 canonical 大写形式"):
        driver._validated_dividend_events(event, calendar_dates=calendar)
    event["order_book_id"] = "AAPL"
    validated = driver._validated_dividend_events(
        event,
        calendar_dates=calendar,
    )
    assert validated["order_book_id"].tolist() == ["AAPL"]
    assert driver._identity_symbol(" aapl ") == "AAPL"


def test_trade_event_reconciliation_is_unconditional():
    driver = _load_driver()
    empty_audit = driver._build_trade_event_audit(
        events=pd.DataFrame(),
        trades=pd.DataFrame(),
    )
    assert empty_audit["status"] == "PASS"

    trades = pd.DataFrame(
        {
            "order_id": ["order-1"],
            "order_book_id": ["BRK.B"],
            "symbol": ["BRK"],
            "side": ["BUY"],
            "last_quantity": [10],
            "transaction_cost": [0.15],
        }
    )
    no_event = driver._build_trade_event_audit(
        events=pd.DataFrame(),
        trades=trades,
    )
    assert no_event["status"] == "FAIL"
    assert no_event["trades_only_order_ids"] == ["order-1"]

    events = pd.DataFrame(
        {
            "order_book_id": ["BRK.B"],
            "symbol": ["BRK.B"],
            "requested_delta": [10],
            "filled_delta": [10],
            "position_before": [0],
            "position_after": [10],
            "execution_price": [10.0],
            "order_id": ["order-1"],
        }
    )
    matched = driver._build_trade_event_audit(events=events, trades=trades)
    assert matched["status"] == "PASS"
    assert matched["event_order_ids"] == matched["trade_order_ids"] == ["order-1"]

    cost_tampered = trades.copy()
    cost_tampered.loc[0, "transaction_cost"] = 0.14
    mismatch = driver._build_trade_event_audit(
        events=events,
        trades=cost_tampered,
    )
    assert mismatch["status"] == "FAIL"
    assert mismatch["failure_reasons"] == ["proportional_cost_mismatch"]


def test_all_cash_empty_sparse_artifacts_are_a_valid_terminal_state():
    driver = _load_driver()
    policy = _minimal_execution_policy(driver)
    nav = pd.Series(
        [1.0, 1.0],
        index=pd.to_datetime(["2026-06-01", "2026-06-02"]),
    )
    audit = driver._build_position_lifecycle_audit(
        nav=nav,
        trades=pd.DataFrame(),
        positions=pd.DataFrame(),
        execution_policy=policy,
        expected_end_date="2026-06-02",
        terminal_context_date="2026-06-02",
        terminal_context_holdings={},
        pending_liquidations={},
        exit_triggered=[],
    )

    assert audit["status"] == "PASS"
    assert audit["terminal_holdings_from_trades"] == {}
    assert audit["terminal_holdings_from_positions"] == {}
    assert audit["position_first_date"] is None
    assert audit["position_last_date"] is None


def test_lifecycle_audit_blocks_buy_from_earliest_state_date():
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-02"), "OLD"] = 1.0
    non_primary = empty.copy()
    non_primary.loc[pd.Timestamp("2026-06-03") :, "OLD"] = 1.0
    non_common = empty.copy()
    non_common.loc[pd.Timestamp("2026-06-01") :, "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=non_primary,
        non_common=non_common,
        last_legal_bar_by_symbol={"OLD": "2026-06-03"},
    )
    trades = pd.DataFrame(
        {
            "datetime": pd.to_datetime(
                ["2026-06-01 15:00:00", "2026-06-02 15:00:00"]
            ),
            "order_book_id": ["OLD", "OLD"],
            "symbol": ["OLD", "OLD"],
            "side": ["BUY", "SELL"],
            "last_quantity": [10, 10],
        }
    )
    positions = pd.DataFrame(
        {"order_book_id": ["OLD"], "symbol": ["OLD"], "quantity": [10]},
        index=pd.DatetimeIndex([pd.Timestamp("2026-06-01")], name="date"),
    )
    nav = pd.Series([1.0, 1.0, 1.0], index=dates)

    audit = driver._build_position_lifecycle_audit(
        nav=nav,
        trades=trades,
        positions=positions,
        execution_policy=policy,
        expected_end_date="2026-06-03",
        terminal_context_date="2026-06-03",
        terminal_context_holdings={},
        pending_liquidations={},
        exit_triggered=["OLD"],
    )

    assert policy["blocked_from"] == {"OLD": "2026-06-01"}
    assert audit["status"] == "FAIL"
    assert audit["failure_reasons"] == ["post_block_buy"]
    assert audit["post_block_buys"][0]["blocked_from"] == "2026-06-01"


def test_terminal_positive_holding_requires_legal_bar_on_expected_end():
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["AAPL"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)

    def compile_policy(last_legal: str):
        return driver._compile_execution_policy(
            calendar_dates=dates,
            symbols=symbols,
            exit_signal=empty,
            non_primary=empty,
            non_common=empty,
            last_legal_bar_by_symbol={"AAPL": last_legal},
        )

    end_policy = compile_policy("2026-06-03")
    stale_policy = compile_policy("2026-06-02")
    assert end_policy["identity_sha256"] != stale_policy["identity_sha256"]
    nav = pd.Series([1.0, 1.0, 1.0], index=dates)
    trades = pd.DataFrame(
        {
            "datetime": [pd.Timestamp("2026-06-01 15:00:00")],
            "order_book_id": ["AAPL"],
            "symbol": ["AAPL"],
            "side": ["BUY"],
            "last_quantity": [10],
        }
    )
    positions = pd.DataFrame(
        {
            "order_book_id": ["AAPL", "AAPL", "AAPL"],
            "symbol": ["AAPL", "AAPL", "AAPL"],
            "quantity": [10, 10, 10],
        },
        index=pd.DatetimeIndex(dates, name="date"),
    )

    common = {
        "nav": nav,
        "trades": trades,
        "positions": positions,
        "expected_end_date": "2026-06-03",
        "terminal_context_date": "2026-06-03",
        "terminal_context_holdings": {"AAPL": 10},
        "pending_liquidations": {},
        "exit_triggered": [],
    }
    assert driver._build_position_lifecycle_audit(
        execution_policy=end_policy,
        **common,
    )["status"] == "PASS"
    stale = driver._build_position_lifecycle_audit(
        execution_policy=stale_policy,
        **common,
    )
    assert stale["status"] == "FAIL"
    assert "terminal_without_final_legal_bar" in stale["failure_reasons"]
    assert stale["terminal_untradeable_holdings"]["AAPL"]["last_legal_bar"] == (
        "2026-06-02"
    )


def test_ecs_scheduler_contract_is_capped_at_five_workers():
    driver = _load_driver()

    parser = driver._parser()
    args = parser.parse_args(
        [
            "--formal",
            "formal.parquet",
            "--formal-meta",
            "formal.meta.json",
            "--matrix-root",
            "matrix",
            "--output-root",
            "output",
            "--run-dir",
            "run",
        ]
    )

    assert driver.MAX_ALLOWED_WORKERS == 5
    assert args.max_workers == 5
    assert args.output_root == Path("output")
    assert not hasattr(args, "seed_task_root")
    assert args.coordinator_state_dir is None


def test_scheme_a_parser_rejects_seed_task_reuse():
    driver = _load_driver()
    argv = [
        "--formal",
        "formal.parquet",
        "--formal-meta",
        "formal.meta.json",
        "--matrix-root",
        "matrix",
        "--output-root",
        "output",
        "--run-dir",
        "run",
        "--seed-task-root",
        "old-tasks",
    ]

    with pytest.raises(SystemExit):
        driver._parser().parse_args(argv)
    assert not hasattr(driver, "_seed_task_from_read_only_root")


@pytest.mark.parametrize(
    ("mode", "expected_modes"),
    [("weekly", {"weekly"}), ("all", {"monthly", "weekly"})],
)
def test_single_mode_coordinator_cannot_publish_root_run_success(
    tmp_path,
    monkeypatch,
    mode,
    expected_modes,
):
    driver = _load_driver()
    run_dir = tmp_path / mode / "run"
    state_dir = run_dir if mode == "all" else run_dir / "coordinators" / mode
    raw = pd.DataFrame(
        [[0.5]],
        index=pd.to_datetime(["2026-06-01"]),
        columns=["AAPL"],
    )
    benchmarks = pd.DataFrame(
        {"^IXIC": [100.0], "SOXX": [200.0]},
        index=raw.index,
    )
    policy = _minimal_execution_policy(driver)
    seen: list[tuple[str, Path, str]] = []

    monkeypatch.setattr(
        driver,
        "validate_formal",
        lambda *args, **kwargs: (raw, {"sha256": "formal"}),
    )
    monkeypatch.setattr(
        driver,
        "preflight_matrices",
        lambda *args, **kwargs: (
            raw,
            benchmarks,
            _minimal_matrix_identity(driver, policy),
            policy,
        ),
    )
    monkeypatch.setattr(
        driver,
        "postprocess_formal",
        lambda frame: (frame, {"idempotence": "PASS"}),
    )

    def fake_run_mode(selected_mode, **kwargs):
        seen.append(
            (
                selected_mode,
                kwargs["progress_dir"],
                kwargs["execution_policy"]["identity_sha256"],
            )
        )
        return {"status": "PASS", "mode": selected_mode}

    monkeypatch.setattr(driver, "run_mode", fake_run_mode)
    argv = [
        "--formal",
        str(tmp_path / "formal.parquet"),
        "--formal-meta",
        str(tmp_path / "formal.meta.json"),
        "--matrix-root",
        str(tmp_path / "matrix"),
        "--output-root",
        str(tmp_path / mode / "output"),
        "--run-dir",
        str(run_dir),
        "--mode",
        mode,
    ]
    if mode != "all":
        argv.extend(["--coordinator-state-dir", str(state_dir)])

    assert driver.main(argv) == 0
    assert {selected for selected, _, _ in seen} == expected_modes
    assert all(path.resolve() == state_dir.resolve() for _, path, _ in seen)
    assert {policy_sha for _, _, policy_sha in seen} == {policy["identity_sha256"]}
    staged_policy = json.loads((run_dir / "execution_policy.json").read_text(encoding="utf-8"))
    assert staged_policy == policy
    success_path = state_dir / "_SUCCESS.json"
    success = json.loads(success_path.read_text(encoding="utf-8"))
    assert set(success["modes"]) == expected_modes
    if mode == "all":
        assert success["scope"] == "run"
        assert success_path == run_dir / "_SUCCESS.json"
    else:
        assert success["scope"] == "mode_coordinator"
        assert not (run_dir / "_SUCCESS.json").exists()


def test_single_mode_requires_fixed_coordinator_state_directory(tmp_path):
    driver = _load_driver()
    run_dir = tmp_path / "run"

    with pytest.raises(ValueError, match="coordinator state 必须精确落在"):
        driver.main(
            [
                "--formal",
                str(tmp_path / "formal.parquet"),
                "--formal-meta",
                str(tmp_path / "formal.meta.json"),
                "--matrix-root",
                str(tmp_path / "matrix"),
                "--output-root",
                str(tmp_path / "output"),
                "--run-dir",
                str(run_dir),
                "--mode",
                "weekly",
                "--coordinator-state-dir",
                str(run_dir / "wrong"),
            ]
        )


def test_single_mode_rejects_symlinked_coordinator_state_root(tmp_path):
    driver = _load_driver()
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "coordinators").symlink_to(run_dir, target_is_directory=True)

    with pytest.raises(ValueError, match="不得为 symlink"):
        driver.main(
            [
                "--formal",
                str(tmp_path / "formal.parquet"),
                "--formal-meta",
                str(tmp_path / "formal.meta.json"),
                "--matrix-root",
                str(tmp_path / "matrix"),
                "--output-root",
                str(tmp_path / "output"),
                "--run-dir",
                str(run_dir),
                "--mode",
                "weekly",
                "--coordinator-state-dir",
                str(run_dir / "coordinators" / "weekly"),
            ]
        )


def test_postprocess_formal_matches_declared_factor_terminal_rank():
    driver = _load_driver()
    columns = pd.Index([f"US{i:02d}" for i in range(12)])
    score = pd.DataFrame(
        [
            np.linspace(-20.0, 5.0, len(columns)),
            [1.0, 1.0, 2.0, 3.0, 5.0, 8.0, 13.0, 21.0, 34.0, 55.0, np.nan, 89.0],
        ],
        index=pd.to_datetime(["2026-06-01", "2026-06-02"]),
        columns=columns,
    )
    raw_copy = score.copy()

    processed, lineage = driver.postprocess_formal(score)

    pd.testing.assert_frame_equal(score, raw_copy)
    pd.testing.assert_frame_equal(processed, processed.rank(axis=1, pct=True))
    assert lineage["duplicate_check"] == "PASS"
    assert lineage["idempotence"]["exact_equal_nan"] is True
    assert [step["method"] for step in lineage["factor_stage"]] == [
        "mad_winsorize",
        "standardize",
    ]


def test_validate_formal_fail_closed_identity_and_axes(tmp_path, monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02"])
    columns = pd.Index([f"US{i:02d}" for i in range(30)])
    score = pd.DataFrame(
        np.arange(60, dtype=float).reshape(2, 30),
        index=dates,
        columns=columns,
    )
    formal = tmp_path / "formal_factor.parquet"
    meta = tmp_path / "formal_factor.meta.json"
    score.to_parquet(formal)
    expected_sha = hashlib.sha256(formal.read_bytes()).hexdigest()
    monkeypatch.setattr(driver, "EXPECTED_FORMAL_SHAPE", score.shape)
    monkeypatch.setattr(driver, "EXPECTED_FIRST_DATE", "2026-06-01")
    monkeypatch.setattr(driver, "END_DATE", "2026-06-02")
    meta.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "variant": "us_abcm_r2_r3_aligned",
                "path": "weekly",
                "aggregation": "exact five-seed arithmetic mean",
                "start": "2026-06-01",
                "end": "2026-06-02",
                "model_years": list(range(2020, 2027)),
                "seeds": [1, 2, 3, 4, 5],
                "formal_sha256": expected_sha,
            }
        ),
        encoding="utf-8",
    )

    loaded, identity = driver.validate_formal(
        formal,
        meta,
        expected_sha256=expected_sha,
    )

    pd.testing.assert_frame_equal(loaded, score)
    assert identity["sha256"] == expected_sha
    assert identity["shape"] == [2, 30]
    assert identity["min_finite_cross_section"] == 30


def test_task_identity_covers_schedule_universe_execution_policy_and_helper(monkeypatch):
    driver = _load_driver()
    base = SimpleNamespace(
        label="group_0",
        start_date="2020-01-01",
        end_date="2026-07-08",
        matrix_root="/matrix",
        target_gross=1.0,
        use_running_total_optimization=False,
        universe=["AAPL", "BRK.B"],
        schedule=[("2026-06-01", ["AAPL"])],
        matrix_preload=None,
    )
    changed = SimpleNamespace(**vars(base))
    changed.schedule = [("2026-06-01", ["BRK.B"])]

    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY_SHA256", "a" * 64)
    matrix_sha, consumer_sha = _install_minimal_dividend_identity(
        monkeypatch,
        driver,
    )
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: "c" * 64)
    base_sha = driver._task_spec_sha256(base)
    assert base_sha == driver._task_spec_sha256(base)
    assert base_sha != driver._task_spec_sha256(changed)

    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY_SHA256", "b" * 64)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY_SHA256", "a" * 64)
    monkeypatch.setattr(driver, "_US_DIVIDEND_MATRIX_SHA256", "1" * 64)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_US_DIVIDEND_MATRIX_SHA256", matrix_sha)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_SHA256", "2" * 64)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_SHA256", consumer_sha)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_ROWS", 1)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_US_DIVIDEND_CONSUMER_ROWS", 0)
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: "d" * 64)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: "c" * 64)
    monkeypatch.setattr(driver, "_sha256_file", lambda path: "e" * 64)
    assert base_sha != driver._task_spec_sha256(base)
    monkeypatch.setattr(driver, "_sha256_file", lambda path: "f" * 64)
    driver_sha_bound = driver._task_spec_sha256(base)
    monkeypatch.setattr(
        driver,
        "POSITION_LIFECYCLE_AUDIT_VERSION",
        "us_abcm_position_lifecycle_audit_future",
    )
    assert driver_sha_bound != driver._task_spec_sha256(base)


def test_task_marker_commits_current_artifact_set_and_policy_sha(
    tmp_path,
    monkeypatch,
):
    driver = _load_driver()
    policy = _minimal_execution_policy(driver, symbols=("AAPL", "BRK.B"))
    policy_sha = policy["identity_sha256"]
    helper_sha = "b" * 64
    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY", policy)
    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY_SHA256", policy_sha)
    dividend_matrix_sha, dividend_consumer_sha = (
        _install_minimal_dividend_identity(monkeypatch, driver)
    )
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: helper_sha)
    monkeypatch.setenv("US_ABCM_BACKTEST_TASK_ROOT", str(tmp_path / "tasks"))
    spec = SimpleNamespace(
        label="group_7",
        start_date="2026-06-01",
        end_date="2026-06-02",
        matrix_root="/matrix",
        target_gross=1.0,
        use_running_total_optimization=False,
        universe=["AAPL", "BRK.B"],
        schedule=[("2026-06-01", ["AAPL"])],
        matrix_preload=None,
    )
    nav = pd.Series(
        [1.0, 1.01],
        index=pd.to_datetime(["2026-06-01", "2026-06-02"]),
        name="nav",
    )
    trades = pd.DataFrame(
        {
            "datetime": pd.to_datetime(["2026-06-01 15:00:00"]),
            "order_book_id": ["AAPL"],
            "symbol": ["AAPL"],
            "order_id": ["order-1"],
            "side": ["BUY"],
            "last_quantity": [10],
            "transaction_cost": [0.15],
        }
    )
    execution_events = pd.DataFrame(
        {
            "order_book_id": ["AAPL"],
            "symbol": ["AAPL"],
            "requested_delta": [10],
            "filled_delta": [10],
            "position_before": [0],
            "position_after": [10],
            "execution_price": [10.0],
            "order_id": ["order-1"],
        }
    )
    trade_event_audit = driver._build_trade_event_audit(
        events=execution_events,
        trades=trades,
    )
    positions = pd.DataFrame(
        {
            "order_book_id": ["AAPL", "AAPL"],
            "symbol": ["AAPL", "AAPL"],
            "quantity": [10, 10],
        },
        index=pd.DatetimeIndex(
            pd.to_datetime(["2026-06-01", "2026-06-02"]),
            name="date",
        ),
    )
    position_audit = driver._build_position_lifecycle_audit(
        nav=nav,
        trades=trades,
        positions=positions,
        execution_policy=policy,
        expected_end_date=spec.end_date,
        terminal_context_date=spec.end_date,
        terminal_context_holdings={"AAPL": 10},
        pending_liquidations={},
        exit_triggered=[],
        quantity_domain_blocked={"BRK.B": "2026-06-01"},
    )
    assert position_audit["status"] == "PASS"
    portfolio = _cash_evidence_portfolio(nav.index)
    consumed_dividend_events = _empty_consumed_dividend_events(driver)
    dividend_receivables = driver._normalized_dividend_receivables(
        pd.DataFrame()
    )
    dividend_audit = driver._build_dividend_audit(
        consumed_events=consumed_dividend_events,
        receivables=dividend_receivables,
        portfolio=portfolio,
        dividend_matrix_sha256=dividend_matrix_sha,
        expected_end_date=spec.end_date,
    )
    assert dividend_audit["status"] == "PASS"

    def fake_run_us_single(task_spec):
        driver._LAST_US_RUN_ARTIFACTS = {
            "portfolio": portfolio,
            "trades": trades,
            "positions": positions,
            "execution_events": execution_events,
            "consumed_dividend_events": consumed_dividend_events,
            "dividend_receivables": dividend_receivables,
            "execution_audit": {
                "status": "PASS",
                "execution_policy_sha256": policy_sha,
                "dividend_matrix_sha256": dividend_matrix_sha,
                "dividend_consumer_sha256": dividend_consumer_sha,
                "dividend_consumer_rows": 0,
                "execution_helper_sha256": helper_sha,
                "position_lifecycle_audit_sha256": position_audit[
                    "identity_sha256"
                ],
                "trade_event_audit": trade_event_audit,
                "trade_event_audit_sha256": trade_event_audit[
                    "identity_sha256"
                ],
                "pending_liquidations": {},
                "exit_triggered": [],
                "quantity_domain_blocked": {"BRK.B": "2026-06-01"},
                "terminal_context_date": spec.end_date,
                "terminal_context_holdings": {"AAPL": 10},
                "dividend_audit_sha256": dividend_audit["identity_sha256"],
            },
            "position_lifecycle_audit": position_audit,
            "dividend_audit": dividend_audit,
        }
        return task_spec.label, nav

    monkeypatch.setattr(driver, "_run_us_single", fake_run_us_single)

    returned_label, returned_nav = driver._run_single_with_marker(spec)

    assert returned_label == spec.label
    pd.testing.assert_series_equal(returned_nav, nav)
    task_dir, artifact_paths, success_path = driver._task_paths(
        tmp_path / "tasks",
        spec.label,
    )
    assert set(artifact_paths) == set(driver.TASK_ARTIFACT_FILENAMES)
    assert all(path.is_file() for path in artifact_paths.values())
    marker = json.loads(success_path.read_text(encoding="utf-8"))
    assert marker["execution_policy_sha256"] == policy_sha
    assert marker["execution_helper_sha256"] == helper_sha
    assert marker["dividend_matrix_sha256"] == dividend_matrix_sha
    assert marker["dividend_consumer_sha256"] == dividend_consumer_sha
    assert marker["dividend_consumer_rows"] == 0
    assert set(marker["artifact_sha256"]) == set(driver.TASK_ARTIFACT_FILENAMES)
    execution_audit = json.loads(
        artifact_paths["execution_audit.json"].read_text(encoding="utf-8")
    )
    assert execution_audit["quantity_domain_blocked"] == {
        "BRK.B": "2026-06-01"
    }
    assert position_audit["quantity_domain_blocked"] == {
        "BRK.B": "2026-06-01"
    }
    validated = driver._validate_task_artifacts(
        artifact_paths=artifact_paths,
        marker=marker,
        expected_spec_sha256=driver._task_spec_sha256(spec),
        expected_policy_sha256=policy_sha,
        expected_dividend_sha256=dividend_matrix_sha,
        expected_dividend_consumer_sha256=dividend_consumer_sha,
        expected_dividend_consumer_rows=0,
        expected_helper_sha256=helper_sha,
        expected_end_date=spec.end_date,
    )
    pd.testing.assert_series_equal(validated, nav)
    running = json.loads((task_dir / "_RUNNING.json").read_text(encoding="utf-8"))
    assert running["status"] == "COMPLETED"

    incomplete = {**marker, "artifact_sha256": dict(marker["artifact_sha256"])}
    incomplete["artifact_sha256"].pop("positions.parquet")
    with pytest.raises(ValueError, match="artifact_sha256 集合漂移"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=incomplete,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )

    cost_tampered = trades.copy()
    cost_tampered.loc[0, "transaction_cost"] = 0.14
    cost_tampered.to_parquet(artifact_paths["trades.parquet"])
    cost_marker = {
        **marker,
        "artifact_sha256": {
            **marker["artifact_sha256"],
            "trades.parquet": driver._sha256_file(
                artifact_paths["trades.parquet"]
            ),
        },
    }
    with pytest.raises(ValueError, match="trade/event audit 独立复算漂移"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=cost_marker,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )
    trades.to_parquet(artifact_paths["trades.parquet"])

    missing_quantity_lineage = dict(execution_audit)
    missing_quantity_lineage.pop("quantity_domain_blocked")
    driver._atomic_json(
        artifact_paths["execution_audit.json"],
        missing_quantity_lineage,
    )
    missing_quantity_marker = {
        **marker,
        "artifact_sha256": {
            **marker["artifact_sha256"],
            "execution_audit.json": driver._sha256_file(
                artifact_paths["execution_audit.json"]
            ),
        },
    }
    with pytest.raises(ValueError, match="quantity_domain_blocked lineage"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=missing_quantity_marker,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )

    tampered_quantity_lineage = {
        **execution_audit,
        "quantity_domain_blocked": {"BRK.B": "2026-06-02"},
    }
    driver._atomic_json(
        artifact_paths["execution_audit.json"],
        tampered_quantity_lineage,
    )
    tampered_quantity_marker = {
        **marker,
        "artifact_sha256": {
            **marker["artifact_sha256"],
            "execution_audit.json": driver._sha256_file(
                artifact_paths["execution_audit.json"]
            ),
        },
    }
    with pytest.raises(ValueError, match="quantity_domain_blocked lineage 漂移"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=tampered_quantity_marker,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )

    future_quantity_lineage = {
        **execution_audit,
        "quantity_domain_blocked": {
            **execution_audit["quantity_domain_blocked"],
            "FUTURE": "2026-06-03",
        },
    }
    driver._atomic_json(
        artifact_paths["execution_audit.json"],
        future_quantity_lineage,
    )
    future_quantity_marker = {
        **marker,
        "artifact_sha256": {
            **marker["artifact_sha256"],
            "execution_audit.json": driver._sha256_file(
                artifact_paths["execution_audit.json"]
            ),
        },
    }
    with pytest.raises(ValueError, match="quantity_domain_blocked lineage 漂移"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=future_quantity_marker,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )
    driver._atomic_json(
        artifact_paths["execution_audit.json"],
        execution_audit,
    )

    positions.iloc[0:0].to_parquet(artifact_paths["positions.parquet"])
    semantic_tamper = {
        **marker,
        "artifact_sha256": {
            **marker["artifact_sha256"],
            "positions.parquet": driver._sha256_file(
                artifact_paths["positions.parquet"]
            ),
        },
    }
    with pytest.raises(ValueError, match="position_lifecycle_audit 独立复算漂移"):
        driver._validate_task_artifacts(
            artifact_paths=artifact_paths,
            marker=semantic_tamper,
            expected_policy_sha256=policy_sha,
            expected_end_date=spec.end_date,
        )


def test_task_success_marker_is_committed_only_after_independent_replay(
    tmp_path,
    monkeypatch,
):
    driver = _load_driver()
    policy = _minimal_execution_policy(driver)
    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY", policy)
    monkeypatch.setattr(
        driver,
        "_US_EXECUTION_POLICY_SHA256",
        policy["identity_sha256"],
    )
    _install_minimal_dividend_identity(monkeypatch, driver)
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: "b" * 64)
    monkeypatch.setenv("US_ABCM_BACKTEST_TASK_ROOT", str(tmp_path / "tasks"))
    spec = SimpleNamespace(
        label="group_8",
        start_date="2026-06-01",
        end_date="2026-06-02",
        matrix_root="/matrix",
        target_gross=1.0,
        use_running_total_optimization=False,
        universe=["AAPL"],
        schedule=[("2026-06-01", ["AAPL"])],
        matrix_preload=None,
    )
    nav = pd.Series(
        [1.0, 1.01],
        index=pd.to_datetime(["2026-06-01", "2026-06-02"]),
        name="nav",
    )

    def fake_run_us_single(task_spec):
        driver._LAST_US_RUN_ARTIFACTS = {
            "portfolio": pd.DataFrame(),
            "trades": pd.DataFrame(),
            "positions": pd.DataFrame(),
            "execution_events": pd.DataFrame(),
            "consumed_dividend_events": pd.DataFrame(),
            "dividend_receivables": pd.DataFrame(),
            "execution_audit": {"status": "PASS"},
            "position_lifecycle_audit": {"status": "PASS"},
            "dividend_audit": {"status": "PASS"},
        }
        return task_spec.label, nav

    monkeypatch.setattr(driver, "_run_us_single", fake_run_us_single)
    monkeypatch.setattr(
        driver,
        "_validate_task_artifacts",
        lambda **kwargs: (_ for _ in ()).throw(
            ValueError("synthetic independent replay failure")
        ),
    )

    with pytest.raises(ValueError, match="independent replay failure"):
        driver._run_single_with_marker(spec)

    task_dir, _, success_path = driver._task_paths(
        tmp_path / "tasks",
        spec.label,
    )
    assert not success_path.exists()
    running = json.loads((task_dir / "_RUNNING.json").read_text(encoding="utf-8"))
    assert running["status"] == "FAILED"
    failure_paths = list(task_dir.glob("_FAILED.*.json"))
    assert len(failure_paths) == 1
    failure = json.loads(failure_paths[0].read_text(encoding="utf-8"))
    assert failure["error"] == "synthetic independent replay failure"


def test_failed_task_persists_available_lifecycle_audit_detail(
    tmp_path,
    monkeypatch,
):
    driver = _load_driver()
    policy = _minimal_execution_policy(driver)
    monkeypatch.setattr(driver, "_US_EXECUTION_POLICY", policy)
    monkeypatch.setattr(
        driver,
        "_US_EXECUTION_POLICY_SHA256",
        policy["identity_sha256"],
    )
    _install_minimal_dividend_identity(monkeypatch, driver)
    monkeypatch.setattr(driver, "_execution_helper_sha256", lambda: "b" * 64)
    monkeypatch.setenv("US_ABCM_BACKTEST_TASK_ROOT", str(tmp_path / "tasks"))
    spec = SimpleNamespace(
        label="group_9",
        start_date="2026-06-01",
        end_date="2026-06-02",
        matrix_root="/matrix",
        target_gross=1.0,
        use_running_total_optimization=False,
        universe=["AAPL"],
        schedule=[("2026-06-01", ["AAPL"])],
        matrix_preload=None,
    )
    failure_audit = {
        "version": driver.POSITION_LIFECYCLE_AUDIT_VERSION,
        "status": "FAIL",
        "execution_policy_sha256": policy["identity_sha256"],
        "failure_reasons": ["pending_liquidations"],
        "identity_sha256": "c" * 64,
    }

    def fail_with_audit(task_spec):
        driver._LAST_US_RUN_ARTIFACTS = {
            "trades": pd.DataFrame(),
            "positions": pd.DataFrame(),
            "execution_events": pd.DataFrame(),
            "execution_audit": {
                "trade_event_audit": {
                    "status": "PASS",
                    "failure_reasons": [],
                }
            },
            "position_lifecycle_audit": failure_audit,
        }
        raise driver.UsExecutionInvariantError("synthetic lifecycle failure")

    monkeypatch.setattr(driver, "_run_us_single", fail_with_audit)
    with pytest.raises(driver.UsExecutionInvariantError):
        driver._run_single_with_marker(spec)

    task_dir = tmp_path / "tasks" / spec.label
    failure_files = list(task_dir.glob("_FAILED.*.json"))
    assert len(failure_files) == 1
    failure = json.loads(failure_files[0].read_text(encoding="utf-8"))
    assert failure["position_lifecycle_audit"] == failure_audit
    assert failure["trade_event_audit"]["status"] == "PASS"
    running = json.loads((task_dir / "_RUNNING.json").read_text(encoding="utf-8"))
    assert running["status"] == "FAILED"
    assert running["position_lifecycle_audit"]["failure_reasons"] == [
        "pending_liquidations"
    ]


def test_non_pit_oracle_compiler_exits_ten_sessions_before_delisted_date():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=30)
    run_dates = calendar[1:25]
    symbols = pd.Index(["ORACLE", "UNKNOWN"], dtype="object")
    delisted = calendar[20]
    static_dates = pd.DataFrame(
        {
            "symbol": ["ORACLE", "UNKNOWN"],
            "date": [delisted, pd.NaT],
        }
    )

    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=symbols,
        static_delisted_dates=static_dates,
        legal_execution=pd.DataFrame(
            True, index=run_dates, columns=symbols, dtype=bool
        ),
    )

    execution_date = calendar[10].strftime("%Y-%m-%d")
    record = policy["exit_by_date"][execution_date][0]
    assert policy["backtest_variant"] == (
        "NON_PIT_ORACLE_10D_LAST_LEGAL_GROSS_DIVIDEND"
    )
    assert policy["non_pit"] is True
    assert policy["oracle_lead_sessions"] == 10
    assert policy["oracle_last_legal_enabled"] is True
    assert record == {
        "symbol": "ORACLE",
        "reason": "non_pit_oracle_10d_delisted_date_exit",
        "resolution_reason": "lead_10d",
        "signal_date": calendar[9].strftime("%Y-%m-%d"),
        "policy_date": execution_date,
        "scheduled_execution_date": execution_date,
        "resolved_execution_date": execution_date,
        "provider_delisted_date": delisted.strftime("%Y-%m-%d"),
        "last_legal_scope_end": execution_date,
        "observed_prelead_legal_bar": execution_date,
        "observed_last_legal_bar": run_dates[-1].strftime("%Y-%m-%d"),
        "last_legal_bar_censored": True,
        "block_only": False,
    }
    assert policy["non_primary_from"] == {
        "ORACLE": delisted.strftime("%Y-%m-%d")
    }
    assert policy["non_common_from"] == {}
    assert policy["blocked_from"] == {"ORACLE": execution_date}
    assert policy["counts"]["missing_provider_delisted_symbols"] == 1
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_compiler_rejects_delisted_date_past_calendar_watermark():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=20)

    with pytest.raises(ValueError, match="官方 calendar 水位不足"):
        driver._compile_non_pit_oracle_execution_policy(
            calendar_dates=calendar,
            run_dates=calendar[:15],
            symbols=pd.Index(["FUTURE"], dtype="object"),
            static_delisted_dates=pd.DataFrame(
                {
                    "symbol": ["FUTURE"],
                    "date": [calendar[-1] + pd.Timedelta(days=7)],
                }
            ),
            legal_execution=pd.DataFrame(
                True,
                index=calendar[:15],
                columns=pd.Index(["FUTURE"], dtype="object"),
                dtype=bool,
            ),
        )


def test_non_pit_oracle_caps_ten_day_exit_at_last_legal_bar():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=40)
    run_dates = calendar[:30]
    delisted = calendar[25]
    nominal = calendar[15]
    last_legal = calendar[12]

    legal_execution = _legal_execution_frame(
        run_dates,
        pd.Index(["CAP"], dtype="object"),
        {"CAP": [12, len(run_dates) - 1]},
    )
    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=pd.Index(["CAP"], dtype="object"),
        static_delisted_dates=pd.DataFrame(
            {"symbol": ["CAP"], "date": [delisted]}
        ),
        legal_execution=legal_execution,
    )

    effective = last_legal.strftime("%Y-%m-%d")
    record = policy["exit_by_date"][effective][0]
    assert record["reason"] == "non_pit_oracle_10d_last_legal_cap_exit"
    assert record["resolution_reason"] == "last_legal_cap"
    assert record["scheduled_execution_date"] == nominal.strftime("%Y-%m-%d")
    assert record["resolved_execution_date"] == effective
    assert record["signal_date"] == calendar[11].strftime("%Y-%m-%d")
    assert record["last_legal_scope_end"] == nominal.strftime("%Y-%m-%d")
    assert record["observed_prelead_legal_bar"] == effective
    assert record["observed_last_legal_bar"] == run_dates[-1].strftime(
        "%Y-%m-%d"
    )
    assert record["last_legal_bar_censored"] is True
    assert policy["counts"]["last_legal_cap_exit_commands"] == 1
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_hcxz_ticker_reuse_cannot_poison_prelead_exit():
    driver = _load_driver()
    calendar = pd.DatetimeIndex(
        pd.to_datetime(
            [
                "2020-01-02",
                "2021-06-30",
                "2025-04-14",
                "2025-04-15",
                "2025-04-16",
                "2025-04-17",
                "2025-04-21",
                "2025-04-22",
                "2025-04-23",
                "2025-04-24",
                "2025-04-25",
                "2025-04-28",
                "2025-04-29",
                "2025-04-30",
                "2025-05-01",
                "2025-06-12",
            ]
        )
    )
    symbols = pd.Index(["HCXZ"], dtype="object")
    legal_execution = _legal_execution_frame(
        calendar,
        symbols,
        {"HCXZ": [1, 15]},
    )

    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=calendar,
        symbols=symbols,
        static_delisted_dates=pd.DataFrame(
            {"symbol": ["HCXZ"], "date": [pd.Timestamp("2025-04-30")]}
        ),
        legal_execution=legal_execution,
    )

    record = policy["exit_by_date"]["2021-06-30"][0]
    assert record["scheduled_execution_date"] == "2025-04-15"
    assert record["resolved_execution_date"] == "2021-06-30"
    assert record["observed_prelead_legal_bar"] == "2021-06-30"
    assert record["observed_last_legal_bar"] == "2025-06-12"
    assert record["provider_delisted_date"] == "2025-04-30"
    assert policy["blocked_from"] == {"HCXZ": "2021-06-30"}
    assert policy["non_primary_from"] == {"HCXZ": "2025-04-30"}
    assert policy["counts"]["global_last_legal_after_lead_symbols"] == 1
    assert sum(map(len, policy["exit_by_date"].values())) == 1
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_blocks_when_windowed_lead_has_no_prior_legal_bar():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=40)
    run_dates = calendar[:30]
    symbols = pd.Index(["NO_PRELEAD"], dtype="object")
    legal_execution = _legal_execution_frame(
        run_dates,
        symbols,
        {"NO_PRELEAD": [20, 29]},
    )

    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=symbols,
        static_delisted_dates=pd.DataFrame(
            {"symbol": ["NO_PRELEAD"], "date": [calendar[25]]}
        ),
        legal_execution=legal_execution,
    )

    scheduled = calendar[15].strftime("%Y-%m-%d")
    record = policy["exit_by_date"][scheduled][0]
    assert record["reason"] == "non_pit_oracle_10d_no_prelead_legal_block"
    assert record["resolution_reason"] == "no_prelead_legal_block"
    assert record["resolved_execution_date"] == scheduled
    assert record["observed_prelead_legal_bar"] is None
    assert record["block_only"] is True
    assert policy["blocked_from"] == {"NO_PRELEAD": scheduled}
    assert policy["counts"]["no_prelead_legal_block_commands"] == 1
    assert policy["counts"]["block_only_commands"] == 1
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_does_not_infer_exit_when_lead_is_after_run_end():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=40)
    run_dates = calendar[:10]
    symbols = pd.Index(["RIGHT_CENSORED"], dtype="object")

    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=symbols,
        static_delisted_dates=pd.DataFrame(
            {"symbol": ["RIGHT_CENSORED"], "date": [calendar[25]]}
        ),
        legal_execution=pd.DataFrame(
            True, index=run_dates, columns=symbols, dtype=bool
        ),
    )

    assert policy["exit_by_date"] == {}
    assert policy["counts"]["exit_commands"] == 0
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_identity_covers_prelead_legal_history():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=40)
    run_dates = calendar[:30]
    symbols = pd.Index(["IDENTITY"], dtype="object")
    static_dates = pd.DataFrame(
        {"symbol": ["IDENTITY"], "date": [calendar[25]]}
    )

    def compile_with(positions: list[int]):
        return driver._compile_non_pit_oracle_execution_policy(
            calendar_dates=calendar,
            run_dates=run_dates,
            symbols=symbols,
            static_delisted_dates=static_dates,
            legal_execution=_legal_execution_frame(
                run_dates,
                symbols,
                {"IDENTITY": positions},
            ),
        )

    left = compile_with([12, 29])
    left_again = compile_with([12, 29])
    right = compile_with([13, 29])

    assert left["identity_sha256"] == left_again["identity_sha256"]
    assert left["identity_sha256"] != right["identity_sha256"]
    assert left["legal_execution_sha256"] != right["legal_execution_sha256"]
    assert driver._validated_execution_policy(left) == left
    assert driver._validated_execution_policy(right) == right


def test_non_pit_oracle_uses_uncensored_last_legal_when_delisted_date_missing():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=30)
    run_dates = calendar[:25]
    last_legal = calendar[12]
    symbols = pd.Index(["FALLBACK", "CENSORED", "NO_BAR"], dtype="object")

    legal_execution = _legal_execution_frame(
        run_dates,
        symbols,
        {
            "FALLBACK": [12],
            "CENSORED": [len(run_dates) - 1],
            "NO_BAR": [],
        },
    )
    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=symbols,
        static_delisted_dates=pd.DataFrame(
            {"symbol": list(symbols), "date": [pd.NaT, pd.NaT, pd.NaT]}
        ),
        legal_execution=legal_execution,
    )

    effective = last_legal.strftime("%Y-%m-%d")
    record = policy["exit_by_date"][effective][0]
    assert record["symbol"] == "FALLBACK"
    assert record["reason"] == "non_pit_oracle_last_legal_fallback_exit"
    assert record["resolution_reason"] == "last_legal_fallback"
    assert record["scheduled_execution_date"] is None
    assert record["provider_delisted_date"] is None
    assert record["last_legal_scope_end"] is None
    assert record["observed_prelead_legal_bar"] is None
    assert record["block_only"] is False
    assert record["resolved_execution_date"] == effective
    assert record["signal_date"] == calendar[11].strftime("%Y-%m-%d")
    assert policy["non_primary_from"] == {}
    assert policy["blocked_from"] == {"FALLBACK": effective}
    assert policy["counts"]["last_legal_fallback_exit_commands"] == 1
    assert policy["counts"]["right_censored_last_legal_symbols"] == 1
    assert policy["counts"]["missing_last_legal_symbols"] == 1
    assert driver._validated_execution_policy(policy) == policy


def test_non_pit_oracle_compiler_blocks_carry_in_at_first_run_session():
    driver = _load_driver()
    calendar = pd.bdate_range("2024-01-02", periods=30)
    run_dates = calendar[15:25]
    symbols = pd.Index(["CARRY"], dtype="object")
    delisted = calendar[20]

    policy = driver._compile_non_pit_oracle_execution_policy(
        calendar_dates=calendar,
        run_dates=run_dates,
        symbols=symbols,
        static_delisted_dates=pd.DataFrame(
            {"symbol": ["CARRY"], "date": [delisted]}
        ),
        legal_execution=pd.DataFrame(
            True,
            index=run_dates,
            columns=symbols,
            dtype=bool,
        ),
    )

    first_run_date = run_dates[0].strftime("%Y-%m-%d")
    record = policy["exit_by_date"][first_run_date][0]
    assert record["reason"] == "non_pit_oracle_carry_in_block"
    assert record["scheduled_execution_date"] == calendar[10].strftime(
        "%Y-%m-%d"
    )
    assert record["observed_prelead_legal_bar"] is None
    assert record["block_only"] is True
    assert policy["blocked_from"] == {"CARRY": first_run_date}
    assert policy["counts"]["carry_in_exit_commands"] == 1


def test_hgen_has_no_p13_exit_window_and_fails_closed_on_effective_date():
    driver = _load_driver()
    dates = pd.to_datetime(["2023-07-25", "2023-07-26", "2023-07-27"])
    symbols = pd.Index(["HGEN", "AAPL"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    non_primary = empty.copy()
    non_primary.loc[pd.Timestamp("2023-07-26"), "HGEN"] = 1.0

    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=non_primary,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )

    assert policy["exit_by_date"] == {}
    assert policy["non_primary_from"] == {"HGEN": "2023-07-26"}
    assert policy["counts"]["exit_commands"] == 0

    position = SimpleNamespace(quantity=1)
    account = SimpleNamespace(get_position=lambda symbol: position)
    context = SimpleNamespace(
        stock_account=account,
        portfolio=SimpleNamespace(positions={"HGEN": position}),
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2023-07-27",
        execution_policy=policy,
    )

    strategy._assert_no_hard_non_primary(context, "2023-07-25")
    with pytest.raises(driver.UsExecutionInvariantError, match="HGEN"):
        strategy._assert_no_hard_non_primary(context, "2023-07-26")

    impossible_exit = empty.copy()
    impossible_exit.loc[pd.Timestamp("2023-07-26"), "HGEN"] = 1.0
    with pytest.raises(ValueError, match="不得晚于/等于 non-primary 生效日"):
        driver._compile_execution_policy(
            calendar_dates=dates,
            symbols=symbols,
            exit_signal=impossible_exit,
            non_primary=non_primary,
            non_common=empty,
            last_legal_bar_by_symbol={
                str(symbol): dates[-1].strftime("%Y-%m-%d")
                for symbol in symbols
            },
        )


def test_non_common_compiler_uses_raw_ann_for_strict_next_official_session():
    driver = _load_driver()
    calendar_dates = pd.to_datetime(["2024-06-07", "2024-06-10", "2024-06-11"])
    symbols = pd.Index(["WEEKEND", "SESSION"], dtype="object")
    session_empty = pd.DataFrame(np.nan, index=calendar_dates, columns=symbols)
    policy_dates = pd.to_datetime(["2024-06-07", "2024-06-08", "2024-06-10", "2024-06-11"])
    non_common = pd.DataFrame(np.nan, index=policy_dates, columns=symbols)
    non_common.loc[pd.Timestamp("2024-06-08") :, "WEEKEND"] = 1.0
    non_common.loc[pd.Timestamp("2024-06-10") :, "SESSION"] = 1.0

    policy = driver._compile_execution_policy(
        calendar_dates=calendar_dates,
        symbols=symbols,
        exit_signal=session_empty,
        non_primary=session_empty,
        non_common=non_common,
        last_legal_bar_by_symbol={
            str(symbol): calendar_dates[-1].strftime("%Y-%m-%d")
            for symbol in symbols
        },
    )

    assert policy["non_common_from"] == {
        "SESSION": "2024-06-10",
        "WEEKEND": "2024-06-08",
    }
    assert policy["exit_by_date"] == {
        "2024-06-10": [{"symbol": "WEEKEND", "reason": "pit_non_common_security_exit"}],
        "2024-06-11": [{"symbol": "SESSION", "reason": "pit_non_common_security_exit"}],
    }
    assert policy["counts"]["exit_commands"] == 2
    assert not driver._active_policy_symbol(policy, "non_common_from", "WEEKEND", "2024-06-07")
    assert driver._active_policy_symbol(policy, "non_common_from", "WEEKEND", "2024-06-08")
    assert not driver._active_policy_symbol(policy, "non_common_from", "SESSION", "2024-06-09")
    assert driver._active_policy_symbol(policy, "non_common_from", "SESSION", "2024-06-10")


def test_submit_target_accepts_volume_one_and_uses_native_int_quantity(monkeypatch):
    driver = _load_driver()
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account)
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-02",
        execution_policy=_minimal_execution_policy(driver),
    )
    before_total = account.total_value

    running_total, completed = strategy._submit_target(
        context=context,
        bar_dict={"AAPL": _bar(volume=1)},
        symbol="AAPL",
        target_value=500.0,
        reason="scheduled_rebalance_target",
        today_text="2026-06-01",
        running_total=before_total,
    )

    assert completed is True
    assert order_calls == [("AAPL", 50)]
    assert type(order_calls[0][1]) is int
    assert account.get_position("AAPL").quantity == 50
    strategy._assert_running_total(context, running_total)
    assert strategy.execution_events[-1]["status"] == "filled"
    assert strategy.execution_events[-1]["requested_delta"] == 50


def test_submit_target_blocks_unrepresentable_positive_quantity_and_liquidates(
    monkeypatch,
):
    driver = _load_driver()
    price = 1e-15
    account = _FakeAccount(
        cash=1000.0,
        prices={"TINY": price},
        quantities={"TINY": 10},
    )
    context = _fake_context(account)
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-02",
        execution_policy=_minimal_execution_policy(driver, symbols=("TINY",)),
    )
    before_total = account.total_value

    running_total, completed = strategy._submit_target(
        context=context,
        bar_dict={"TINY": _bar(close=price, volume=1)},
        symbol="TINY",
        target_value=500.0,
        reason="scheduled_rebalance_target",
        today_text="2026-06-01",
        running_total=before_total,
    )

    assert completed is False
    assert strategy.quantity_domain_blocked == {"TINY": "2026-06-01"}
    assert strategy.pending_liquidations == {}
    assert order_calls == [("TINY", -10)]
    assert account.get_position("TINY").quantity == 0
    assert [event["status"] for event in strategy.execution_events] == [
        "quantity_domain_buy_blocked",
        "filled",
    ]
    assert strategy.execution_events[-1]["reason"] == "quantity_domain_blocked"
    strategy._assert_running_total(context, running_total)


def test_submit_target_rejects_illegal_bar_without_order(monkeypatch):
    driver = _load_driver()
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account)
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-02",
        execution_policy=_minimal_execution_policy(driver),
    )
    before_total = account.total_value

    running_total, completed = strategy._submit_target(
        context=context,
        bar_dict={"AAPL": _bar(volume=0)},
        symbol="AAPL",
        target_value=500.0,
        reason="scheduled_rebalance_target",
        today_text="2026-06-01",
        running_total=before_total,
    )

    assert completed is False
    assert running_total == before_total
    assert order_calls == []
    assert account.get_position("AAPL").quantity == 0
    assert strategy.execution_events[-1]["status"] == "illegal_bar"


def test_lifecycle_exit_retries_after_illegal_bar_and_clears_pending(monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-01"), "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )
    account = _FakeAccount(
        cash=100.0,
        prices={"OLD": 10.0},
        quantities={"OLD": 10},
    )
    context = _fake_context(account, now="2026-06-01")
    order_calls, universe_calls = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})

    assert strategy.pending_liquidations == {
        "OLD": "pit_primary_listing_exit"
    }
    assert strategy.exit_triggered == {"OLD"}
    assert order_calls == []
    assert strategy.execution_events[-1]["status"] == "illegal_bar"

    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=1)})

    assert strategy.pending_liquidations == {}
    assert order_calls == [("OLD", -10)]
    assert account.get_position("OLD").quantity == 0
    assert [event["status"] for event in strategy.execution_events] == [
        "illegal_bar",
        "filled",
    ]
    assert universe_calls == [("OLD",), ("OLD",)]


def test_forced_pending_sells_before_non_primary_hard_gate(monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    non_primary = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-01"), "OLD"] = 1.0
    non_primary.loc[pd.Timestamp("2026-06-03") :, "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=non_primary,
        non_common=empty,
        last_legal_bar_by_symbol={"OLD": "2026-06-03"},
    )
    account = _FakeAccount(
        cash=100.0,
        prices={"OLD": 10.0},
        quantities={"OLD": 10},
    )
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(monkeypatch, driver, account)
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-03")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=1)})

    assert order_calls == [("OLD", -10)]
    assert strategy.pending_liquidations == {}
    assert account.get_position("OLD").quantity == 0
    assert [event["status"] for event in strategy.execution_events] == [
        "illegal_bar",
        "illegal_bar",
        "filled",
    ]


def test_forced_pending_still_fails_closed_when_effective_bar_is_illegal(
    monkeypatch,
):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    non_primary = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-01"), "OLD"] = 1.0
    non_primary.loc[pd.Timestamp("2026-06-03") :, "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=non_primary,
        non_common=empty,
        last_legal_bar_by_symbol={"OLD": "2026-06-03"},
    )
    account = _FakeAccount(
        cash=100.0,
        prices={"OLD": 10.0},
        quantities={"OLD": 10},
    )
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(monkeypatch, driver, account)
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-03")
    with pytest.raises(driver.UsExecutionInvariantError, match="OLD"):
        _handle_bar_with_cash_observation(
            strategy,
            context,
            {"OLD": _bar(volume=0)},
        )

    assert order_calls == []
    assert strategy.pending_liquidations == {
        "OLD": "pit_primary_listing_exit"
    }
    assert account.get_position("OLD").quantity == 10


def test_scheduled_pending_cannot_mask_non_primary_hard_gate(monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    non_primary = empty.copy()
    non_primary.loc[pd.Timestamp("2026-06-03") :, "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=non_primary,
        non_common=empty,
        last_legal_bar_by_symbol={"OLD": "2026-06-03"},
    )
    account = _FakeAccount(cash=1000.0, prices={"OLD": 10.0})
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(monkeypatch, driver, account)
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[
            (pd.Timestamp("2026-06-01"), ["OLD"]),
            (pd.Timestamp("2026-06-02"), []),
        ],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=1)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    bought_quantity = account.get_position("OLD").quantity
    assert bought_quantity > 0
    assert strategy.pending_liquidations == {
        "OLD": "scheduled_rebalance_remove"
    }

    context.now = pd.Timestamp("2026-06-03")
    with pytest.raises(driver.UsExecutionInvariantError, match="OLD"):
        _handle_bar_with_cash_observation(
            strategy,
            context,
            {"OLD": _bar(volume=1)},
        )

    assert order_calls == [("OLD", bought_quantity)]
    assert account.get_position("OLD").quantity == bought_quantity
    assert strategy.pending_liquidations == {
        "OLD": "scheduled_rebalance_remove"
    }


def test_lifecycle_pending_liquidation_cannot_be_cancelled_by_reselection(
    monkeypatch,
):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-01"), "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )
    account = _FakeAccount(
        cash=100.0,
        prices={"OLD": 10.0},
        quantities={"OLD": 10},
    )
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[(pd.Timestamp("2026-06-02"), ["OLD"])],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=0)})

    assert strategy.pending_liquidations == {
        "OLD": "pit_primary_listing_exit"
    }
    assert strategy.exit_triggered == {"OLD"}
    assert order_calls == []
    assert not any(
        event["status"] == "pending_liquidation_cancelled_reselected"
        for event in strategy.execution_events
    )


def test_terminal_scheduled_remove_illegal_bar_fails_with_pending_liquidation(
    monkeypatch,
):
    driver = _load_driver()
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[
            (pd.Timestamp("2026-06-01"), ["AAPL"]),
            (pd.Timestamp("2026-06-02"), []),
        ],
        target_gross=1.0,
        end_date="2026-06-02",
        execution_policy=_minimal_execution_policy(driver),
    )

    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})
    assert account.get_position("AAPL").quantity > 0
    context.now = pd.Timestamp("2026-06-02")
    with pytest.raises(
        driver.UsExecutionInvariantError,
        match="未完成清仓",
    ):
        _handle_bar_with_cash_observation(
            strategy,
            context,
            {"AAPL": _bar(volume=0)},
        )

    assert strategy.pending_liquidations == {
        "AAPL": "scheduled_rebalance_remove"
    }
    assert len(order_calls) == 1
    assert order_calls[0][1] > 0


def test_scheduled_pending_liquidation_is_cancelled_when_formally_reselected(
    monkeypatch,
):
    driver = _load_driver()
    dates = pd.to_datetime(
        ["2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04"]
    )
    symbols = pd.Index(["AAPL"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account, now="2026-06-01")
    _, _ = _install_fake_rqalpha_apis(monkeypatch, driver, account)
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[
            (pd.Timestamp("2026-06-01"), ["AAPL"]),
            (pd.Timestamp("2026-06-02"), []),
            (pd.Timestamp("2026-06-03"), ["AAPL"]),
        ],
        target_gross=1.0,
        end_date="2026-06-04",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=0)})
    assert strategy.pending_liquidations == {
        "AAPL": "scheduled_rebalance_remove"
    }
    context.now = pd.Timestamp("2026-06-03")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})

    assert strategy.pending_liquidations == {}
    cancellations = [
        event
        for event in strategy.execution_events
        if event["status"] == "pending_liquidation_cancelled_reselected"
    ]
    assert [event["symbol"] for event in cancellations] == ["AAPL"]


def test_scheduled_pending_reselection_requires_a_legal_bar(monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["AAPL"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={"AAPL": "2026-06-01"},
    )
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(monkeypatch, driver, account)
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[
            (pd.Timestamp("2026-06-01"), ["AAPL"]),
            (pd.Timestamp("2026-06-02"), []),
            (pd.Timestamp("2026-06-03"), ["AAPL"]),
        ],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-03")
    with pytest.raises(driver.UsExecutionInvariantError, match="未完成清仓"):
        _handle_bar_with_cash_observation(
            strategy,
            context,
            {"AAPL": _bar(volume=0)},
        )

    assert strategy.pending_liquidations == {
        "AAPL": "scheduled_rebalance_remove"
    }
    assert len(order_calls) == 1
    assert not any(
        event["status"] == "pending_liquidation_cancelled_reselected"
        for event in strategy.execution_events
    )


def test_reselected_pending_cancels_on_later_legal_bar_without_stale_sell(
    monkeypatch,
):
    driver = _load_driver()
    dates = pd.to_datetime(
        ["2026-06-01", "2026-06-02", "2026-06-03", "2026-06-04"]
    )
    symbols = pd.Index(["AAPL"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={"AAPL": "2026-06-04"},
    )
    account = _FakeAccount(cash=1000.0, prices={"AAPL": 10.0})
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[
            (pd.Timestamp("2026-06-01"), ["AAPL"]),
            (pd.Timestamp("2026-06-02"), []),
            (pd.Timestamp("2026-06-03"), ["AAPL"]),
        ],
        target_gross=1.0,
        end_date="2026-06-04",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})
    bought_quantity = account.get_position("AAPL").quantity
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=0)})
    context.now = pd.Timestamp("2026-06-03")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=0)})
    assert strategy.pending_liquidations == {
        "AAPL": "scheduled_rebalance_remove"
    }

    context.now = pd.Timestamp("2026-06-04")
    _handle_bar_with_cash_observation(strategy, context, {"AAPL": _bar(volume=1)})

    assert strategy.pending_liquidations == {}
    assert account.get_position("AAPL").quantity == bought_quantity
    assert len(order_calls) == 1
    assert order_calls[0][1] > 0
    assert strategy.execution_events[-1]["status"] == (
        "pending_liquidation_cancelled_reselected"
    )


def test_exit_signal_without_position_permanently_blocks_next_day_reentry(
    monkeypatch,
):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    symbols = pd.Index(["OLD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    exit_signal = empty.copy()
    exit_signal.loc[pd.Timestamp("2026-06-01"), "OLD"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=exit_signal,
        non_primary=empty,
        non_common=empty,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )
    account = _FakeAccount(cash=1000.0, prices={"OLD": 10.0})
    context = _fake_context(account, now="2026-06-01")
    order_calls, _ = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[(pd.Timestamp("2026-06-02"), ["OLD"])],
        target_gross=1.0,
        end_date="2026-06-03",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=1)})
    assert strategy.exit_triggered == {"OLD"}
    assert strategy.pending_liquidations == {}
    context.now = pd.Timestamp("2026-06-02")
    _handle_bar_with_cash_observation(strategy, context, {"OLD": _bar(volume=1)})

    assert order_calls == []
    assert account.get_position("OLD").quantity == 0
    blocked = [
        event
        for event in strategy.execution_events
        if event["symbol"] == "OLD" and event["status"] == "buy_blocked"
    ]
    assert len(blocked) == 1


def test_reentry_block_does_not_queue_or_reallocate_member_weight(monkeypatch):
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02"])
    symbols = pd.Index(["BLOCK", "GOOD"], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=symbols)
    non_common = empty.copy()
    non_common.loc[pd.Timestamp("2026-06-01"), "BLOCK"] = 1.0
    policy = driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=symbols,
        exit_signal=empty,
        non_primary=empty,
        non_common=non_common,
        last_legal_bar_by_symbol={
            str(symbol): dates[-1].strftime("%Y-%m-%d") for symbol in symbols
        },
    )
    account = _FakeAccount(
        cash=1000.0,
        prices={"BLOCK": 10.0, "GOOD": 10.0},
    )
    context = _fake_context(account, now="2026-06-01")
    order_calls, universe_calls = _install_fake_rqalpha_apis(
        monkeypatch,
        driver,
        account,
    )
    strategy = driver.UsFactorGroupPortfolio(
        schedule=[(pd.Timestamp("2026-06-01"), ["BLOCK", "GOOD"])],
        target_gross=1.0,
        end_date="2026-06-02",
        execution_policy=policy,
    )

    _handle_bar_with_cash_observation(
        strategy,
        context,
        {
            "BLOCK": _bar(volume=1),
            "GOOD": _bar(volume=1),
        },
    )

    assert strategy.pending_liquidations == {}
    assert order_calls == [("GOOD", 50)]
    assert account.get_position("BLOCK").quantity == 0
    assert account.get_position("GOOD").quantity == 50
    assert universe_calls == [("BLOCK", "GOOD")]
    blocked = [event for event in strategy.execution_events if event["symbol"] == "BLOCK"]
    assert len(blocked) == 1
    assert blocked[0]["reason"] == "oracle_reentry_gate"
    assert blocked[0]["status"] == "buy_blocked"
    good = [event for event in strategy.execution_events if event["symbol"] == "GOOD"]
    assert len(good) == 1
    assert good[0]["target_value"] == 500.0


def test_benchmark_cross_gate_requires_shared_group_and_benchmark_independent_outputs():
    driver = _load_driver()
    content = {name: f"sha-{name}" for name in driver.BENCHMARK_INDEPENDENT_PARQUETS}
    base = {
        "task_markers": {"group_0": {"spec_sha256": "a", "nav_sha256": "b"}},
        "artifact_content_sha256": content,
    }
    branches = {
        "nasdaq_composite": dict(base),
        "soxx_proxy": {
            "task_markers": dict(base["task_markers"]),
            "artifact_content_sha256": dict(content),
        },
    }
    gate = driver._validate_benchmark_branches("monthly", branches)
    assert gate["status"] == "PASS"
    assert gate["benchmark_slugs"] == ["nasdaq_composite", "soxx_proxy"]

    drifted = {
        **branches,
        "soxx_proxy": {
            **branches["soxx_proxy"],
            "artifact_content_sha256": {
                **content,
                "group_nav.parquet": "drift",
            },
        },
    }
    with pytest.raises(RuntimeError, match="benchmark 无关产物漂移"):
        driver._validate_benchmark_branches("monthly", drifted)


def test_benchmark_nav_gate_binds_output_to_selected_matrix_column():
    driver = _load_driver()
    dates = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    benchmark_close = pd.Series([100.0, 102.0, 101.0], index=dates)
    benchmark_nav = benchmark_close / benchmark_close.iloc[0]
    long = pd.Series([1.0, 1.01, 1.03], index=dates)
    frame = pd.DataFrame(
        {
            "long_nav": long,
            "benchmark_nav": benchmark_nav,
            "long_relative_nav": long / benchmark_nav,
        }
    )

    driver._validate_benchmark_nav(
        frame,
        benchmark_close,
        benchmark_symbol="^IXIC",
    )

    drifted = frame.copy()
    drifted.loc[dates[-1], "benchmark_nav"] += 0.01
    with pytest.raises(RuntimeError, match="benchmark_nav"):
        driver._validate_benchmark_nav(
            drifted,
            benchmark_close,
            benchmark_symbol="^IXIC",
        )

    missing_close = benchmark_close.drop(dates[1])
    with pytest.raises(RuntimeError, match="含缺值"):
        driver._validate_benchmark_nav(
            frame,
            missing_close,
            benchmark_symbol="^IXIC",
        )


def test_project_runtime_patches_and_restores_group_symbols():
    driver = _load_driver()
    import quant_core.factor.rqalpha_group_backtest as group_module

    original_validator = group_module._is_valid_stock
    original_to_obid = group_module.to_obid
    original_run_single = group_module._run_single
    with driver._patched_us_group_runtime(pd.Index(["AAPL", "BRK.B"])):
        assert group_module._is_valid_stock("AAPL") is True
        assert group_module._is_valid_stock("BRK.B") is True
        assert group_module._is_valid_stock("MSFT") is False
        assert group_module.to_obid("BRK.B") == "BRK.B"
        assert group_module._run_single is driver._run_single_with_marker

    assert group_module._is_valid_stock is original_validator
    assert group_module.to_obid is original_to_obid
    assert group_module._run_single is original_run_single


def test_project_runtime_patches_and_restores_us_analysis_calendar():
    driver = _load_driver()
    import quant_core.factor.backtest as backtest_module

    original = backtest_module._standard_calendar_index
    calendar = pd.to_datetime(["2026-06-01", "2026-06-02", "2026-06-03"])
    with driver._patched_us_analysis_calendar(calendar):
        selected = backtest_module._standard_calendar_index(
            ["fmp_us_acs_eod_1d_close"],
            start="2026-06-02",
            end="2026-06-03",
        )
        assert selected.tolist() == calendar[1:].tolist()

    assert backtest_module._standard_calendar_index is original
