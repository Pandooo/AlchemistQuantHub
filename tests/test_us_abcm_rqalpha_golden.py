from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def _write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    )


def _daily_frame(
    dates: pd.DatetimeIndex,
    *,
    symbol: str,
    value: float | tuple[float, ...],
) -> pd.DataFrame:
    index = pd.MultiIndex.from_arrays(
        [dates, dates],
        names=["ann_date", "biz_date"],
    )
    if isinstance(value, tuple):
        if len(value) != len(dates):
            raise ValueError("fixture value length must match dates")
        values = np.asarray(value, dtype=np.float64).reshape(-1, 1)
    else:
        values = np.full((len(dates), 1), value, dtype=np.float64)
    return pd.DataFrame(
        values,
        index=index,
        columns=pd.Index([symbol], name="symbol"),
    )


def _write_matrix_fixture(
    case_root: Path,
    *,
    driver: Any,
    dates: pd.DatetimeIndex,
    symbol: str,
    volumes: tuple[float, ...] | None = None,
    prices: tuple[float, ...] | None = None,
    with_dividend: bool = False,
) -> tuple[Path, pd.DataFrame, str]:
    from quant_core.matrix import MatrixAdapter, store

    frames = {
        str(driver.FMP_STOCK_FIELDS[field]): _daily_frame(
            dates,
            symbol=symbol,
            value=(volumes or tuple(1.0 for _ in dates))
            if field == "volume"
            else (prices or tuple(0.01 for _ in dates)),
        )
        for field in ("open", "high", "low", "close", "volume")
    }
    frames[driver.FMP_CALENDAR] = _daily_frame(
        dates,
        symbol="us",
        value=1.0,
    )
    dividend_events = pd.DataFrame(
        {
            "order_book_id": [symbol if with_dividend else "OUTSIDE"],
            "announcement_date": [dates[0]],
            "ex_dividend_date": [dates[1]],
            "book_closure_date": [dates[0]],
            "payable_date": [dates[-1]],
            "dividend_cash_before_tax": [0.002 if with_dividend else 0.001],
            "round_lot": pd.Series([1], dtype="int64"),
        }
    )
    frames[driver.FMP_DIVIDEND_EVENT] = dividend_events

    matrix_root = case_root / "matrix"
    matrix_root.mkdir(parents=True, exist_ok=True)
    for name, frame in frames.items():
        store.write_full(
            store.matrix_dir(matrix_root, name),
            frame,
            snapshot_day=dates[-1],
        )

    adapter = MatrixAdapter(matrix_root)
    try:
        calendar = adapter.get_matrix(driver.FMP_CALENDAR, warn_stale=False)
        normalized_events = driver._validated_dividend_events(
            adapter.get_matrix(driver.FMP_DIVIDEND_EVENT, warn_stale=False),
            calendar_dates=pd.DatetimeIndex(calendar.index),
        )
    finally:
        adapter.close()
    storage_sha256 = driver._sha256_storage_path(
        store.matrix_dir(matrix_root, driver.FMP_DIVIDEND_EVENT)
    )
    return matrix_root, normalized_events, storage_sha256


def _execution_policy(
    *,
    driver: Any,
    dates: pd.DatetimeIndex,
    symbol: str,
    exit_date: str | None,
    non_primary_date: str,
) -> dict[str, Any]:
    columns = pd.Index([symbol], dtype="object")
    empty = pd.DataFrame(np.nan, index=dates, columns=columns)
    exit_signal = empty.copy()
    non_primary = empty.copy()
    if exit_date is not None:
        exit_signal.loc[pd.Timestamp(exit_date), symbol] = 1.0
    non_primary.loc[pd.Timestamp(non_primary_date) :, symbol] = 1.0
    return driver._compile_execution_policy(
        calendar_dates=dates,
        symbols=columns,
        exit_signal=exit_signal,
        non_primary=non_primary,
        non_common=empty,
        last_legal_bar_by_symbol={
            symbol: dates[-1].strftime("%Y-%m-%d")
        },
    )


