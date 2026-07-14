from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from quant_core.data.rqalpha_bridge.data_source import MatrixDataSource
from quant_core.matrix import MatrixAdapter, MatrixPreloadBundle, matrix_query, store


def _daily_frame(*, columns: int = 2) -> pd.DataFrame:
    dates = pd.date_range("2024-01-02", periods=3, freq="B")
    index = pd.MultiIndex.from_arrays(
        [dates, dates], names=["ann_date", "biz_date"]
    )
    names = pd.Index(
        [f"{position:06d}.SZ" for position in range(1, columns + 1)],
        name="secucode",
    )
    values = np.arange(len(index) * columns, dtype=np.float32).reshape(
        len(index), columns
    )
    return pd.DataFrame(values, index=index, columns=names)


def _revision_frame() -> pd.DataFrame:
    index = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2024-01-02"), pd.Timestamp("2023-12-31")),
            (pd.Timestamp("2024-01-05"), pd.Timestamp("2023-12-31")),
        ],
        names=["ann_date", "biz_date"],
    )
    return pd.DataFrame(
        {"000001.SZ": np.array([1.0, 9.0], dtype=np.float32)},
        index=index,
    )


def _build_bundle(tmp_path, frames: dict[str, pd.DataFrame]):
    frame_source_identities = {
        name: {
            "generation": f"fixture-{name}",
            "rows": len(frame),
            "cols": len(frame.columns),
            "n_data_files": 1,
        }
        for name, frame in frames.items()
    }
    frame_semantics = {
        name: {
            "index_nlevels": frame.index.nlevels,
            "watermark": "2024-01-05",
            "event_state_snapshot": False,
            "non_pit": False,
            "non_pit_warning": None,
        }
        for name, frame in frames.items()
    }
    identity = {"snapshot": "adapter-fixture"}
    bundle = MatrixPreloadBundle.build(
        tmp_path / "preload",
        frames,
        identity=identity,
        frame_source_identities=frame_source_identities,
        frame_semantics=frame_semantics,
    )
    return bundle, identity, frame_source_identities, frame_semantics


