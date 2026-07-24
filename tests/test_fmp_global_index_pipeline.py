"""FMP 全球指数目录与 benchmark EOD raw 管线契约回归。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from data.pipeline.sources.fmp.fetcher import (
    EOD_NUMERIC_COLUMNS,
    FmpFetcher,
    _symbol_set_sha256,
)
from data.pipeline.sources.fmp.pipeline import FmpPipeline
from data.pipeline.sources.fmp.storage import FmpStorage


def _global_config(*, end_date: str = "2026-07-15") -> dict[str, Any]:
    return {
        "source_name": "fmp",
        "cache_root": "fmp",
        "defaults": {
            "start_year": 2005,
            "date_col": "date",
            "dedup_keys": ["symbol", "date"],
        },
        "update": {"overlap_days": 5},
        "datasets": {
            "global_index_info": {
                "mode": "asset_list_snapshot",
                "endpoint": "index-list",
                "dedup_keys": ["symbol"],
                "storage_filename": "snapshot.parquet",
                "asset_type": "index",
            },
            "global_benchmark_eod": {
                "mode": "symbol_eod",
                "endpoint": "historical-price-eod/full",
                "depends_on": ["global_index_info"],
                "universe_dataset": "global_index_info",
                "universe_filename": "snapshot.parquet",
                "explicit_universe": [
                    {
                        "symbol": "SOXX",
                        "asset_type": "etf_proxy",
                        "benchmark_role": "phlx_semiconductor_proxy",
                    }
                ],
                "required_symbols": ["^IXIC", "SOXX"],
                "required_raw_fields": list(EOD_NUMERIC_COLUMNS),
                "required_finite_fields": ["close"],
                "start_date": "2010-01-01",
                "end_date": end_date,
                "date_col": "date",
                "dedup_keys": ["symbol", "date"],
                "symbol_window_years": 12,
                "symbol_workers": 1,
                "sleep": 0,
                "per_symbol_incremental": True,
                "emit_fetch_manifest": True,
                "progress_contract": True,
                "manifest_full_stats": True,
                "allow_empty_symbols": True,
                "require_complete_universe": True,
                "required_start_date": "2010-01-01",
                "required_start_tolerance_days": 10,
                "required_end_tolerance_days": 10,
            },
        },
    }


def test_asset_list_snapshot_is_strict_sorted_and_audited(monkeypatch: pytest.MonkeyPatch):
    def fake_request(endpoint: str, _params: dict[str, Any], **_kwargs: Any):
        assert endpoint == "index-list"
        return [
            {"symbol": "^gspc", "name": "S&P 500"},
            {"symbol": "^ixic", "name": "NASDAQ Composite"},
        ]

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    result = list(
        FmpFetcher().fetch(
            "global_index_info",
            _global_config()["datasets"]["global_index_info"],
        )
    )

    assert len(result) == 1
    assert result[0].df["symbol"].tolist() == ["^GSPC", "^IXIC"]
    assert set(result[0].df["asset_type"]) == {"index"}
    metadata = result[0].metadata["sidecars"]["snapshot_meta.json"]
    assert metadata["rows"] == 2
    assert metadata["symbolSha256"] == _symbol_set_sha256(["^GSPC", "^IXIC"])


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        [{"name": "missing symbol"}],
        [{"symbol": "^IXIC"}, {"symbol": "^ixic"}],
        [{"symbol": "^IXIC"}, "bad row"],
    ],
)
def test_asset_list_snapshot_rejects_invalid_catalog(
    monkeypatch: pytest.MonkeyPatch,
    payload: object,
):
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: payload,
    )
    with pytest.raises((RuntimeError, ValueError)):
        list(
            FmpFetcher().fetch(
                "global_index_info",
                _global_config()["datasets"]["global_index_info"],
            )
        )


def test_global_universe_is_catalog_union_explicit_proxy(tmp_path: Path):
    info_dir = tmp_path / "global_index_info"
    info_dir.mkdir(parents=True)
    pd.DataFrame({"symbol": ["^IXIC", "^GSPC"]}).to_parquet(
        info_dir / "snapshot.parquet",
        index=False,
    )
    fetcher = FmpFetcher(tmp_path)

    symbols = fetcher._load_universe(
        _global_config()["datasets"]["global_benchmark_eod"]
    )

    assert symbols == ["SOXX", "^GSPC", "^IXIC"]
    assert _symbol_set_sha256(symbols) == _symbol_set_sha256(reversed(symbols))


def test_eod_rejects_provider_symbol_mismatch(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.fetcher.request",
        lambda *_args, **_kwargs: [
            {"symbol": "^GSPC", "date": "2026-07-10", "close": 1.0}
        ],
    )
    with pytest.raises(RuntimeError, match="symbol 不匹配"):
        FmpFetcher()._fetch_one_eod(
            "^IXIC",
            "2026-07-01",
            "2026-07-15",
            12,
        )


@pytest.mark.parametrize("missing_field", EOD_NUMERIC_COLUMNS)
def test_eod_rejects_each_missing_required_raw_field(
    monkeypatch: pytest.MonkeyPatch,
    missing_field: str,
):
    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        rows = _eod_rows_for_window(
            str(params["symbol"]),
            str(params["from"]),
            str(params["to"]),
        )
        for row in rows:
            row.pop(missing_field)
        return rows

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    with pytest.raises(RuntimeError, match=missing_field):
        FmpFetcher()._fetch_one_eod(
            "^IXIC",
            "2026-07-01",
            "2026-07-15",
            12,
            required_fields=EOD_NUMERIC_COLUMNS,
        )


def test_eod_preserves_extra_provider_fields(monkeypatch: pytest.MonkeyPatch):
    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        rows = _eod_rows_for_window(
            str(params["symbol"]),
            str(params["from"]),
            str(params["to"]),
        )
        for row in rows:
            row["providerExtension"] = "kept"
        return rows

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    frame = FmpFetcher()._fetch_one_eod(
        "^IXIC",
        "2026-07-01",
        "2026-07-15",
        12,
        required_fields=EOD_NUMERIC_COLUMNS,
    )

    assert frame["providerExtension"].tolist() == ["kept"]


def test_update_order_respects_dependency_and_rejects_cycle():
    pipeline = FmpPipeline(config=_global_config())
    order = pipeline._dataset_update_order()
    assert order.index("global_index_info") < order.index("global_benchmark_eod")

    cyclic = _global_config()
    cyclic["datasets"]["global_index_info"]["depends_on"] = [
        "global_benchmark_eod"
    ]
    with pytest.raises(ValueError, match="存在环"):
        FmpPipeline(config=cyclic)._dataset_update_order()


def test_asset_list_update_is_forced_replace(monkeypatch: pytest.MonkeyPatch):
    pipeline = FmpPipeline(config=_global_config())
    calls: list[dict[str, Any]] = []

    def fake_run_dataset(_name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"dataset": "global_index_info", "rows": 2, "errors": 0}

    monkeypatch.setattr(pipeline, "run_dataset", fake_run_dataset)
    pipeline.update_dataset("global_index_info")
    assert calls == [{"force": True, "replace": True}]


def test_per_symbol_update_backfills_new_symbols_from_config_start(
    monkeypatch: pytest.MonkeyPatch,
):
    pipeline = FmpPipeline(config=_global_config())
    monkeypatch.setattr(
        pipeline.storage,
        "get_symbol_last_dates",
        lambda *_args, **_kwargs: {"^IXIC": "2026-07-10"},
    )
    calls: list[dict[str, Any]] = []

    def fake_run_dataset(_name: str, **kwargs: Any) -> dict[str, Any]:
        calls.append(kwargs)
        return {"dataset": "global_benchmark_eod", "rows": 0, "errors": 0}

    monkeypatch.setattr(pipeline, "run_dataset", fake_run_dataset)
    pipeline.update_dataset("global_benchmark_eod")

    assert calls == [
        {
            "force": True,
            "incremental_starts": {"^IXIC": "2026-07-05"},
        }
    ]
    assert "SOXX" not in calls[0]["incremental_starts"]


def _eod_rows_for_window(symbol: str, date_from: str, date_to: str) -> list[dict[str, Any]]:
    candidates = [pd.Timestamp("2010-01-04"), pd.Timestamp("2026-07-10")]
    rows: list[dict[str, Any]] = []
    for offset, timestamp in enumerate(candidates, start=1):
        if pd.Timestamp(date_from) <= timestamp <= pd.Timestamp(date_to):
            rows.append(
                {
                    "symbol": symbol,
                    "date": timestamp.date().isoformat(),
                    "open": float(offset),
                    "high": float(offset + 1),
                    "low": float(offset),
                    "close": float(offset + 0.5),
                    "volume": float(100 * offset),
                    "change": 0.1,
                    "changePercent": 1.0,
                    "vwap": float(offset + 0.25),
                }
            )
    return rows


def test_full_raw_gate_uses_committed_files_and_writes_resumable_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cache_root = tmp_path / "raw"
    info_dir = cache_root / "global_index_info"
    info_dir.mkdir(parents=True)
    pd.DataFrame({"symbol": ["^IXIC"]}).to_parquet(
        info_dir / "snapshot.parquet",
        index=False,
    )

    def fake_request(endpoint: str, params: dict[str, Any], **_kwargs: Any):
        assert endpoint == "historical-price-eod/full"
        return _eod_rows_for_window(
            str(params["symbol"]),
            str(params["from"]),
            str(params["to"]),
        )

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.pipeline._PROGRESS_FILE",
        tmp_path / "logs" / "fetch_progress.json",
    )
    pipeline = FmpPipeline(config=_global_config())
    pipeline.storage = FmpStorage(cache_root)
    pipeline.fetcher = FmpFetcher(cache_root)
    monkeypatch.setattr(pipeline, "_register_declaration", lambda *_args: None)

    result = pipeline.run_dataset("global_benchmark_eod", force=True)

    assert result["errors"] == 0
    manifest_path = cache_root / "global_benchmark_eod" / "fetch_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["status"] == "PASS"
    assert manifest["requiredMissing"] == []
    assert manifest["requiredCoverageErrors"] == {}
    assert manifest["completedSymbols"] == ["SOXX", "^IXIC"]
    assert manifest["symbolStats"]["^IXIC"] == {
        "rows": 2,
        "minDate": "2010-01-04",
        "maxDate": "2026-07-10",
        "finiteCloseRows": 2,
        "finiteCloseMinDate": "2010-01-04",
        "finiteCloseMaxDate": "2026-07-10",
    }
    progress = json.loads(
        (tmp_path / "logs" / "fetch_progress.json").read_text(encoding="utf-8")
    )["datasets"]["global_benchmark_eod"]
    assert progress["status"] == "PASS"
    assert progress["contract_sha256"] == manifest["contractSha256"]


def test_required_coverage_rejects_all_null_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cache_root = tmp_path / "raw"
    info_dir = cache_root / "global_index_info"
    info_dir.mkdir(parents=True)
    pd.DataFrame({"symbol": ["^IXIC"]}).to_parquet(
        info_dir / "snapshot.parquet",
        index=False,
    )

    def fake_request(_endpoint: str, params: dict[str, Any], **_kwargs: Any):
        rows = _eod_rows_for_window(
            str(params["symbol"]),
            str(params["from"]),
            str(params["to"]),
        )
        for row in rows:
            row["close"] = None
        return rows

    monkeypatch.setattr("data.pipeline.sources.fmp.fetcher.request", fake_request)
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.pipeline._PROGRESS_FILE",
        tmp_path / "logs" / "fetch_progress.json",
    )
    pipeline = FmpPipeline(config=_global_config())
    pipeline.storage = FmpStorage(cache_root)
    pipeline.fetcher = FmpFetcher(cache_root)
    monkeypatch.setattr(pipeline, "_register_declaration", lambda *_args: None)

    with pytest.raises(RuntimeError, match="universe gate FAIL"):
        pipeline.run_dataset("global_benchmark_eod", force=True)

    manifest = json.loads(
        (cache_root / "global_benchmark_eod" / "fetch_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["status"] == "FAILED"
    assert manifest["symbolStats"]["^IXIC"]["finiteCloseRows"] == 0
    assert manifest["symbolStats"]["^IXIC"]["finiteCloseMinDate"] is None
    assert manifest["symbolStats"]["^IXIC"]["finiteCloseMaxDate"] is None
    assert manifest["requiredCoverageErrors"] == {
        "SOXX": "finiteCloseRows=0",
        "^IXIC": "finiteCloseRows=0",
    }


def test_universe_failure_overwrites_old_pass_with_attempt_failed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cache_root = tmp_path / "raw"
    storage = FmpStorage(cache_root)
    manifest_path = storage.save_json(
        {"status": "PASS", "completedAt": "2026-07-14T00:00:00+00:00"},
        "global_benchmark_eod",
        "fetch_manifest.json",
    )
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.pipeline._PROGRESS_FILE",
        tmp_path / "logs" / "fetch_progress.json",
    )
    pipeline = FmpPipeline(config=_global_config())
    pipeline.storage = storage
    pipeline.fetcher = FmpFetcher(cache_root)
    monkeypatch.setattr(pipeline, "_register_declaration", lambda *_args: None)
    observed_statuses: list[str] = []

    def fail_universe(_ds_cfg: dict[str, Any]) -> list[str]:
        observed_statuses.append(
            json.loads(manifest_path.read_text(encoding="utf-8"))["status"]
        )
        raise RuntimeError("universe fixture failure")

    monkeypatch.setattr(pipeline.fetcher, "_load_universe", fail_universe)

    with pytest.raises(RuntimeError, match="universe fixture failure"):
        pipeline.run_dataset("global_benchmark_eod", force=True)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert observed_statuses == ["RUNNING"]
    assert manifest["status"] == "FAILED"
    assert manifest["qualityStatus"] == "FAILED"
    assert manifest["attemptLevel"] is True
    assert manifest["error"] == "universe fixture failure"
    assert "completedAt" not in manifest
    progress = json.loads(
        (tmp_path / "logs" / "fetch_progress.json").read_text(encoding="utf-8")
    )["datasets"]["global_benchmark_eod"]
    assert progress["status"] == "FAILED"
    assert progress["attempt_level"] is True
    assert progress["attempt_error"] == "universe fixture failure"


def test_progress_contract_only_resumes_exact_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(
        "data.pipeline.sources.fmp.pipeline._PROGRESS_FILE",
        tmp_path / "fetch_progress.json",
    )
    pipeline = FmpPipeline(config=_global_config())
    manifest = {
        "endpoint": "historical-price-eod/full",
        "queryFrom": "2010-01-01",
        "queryTo": "2026-07-15",
        "universeSha256": "universe-a",
        "symbolWindowYears": 12,
        "symbolQueryFrom": {"^IXIC": "2010-01-01"},
        "universeSymbols": ["^IXIC"],
        "startedAt": "2026-07-15T00:00:00+00:00",
    }
    pipeline._prepare_symbol_progress("global_benchmark_eod", manifest, force=False)
    pipeline._mark_symbol_done("global_benchmark_eod", "^IXIC")

    resumed = dict(manifest)
    pipeline._prepare_symbol_progress("global_benchmark_eod", resumed, force=False)
    assert resumed["resumed"] is True
    assert pipeline._is_symbol_done("global_benchmark_eod", "^IXIC")

    changed = dict(manifest)
    changed["queryTo"] = "2026-07-16"
    pipeline._prepare_symbol_progress("global_benchmark_eod", changed, force=False)
    assert changed["resumed"] is False
    assert not pipeline._is_symbol_done("global_benchmark_eod", "^IXIC")

    pipeline._prepare_symbol_progress(
        "global_benchmark_eod",
        manifest,
        force=True,
    )
    pipeline._mark_symbol_done("global_benchmark_eod", "^IXIC")
    attempt_progress = pipeline.progress["datasets"]["global_benchmark_eod"]
    attempt_progress["status"] = "RUNNING"
    attempt_progress["attempt_previous_status"] = "PASS"
    fresh_after_pass = dict(manifest)
    pipeline._prepare_symbol_progress(
        "global_benchmark_eod",
        fresh_after_pass,
        force=False,
    )
    assert fresh_after_pass["resumed"] is False
    assert not pipeline._is_symbol_done("global_benchmark_eod", "^IXIC")