def _run_worker(case: str, case_root: Path) -> dict[str, Any]:
    from factor.panyue.us_abcm_research.cloud_deploy import (
        run_r2_backtest as driver,
    )
    from quant_core.factor.rqalpha_group_backtest import _RunSpec

    symbol = "PENNY"
    date_values = ["2024-01-02", "2024-01-03", "2024-01-04"]
    if case == "dividend_cash":
        date_values.append("2024-01-05")
    dates = pd.DatetimeIndex(pd.to_datetime(date_values), name="date")
    volumes: tuple[float, ...] | None = None
    prices: tuple[float, ...] | None = None
    with_dividend = False
    if case == "positive":
        policy = _execution_policy(
            driver=driver,
            dates=dates,
            symbol=symbol,
            exit_date="2024-01-03",
            non_primary_date="2024-01-04",
        )
    elif case == "pending_until_non_primary":
        policy = _execution_policy(
            driver=driver,
            dates=dates,
            symbol=symbol,
            exit_date="2024-01-03",
            non_primary_date="2024-01-04",
        )
        volumes = (1.0, 0.0, 1.0)
    elif case == "non_primary_without_exit":
        policy = _execution_policy(
            driver=driver,
            dates=dates,
            symbol=symbol,
            exit_date=None,
            non_primary_date="2024-01-03",
        )
    elif case == "dividend_cash":
        policy = _execution_policy(
            driver=driver,
            dates=dates,
            symbol=symbol,
            exit_date="2024-01-05",
            non_primary_date="2024-01-08",
        )
        prices = (0.01, 0.008, 0.008, 0.008)
        with_dividend = True
    else:
        raise ValueError(f"unknown golden case: {case}")

    policy_path = case_root / "execution_policy.json"
    _write_json(policy_path, policy)
    os.environ["US_ABCM_EXECUTION_POLICY_PATH"] = str(policy_path)
    os.environ["US_ABCM_EXECUTION_POLICY_SHA256"] = policy["identity_sha256"]
    matrix_root, dividend_events, dividend_storage_sha256 = _write_matrix_fixture(
        case_root,
        driver=driver,
        dates=dates,
        symbol=symbol,
        volumes=volumes,
        prices=prices,
        with_dividend=with_dividend,
    )
    consumer_events = dividend_events.loc[
        dividend_events["order_book_id"].eq(symbol)
        & dividend_events["ex_dividend_date"].between(dates[0], dates[-1])
    ].copy()
    os.environ["US_ABCM_DIVIDEND_MATRIX_SHA256"] = dividend_storage_sha256
    os.environ["US_ABCM_DIVIDEND_CONSUMER_SHA256"] = (
        driver._dividend_events_sha256(consumer_events)
    )
    os.environ["US_ABCM_DIVIDEND_CONSUMER_ROWS"] = str(len(consumer_events))
    spec = _RunSpec(
        label=case,
        schedule=[("2024-01-02", [symbol])],
        start_date="2024-01-02",
        end_date=dates[-1].strftime("%Y-%m-%d"),
        universe=[symbol],
        matrix_root=matrix_root,
        matrix_preload=None,
        target_gross=1.0,
        use_running_total_optimization=False,
    )

    driver._init_us_worker()
    if case == "non_primary_without_exit":
        try:
            driver._run_us_single(spec)
        except driver.UsExecutionInvariantError as exc:
            return {
                "case": case,
                "status": "EXPECTED_FAILURE",
                "error_type": type(exc).__name__,
                "error": str(exc),
                "policy_exit_commands": policy["counts"]["exit_commands"],
                "non_primary_from": policy["non_primary_from"][symbol],
            }
        raise AssertionError("non-primary 生效日仍持仓却未触发执行硬门")

    label, nav = driver._run_us_single(spec)
    artifacts = driver._LAST_US_RUN_ARTIFACTS
    assert label == case
    assert nav is not None and not nav.empty
    assert isinstance(artifacts, dict)
    events = artifacts["execution_events"]
    buys = events.loc[
        events["reason"].eq("scheduled_rebalance_target") & pd.to_numeric(events["filled_delta"], errors="raise").gt(0)
    ]
    exits = events.loc[
        events["reason"].eq("pit_primary_listing_exit") & pd.to_numeric(events["filled_delta"], errors="raise").lt(0)
    ]
    assert len(buys) == 1
    assert len(exits) == 1
    buy = buys.iloc[0]
    exit_event = exits.iloc[0]
    buy_quantity = int(buy["filled_delta"])
    assert buy_quantity > 1_000_000_000
    assert int(buy["requested_delta"]) == buy_quantity
    assert int(exit_event["filled_delta"]) == -buy_quantity
    assert int(exit_event["position_after"]) == 0
    assert str(buy["date"]) == "2024-01-02"
    expected_exit_date = (
        "2024-01-04" if case == "pending_until_non_primary" else "2024-01-03"
    )
    if case == "dividend_cash":
        expected_exit_date = "2024-01-05"
    assert str(exit_event["date"]) == expected_exit_date
    assert np.isclose(float(buy["execution_price"]), 0.01)
    expected_exit_price = prices[-1] if prices is not None else 0.01
    assert np.isclose(float(exit_event["execution_price"]), expected_exit_price)

    audit = artifacts["execution_audit"]
    assert audit["status"] == "PASS"
    assert audit["pending_liquidations"] == {}
    assert audit["exit_triggered"] == [symbol]
    assert audit["minimum_trade_volume"] == 1
    assert audit["sys_accounts"]["cash_return_by_stock_delisted"] is False
    assert audit["trade_event_audit"]["status"] == "PASS"
    assert audit["trade_event_audit"]["event_order_ids"] == audit[
        "trade_event_audit"
    ]["trade_order_ids"]
    position_audit = artifacts["position_lifecycle_audit"]
    assert position_audit["status"] == "PASS"
    assert position_audit["failure_reasons"] == []
    assert position_audit["terminal_holdings_from_trades"] == {}
    assert position_audit["terminal_holdings_from_positions"] == {}
    assert position_audit["post_exit_buys"] == []
    assert position_audit["post_block_buys"] == []
    assert position_audit["terminal_untradeable_holdings"] == {}
    assert position_audit["gates"]["terminal_last_legal_bar_to_expected_end"] == (
        "PASS"
    )
    result = {
        "case": case,
        "status": "PASS",
        "label": label,
        "fixture": {
            "close": 0.01,
            "close_by_date": list(prices) if prices is not None else None,
            "volume": 1,
            "volume_by_date": list(volumes) if volumes is not None else None,
        },
        "buy": {
            "date": str(buy["date"]),
            "filled_delta": buy_quantity,
            "position_after": int(buy["position_after"]),
        },
        "pit_exit": {
            "date": str(exit_event["date"]),
            "filled_delta": int(exit_event["filled_delta"]),
            "position_after": int(exit_event["position_after"]),
        },
        "audit": {
            "pending_liquidations": audit["pending_liquidations"],
            "minimum_trade_volume": audit["minimum_trade_volume"],
            "cash_return_by_stock_delisted": audit["sys_accounts"]["cash_return_by_stock_delisted"],
            "integer_trade_quantity_gate": audit["integer_trade_quantity_gate"],
            "position_lifecycle_gate": position_audit["status"],
        },
    }
    if case == "dividend_cash":
        consumed = artifacts["consumed_dividend_events"]
        receivables = artifacts["dividend_receivables"]
        portfolio = artifacts["portfolio"]
        trades = artifacts["trades"]
        dividend_audit = artifacts["dividend_audit"]
        expected_cash = float(buy_quantity) * 0.002

        assert len(consumed) == 1
        event = consumed.iloc[0]
        assert pd.Timestamp(event["book_closure_date"]) == pd.Timestamp(
            "2024-01-02"
        )
        assert pd.Timestamp(event["ex_dividend_date"]) == pd.Timestamp(
            "2024-01-03"
        )
        assert pd.Timestamp(event["payable_date"]) == pd.Timestamp("2024-01-05")
        assert int(event["entitlement_shares"]) == buy_quantity
        assert np.isclose(float(event["expected_cash"]), expected_cash)

        receivable_dates = pd.to_datetime(receivables["date"]).dt.strftime(
            "%Y-%m-%d"
        ).tolist()
        assert receivable_dates == ["2024-01-03", "2024-01-04"]
        assert np.allclose(
            receivables["observed_receivable"].to_numpy(dtype=float),
            expected_cash,
        )
        portfolio.index = pd.DatetimeIndex(pd.to_datetime(portfolio.index))
        for date in ("2024-01-03", "2024-01-04"):
            row = portfolio.loc[pd.Timestamp(date)]
            assert np.isclose(
                float(row["observed_dividend_receivable"]), expected_cash
            )
            assert np.isclose(
                float(row["position_equity_minus_market_value"]), expected_cash
            )
        payable_row = portfolio.loc[pd.Timestamp("2024-01-05")]
        assert np.isclose(
            float(payable_row["observed_overnight_cash_change"]), expected_cash
        )
        assert float(payable_row["observed_dividend_receivable"]) == 0.0
        assert np.isclose(
            float(portfolio.loc[pd.Timestamp("2024-01-02"), "total_value"]),
            float(portfolio.loc[pd.Timestamp("2024-01-03"), "total_value"]),
            atol=1e-4,
        )

        assert len(trades) == 2
        assert trades["order_id"].notna().all()
        assert trades["side"].astype(str).eq("BUY").sum() == 1
        assert audit["dividend_reinvestment"] is False
        assert audit["split_event"] == "off"
        assert dividend_audit["status"] == "PASS"
        assert dividend_audit["failure_reasons"] == []
        assert dividend_audit["entitled_event_rows"] == 1
        assert dividend_audit["entitlement_shares_total"] == buy_quantity
        assert np.isclose(dividend_audit["expected_cash_total"], expected_cash)
        assert np.isclose(
            dividend_audit["observed_paid_cash_total"], expected_cash
        )
        assert dividend_audit["receivable_mismatch_count"] == 0
        assert dividend_audit["terminal_observed_receivable"] == 0.0
        assert dividend_audit["gates"]["dividend_reinvestment"] == "OFF"
        assert dividend_audit["gates"]["split_event"] == "OFF"
        result["dividend"] = {
            "book_date": "2024-01-02",
            "ex_date": "2024-01-03",
            "pay_date": "2024-01-05",
            "cash_per_share": 0.002,
            "entitlement_shares": buy_quantity,
            "expected_cash": expected_cash,
            "receivable_dates": receivable_dates,
            "observed_paid_cash": float(
                dividend_audit["observed_paid_cash_total"]
            ),
            "trade_rows": int(len(trades)),
            "dividend_reinvestment": audit["dividend_reinvestment"],
            "split_event": audit["split_event"],
            "audit_status": dividend_audit["status"],
        }
    return result