def test_strict_preload_matches_disk_pit_and_never_falls_back_to_store(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily = _daily_frame()
    revised = _revision_frame()
    for name, frame in {"daily": daily, "revised": revised}.items():
        store.write_full(store.matrix_dir(tmp_path / "matrix", name), frame)

    disk = MatrixAdapter(tmp_path / "matrix", code_style="wind")
    expected_daily = disk.get_matrix(
        "daily",
        T="2024-01-03",
        start="2024-01-03",
        end="2024-01-03",
        warn_stale=False,
    )
    expected_before = disk.get_matrix(
        "revised", T="2024-01-03", warn_stale=False
    )
    expected_after = disk.get_matrix(
        "revised", T="2024-01-05", warn_stale=False
    )

    listed = pd.DataFrame(
        {
            "000001.SZ": pd.Series(
                [pd.Timestamp("1991-04-03")], dtype="datetime64[ns]"
            )
        }
    )
    bundle, _identity, _frame_source_identities, _frame_semantics = _build_bundle(
        tmp_path,
        {"daily": daily, "revised": revised, "listed": listed},
    )
    shared = MatrixAdapter(
        tmp_path / "forbidden-remote-store",
        code_style="wind",
        preload_bundle=bundle,
        strict_preload=True,
    )

    def forbidden(*_args, **_kwargs):
        raise AssertionError("strict preload touched the matrix store")

    monkeypatch.setattr(matrix_query, "_matrix_storage_exists", forbidden)
    monkeypatch.setattr(matrix_query, "_load_matrix_frame", forbidden)
    monkeypatch.setattr(store, "index_nlevels", forbidden)
    monkeypatch.setattr(store, "list_matrices", forbidden)
    monkeypatch.setattr(store, "last_file_schema", forbidden)
    monkeypatch.setattr(store, "list_data_files", forbidden)

    actual_daily = shared.get_matrix(
        "daily",
        T="2024-01-03",
        start="2024-01-03",
        end="2024-01-03",
        warn_stale=False,
    )
    actual_before = shared.get_matrix(
        "revised", T="2024-01-03", warn_stale=False
    )
    actual_after = shared.get_matrix(
        "revised", T="2024-01-05", warn_stale=False
    )

    pd.testing.assert_frame_equal(actual_daily, expected_daily, check_freq=False)
    pd.testing.assert_frame_equal(actual_before, expected_before, check_freq=False)
    pd.testing.assert_frame_equal(actual_after, expected_after, check_freq=False)
    assert actual_before.loc[pd.Timestamp("2023-12-31"), "000001.SZ"] == 1.0
    assert actual_after.loc[pd.Timestamp("2023-12-31"), "000001.SZ"] == 9.0

    listed_view = shared.get_matrix("listed", warn_stale=False)
    assert listed_view.index.equals(
        pd.DatetimeIndex([pd.Timestamp("2024-01-05")], name="date")
    )
    assert shared.exists("daily")
    assert shared.list() == ["daily", "listed", "revised"]
    assert shared.list_columns("daily")["data_columns"] == list(daily.columns)
    assert shared.inspect("daily")["rows"] == len(daily)
    with pytest.raises(FileNotFoundError, match="strict preload bundle"):
        shared.get_matrix("missing", warn_stale=False)

    with pytest.raises(ValueError, match="read-only"):
        actual_daily.iat[0, 0] = 999.0
    shared.close()


def test_disk_and_preload_preserve_event_state_and_non_pit_warning_semantics(
    tmp_path,
) -> None:
    matrix_root = tmp_path / "matrix"
    name = "event_state"
    frame = _daily_frame(columns=1)
    path = store.matrix_dir(matrix_root, name)
    store.write_full(path, frame)
    path.with_suffix(".md").write_text(
        "# fixture\n\n- 频率: event_state_snapshot\n\n非严格 PIT\n",
        encoding="utf-8",
    )

    disk = MatrixAdapter(matrix_root, code_style="wind")
    semantics = disk.semantic_metadata(name, warn_stale=False)
    assert semantics.index_nlevels == 2
    assert semantics.watermark == "2024-01-04"
    assert semantics.event_state_snapshot is True
    assert semantics.non_pit is True
    assert semantics.non_pit_warning is not None

    identity = {"snapshot": "semantic-parity"}
    source_identities = {name: {"generation": "fixture-event-state"}}
    frame_semantics = {name: semantics.to_dict()}
    bundle = MatrixPreloadBundle.build(
        tmp_path / "preload-semantic-parity",
        {name: frame},
        identity=identity,
        frame_source_identities=source_identities,
        frame_semantics=frame_semantics,
    )
    shared = MatrixAdapter(
        tmp_path / "forbidden-remote-store",
        code_style="wind",
        preload_bundle=bundle,
        strict_preload=True,
    )

    assert shared.semantic_metadata(name, warn_stale=False) == semantics
    assert shared.inspect(name)["event_state_snapshot"] is True
    assert shared.inspect(name)["non_pit"] is True
    with pytest.warns(RuntimeWarning) as disk_warning:
        disk.get_matrix(name, T="2024-01-03", warn_stale=False)
    with pytest.warns(RuntimeWarning) as preload_warning:
        shared.get_matrix(name, T="2024-01-03", warn_stale=False)
    assert str(preload_warning[0].message) == str(disk_warning[0].message)
    shared.close()


def test_event_state_explicit_nan_queries_match_disk_and_preload(tmp_path) -> None:
    matrix_root = tmp_path / "matrix"
    name = "industry_event_state"
    dates = pd.DatetimeIndex(["2024-01-02", "2024-01-04"])
    index = pd.MultiIndex.from_arrays(
        [dates, dates], names=["ann_date", "biz_date"]
    )
    frame = pd.DataFrame(
        {
            "000001.SZ": [1.0, np.nan],
            "000002.SZ": [2.0, 3.0],
        },
        index=index,
    )
    path = store.matrix_dir(matrix_root, name)
    store.write_full(path, frame)
    path.with_suffix(".md").write_text(
        "# fixture\n\n- 频率: event_state_snapshot\n",
        encoding="utf-8",
    )

    disk = MatrixAdapter(matrix_root, code_style="wind")
    semantics = disk.semantic_metadata(name, warn_stale=False)
    bundle = MatrixPreloadBundle.build(
        tmp_path / "preload-event-state-queries",
        {name: frame},
        identity={"snapshot": "event-state-query-parity"},
        frame_source_identities={name: {"generation": "fixture-event-state"}},
        frame_semantics={name: semantics.to_dict()},
    )
    shared = MatrixAdapter(
        tmp_path / "forbidden-remote-store",
        code_style="wind",
        preload_bundle=bundle,
        strict_preload=True,
    )
    calendar = pd.date_range("2024-01-02", "2024-01-05", freq="B")

    for cutoff in ("2024-01-03", "2024-01-05"):
        pd.testing.assert_series_equal(
            shared.state_at(name, cutoff),
            disk.state_at(name, cutoff),
        )
    pd.testing.assert_frame_equal(
        shared.load_state_panel(name, calendar=calendar),
        disk.load_state_panel(name, calendar=calendar),
    )
    pd.testing.assert_frame_equal(
        shared.get_matrix(
            name,
            T="2024-01-05",
            as_industry_dummy=True,
            target_calendar=calendar,
            warn_stale=False,
        ),
        disk.get_matrix(
            name,
            T="2024-01-05",
            as_industry_dummy=True,
            target_calendar=calendar,
            warn_stale=False,
        ),
    )

    state_after_clear = shared.state_at(name, "2024-01-05")
    assert pd.isna(state_after_clear["000001.SZ"])
    assert state_after_clear["000002.SZ"] == 3.0
    panel = shared.load_state_panel(name, calendar=calendar)
    assert pd.isna(panel.loc[pd.Timestamp("2024-01-05"), "000001.SZ"])
    assert panel.loc[pd.Timestamp("2024-01-05"), "000002.SZ"] == 3.0
    shared.close()


def test_preloaded_wide_axis_translation_is_cached_by_source_identity(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    daily = _daily_frame(columns=5_000)
    bundle, _identity, _frame_source_identities, _frame_semantics = _build_bundle(
        tmp_path, {"daily": daily}
    )
    adapter = MatrixAdapter(
        tmp_path / "unused",
        code_style="ricequant",
        preload_bundle=bundle,
        strict_preload=True,
    )
    calls = 0
    original = matrix_query.translate_columns

    def counted(frame: pd.DataFrame, target):
        nonlocal calls
        calls += 1
        return original(frame, target)

    monkeypatch.setattr(matrix_query, "translate_columns", counted)
    first = adapter.get_matrix("daily", T="2024-01-02", warn_stale=False)
    second = adapter.get_matrix("daily", T="2024-01-03", warn_stale=False)

    assert calls == 1
    assert first.columns is second.columns
    assert first.columns[0] == "000001.XSHE"
    assert first.columns[-1] == "005000.XSHE"
    adapter.close()


class _OrdinaryFrameAdapter:
    is_preloaded = False
    strict_preload = False

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.index = pd.date_range("2024-01-02", periods=3, freq="B")

    def get_matrix(self, name: str, **kwargs) -> pd.DataFrame:
        assert "T" not in kwargs
        self.calls.append(name)
        offset = float(len(self.calls))
        return pd.DataFrame(
            {"000001.XSHE": np.arange(3, dtype=float) + offset},
            index=self.index,
        )


def test_ordinary_datasource_keeps_once_per_field_disk_cache() -> None:
    adapter = _OrdinaryFrameAdapter()
    fields = {
        field: f"quote_{field}"
        for field in ("open", "high", "low", "close", "volume", "total_turnover")
    }
    source = MatrixDataSource(matrix_adapter=adapter, stock_fields=fields)
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")
    source._instruments[instrument.order_book_id] = instrument

    assert source.get_bar(instrument, pd.Timestamp("2024-01-02"), "1d") is not None
    assert source.get_bar(instrument, pd.Timestamp("2024-01-03"), "1d") is not None
    history = source.history_bars(
        instrument,
        2,
        "1d",
        "close",
        pd.Timestamp("2024-01-03"),
    )

    assert len(history) == 2
    assert adapter.calls == list(fields.values())


def test_strict_datasource_does_not_silently_degrade_missing_preload(
    tmp_path,
) -> None:
    close = _daily_frame(columns=1)
    bundle, _identity, _frame_source_identities, _frame_semantics = _build_bundle(
        tmp_path, {"only_close": close}
    )
    adapter = MatrixAdapter(
        tmp_path / "forbidden-remote-store",
        code_style="ricequant",
        preload_bundle=bundle,
        strict_preload=True,
    )
    source = MatrixDataSource(
        matrix_adapter=adapter,
        stock_fields={"close": "only_close", "open": "missing_open"},
    )
    instrument = SimpleNamespace(type="CS", order_book_id="000001.XSHE")

    with pytest.raises(FileNotFoundError, match="strict preload bundle"):
        source.get_bar(instrument, pd.Timestamp("2024-01-02"), "1d")
    adapter.close()