def _worker_entry(case: str, case_root: Path, marker_path: Path) -> None:
    try:
        result = _run_worker(case, case_root)
    except BaseException as exc:
        _write_json(
            marker_path,
            {
                "case": case,
                "status": "UNEXPECTED_FAILURE",
                "error_type": type(exc).__name__,
                "error": str(exc),
            },
        )
        raise
    _write_json(marker_path, result)


def _invoke_isolated_case(tmp_path: Path, case: str) -> dict[str, Any]:
    case_root = tmp_path / case
    marker_path = case_root / "result.json"
    environment = os.environ.copy()
    existing_pythonpath = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = str(ROOT) if not existing_pythonpath else f"{ROOT}{os.pathsep}{existing_pythonpath}"
    completed = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--rqalpha-golden-worker",
            case,
            str(case_root),
            str(marker_path),
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, (
        f"isolated RQAlpha case {case!r} failed\n"
        f"stdout:\n{completed.stdout}\n"
        f"stderr:\n{completed.stderr}\n"
        f"marker:\n{marker_path.read_text(encoding='utf-8') if marker_path.exists() else '<missing>'}"
    )
    assert marker_path.is_file()
    return json.loads(marker_path.read_text(encoding="utf-8"))


def test_real_rqalpha_penny_volume_one_and_pit_next_session_exit(tmp_path: Path) -> None:
    marker = _invoke_isolated_case(tmp_path, "positive")

    assert marker["status"] == "PASS"
    assert marker["fixture"] == {
        "close": 0.01,
        "close_by_date": None,
        "volume": 1,
        "volume_by_date": None,
    }
    assert marker["buy"]["filled_delta"] > 1_000_000_000
    assert marker["buy"]["date"] == "2024-01-02"
    assert marker["pit_exit"] == {
        "date": "2024-01-03",
        "filled_delta": -marker["buy"]["filled_delta"],
        "position_after": 0,
    }
    assert marker["audit"] == {
        "pending_liquidations": {},
        "minimum_trade_volume": 1,
        "cash_return_by_stock_delisted": False,
        "integer_trade_quantity_gate": "PASS",
        "position_lifecycle_gate": "PASS",
    }


def test_real_rqalpha_forced_pending_sells_on_non_primary_effective_day(
    tmp_path: Path,
) -> None:
    marker = _invoke_isolated_case(tmp_path, "pending_until_non_primary")

    assert marker["status"] == "PASS"
    assert marker["fixture"]["volume_by_date"] == [1.0, 0.0, 1.0]
    assert marker["pit_exit"] == {
        "date": "2024-01-04",
        "filled_delta": -marker["buy"]["filled_delta"],
        "position_after": 0,
    }
    assert marker["audit"]["pending_liquidations"] == {}
    assert marker["audit"]["cash_return_by_stock_delisted"] is False
    assert marker["audit"]["position_lifecycle_gate"] == "PASS"


def test_real_rqalpha_non_primary_without_exit_fails_closed(tmp_path: Path) -> None:
    marker = _invoke_isolated_case(tmp_path, "non_primary_without_exit")

    assert marker["status"] == "EXPECTED_FAILURE"
    assert marker["error_type"] == "UsExecutionInvariantError"
    assert marker["policy_exit_commands"] == 0
    assert marker["non_primary_from"] == "2024-01-03"
    assert "non-primary" in marker["error"]
    assert "PENNY" in marker["error"]


def test_real_rqalpha_cash_dividend_crosses_book_ex_and_pay_dates(
    tmp_path: Path,
) -> None:
    marker = _invoke_isolated_case(tmp_path, "dividend_cash")

    assert marker["status"] == "PASS"
    assert marker["fixture"]["close_by_date"] == [0.01, 0.008, 0.008, 0.008]
    assert marker["pit_exit"]["date"] == "2024-01-05"
    dividend = marker["dividend"]
    assert dividend["book_date"] == "2024-01-02"
    assert dividend["ex_date"] == "2024-01-03"
    assert dividend["pay_date"] == "2024-01-05"
    assert dividend["entitlement_shares"] == marker["buy"]["filled_delta"]
    assert np.isclose(
        dividend["expected_cash"],
        dividend["entitlement_shares"] * dividend["cash_per_share"],
    )
    assert np.isclose(dividend["observed_paid_cash"], dividend["expected_cash"])
    assert dividend["receivable_dates"] == ["2024-01-03", "2024-01-04"]
    assert dividend["trade_rows"] == 2
    assert dividend["dividend_reinvestment"] is False
    assert dividend["split_event"] == "off"
    assert dividend["audit_status"] == "PASS"


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "--rqalpha-golden-worker":
        raise SystemExit("expected isolated RQAlpha golden worker invocation")
    _worker_entry(
        sys.argv[2],
        Path(sys.argv[3]),
        Path(sys.argv[4]),
    )
