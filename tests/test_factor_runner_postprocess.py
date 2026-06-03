import pandas as pd

import quant_core.factor.runner as runner_module
from quant_core.data.adapter.matrix_query import MatrixAdapter
from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_asof_to_calendar,
    event_state_snapshots_to_otv,
)
from quant_core.factor import BaseFactor, Dependency, PostProcess
from quant_core.factor.runner import FactorRunner


def test_industry_postprocess_uses_state_panel(monkeypatch):
    dates = pd.Index(["2020-01-02", "2020-01-03", "2020-01-06"], name="date")
    symbols = [f"{i:06d}.SZ" for i in range(40)]
    close = pd.DataFrame(
        [[float(i + row) for i in range(40)] for row in range(len(dates))],
        index=dates,
        columns=symbols,
    )

    sparse_industry = pd.DataFrame(index=dates, columns=symbols, dtype=object)
    sparse_industry.loc["2020-01-03", symbols[:31]] = "A"

    full_industry = pd.DataFrame(index=dates, columns=symbols, dtype=object)
    full_industry.loc[:, symbols[:20]] = "A"
    full_industry.loc[:, symbols[20:]] = "B"

    calls = []

    class FakeMatrixAdapter:
        def load_state_panel(self, name, *, calendar, universe=None, **kwargs):
            calls.append((name, tuple(calendar), tuple(universe or ())))
            return full_industry.reindex(index=list(calendar), columns=list(universe or symbols))

    def loader(name):
        if name == "close":
            return close
        if name == "industry":
            return sparse_industry
        raise FileNotFoundError(name)

    class DemoFactor(BaseFactor):
        factor_code = "DEMO_INDUSTRY_POSTPROCESS"
        factor_name = "demo industry postprocess"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "demo"
        dependencies = (Dependency("close", window=1),)
        post_processing = (
            PostProcess(
                "neutralize_industry",
                "neutralize",
                {"field": "industry", "method": "demean", "as_industry_dummy": True},
                index=10,
            ),
        )

        def calc(self, data):
            return data["close"].iloc[-1]

    monkeypatch.setattr(runner_module, "MatrixAdapter", FakeMatrixAdapter)

    result = FactorRunner().run(
        DemoFactor,
        start="2020-01-02",
        end="2020-01-06",
        ids=symbols,
        data_loader=loader,
        collect_post_steps=True,
    )

    assert calls == [("industry", tuple(dates), tuple(symbols))]
    assert int(result.factor_values.loc["2020-01-03"].notna().sum()) == 40
    assert int(result.post_processing_results["neutralize_industry"].loc["2020-01-03"].notna().sum()) == 40


def test_postprocess_source_can_branch_from_previous_step(monkeypatch):
    dates = pd.Index(["2020-01-02", "2020-01-03"], name="date")
    symbols = [f"{i:06d}.SZ" for i in range(40)]
    close = pd.DataFrame(
        [[float(i + 1 + row) for i in range(40)] for row in range(len(dates))],
        index=dates,
        columns=symbols,
    )
    size = pd.DataFrame(
        [[float((i + 1) * 10) for i in range(40)] for _ in range(len(dates))],
        index=dates,
        columns=symbols,
    )
    industry = pd.DataFrame(index=dates, columns=symbols, dtype=object)
    industry.loc[:, symbols[:20]] = "A"
    industry.loc[:, symbols[20:]] = "B"

    class FakeMatrixAdapter:
        def load_state_panel(self, name, *, calendar, universe=None, **kwargs):
            assert name == "industry"
            return industry.reindex(index=list(calendar), columns=list(universe or symbols))

    def loader(name):
        if name == "close":
            return close
        if name == "size":
            return size
        if name == "industry":
            return industry
        raise FileNotFoundError(name)

    class DemoFactor(BaseFactor):
        factor_code = "DEMO_BRANCHING_POSTPROCESS"
        factor_name = "demo branching postprocess"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "demo"
        dependencies = (Dependency("close", window=1),)
        post_processing = (
            PostProcess("zscore_base", "standardize", {"method": "zscore"}, index=10),
            PostProcess(
                "market_neutralized",
                "neutralize",
                {"field": "size", "method": "ols_residual", "transform": "log", "source": "zscore_base"},
                index=20,
            ),
            PostProcess(
                "industry_neutralized",
                "neutralize",
                {"field": "industry", "method": "demean", "as_industry_dummy": True, "source": "zscore_base"},
                index=25,
            ),
            PostProcess(
                "market_industry_neutralized",
                "neutralize",
                {"field": "industry", "method": "demean", "as_industry_dummy": True, "source": "market_neutralized"},
                index=30,
            ),
        )

        def calc(self, data):
            return data["close"].iloc[-1]

    monkeypatch.setattr(runner_module, "MatrixAdapter", FakeMatrixAdapter)

    result = FactorRunner().run(
        DemoFactor,
        start="2020-01-02",
        end="2020-01-03",
        ids=symbols,
        data_loader=loader,
        collect_post_steps=True,
    )

    outputs = result.post_processing_results
    assert set(outputs) >= {
        "raw",
        "zscore_base",
        "market_neutralized",
        "industry_neutralized",
        "market_industry_neutralized",
        "final",
    }
    assert outputs["market_neutralized"].equals(outputs["industry_neutralized"]) is False
    assert result.factor_values.equals(outputs["market_industry_neutralized"])

    filtered = FactorRunner().run(
        DemoFactor,
        start="2020-01-02",
        end="2020-01-03",
        ids=symbols,
        data_loader=loader,
        collect_post_steps=True,
        collect_post_step_names={"raw", "market_industry_neutralized"},
    )

    filtered_outputs = filtered.post_processing_results
    assert set(filtered_outputs) == {"raw", "market_industry_neutralized", "final"}
    assert filtered.factor_values.equals(filtered_outputs["market_industry_neutralized"])


def test_event_state_snapshot_preserves_explicit_nan(tmp_path):
    idx = pd.MultiIndex.from_tuples(
        [
            (pd.Timestamp("2020-01-01"), pd.Timestamp("2020-01-01")),
            (pd.Timestamp("2020-01-03"), pd.Timestamp("2020-01-03")),
        ],
        names=["ann_date", "biz_date"],
    )
    frame = pd.DataFrame(
        [[1.0, 2.0], [float("nan"), 3.0]],
        index=idx,
        columns=pd.Index(["000001.SZ", "000002.SZ"], name="symbol"),
    )
    frame.to_parquet(tmp_path / "demo_state.parquet")
    (tmp_path / "demo_state.md").write_text(
        "# demo_state\n\n## 3. 使用限制 + 数据局限\n- 频率: event_state_snapshot\n",
        encoding="utf-8",
    )

    adapter = MatrixAdapter(matrix_root=tmp_path)

    state = adapter.state_at("demo_state", "2020-01-04")
    assert pd.isna(state["000001.XSHE"])
    assert state["000002.XSHE"] == 3.0

    panel = adapter.load_state_panel(
        "demo_state",
        calendar=pd.DatetimeIndex(["2020-01-02", "2020-01-04"]),
    )
    assert panel.loc[pd.Timestamp("2020-01-02"), "000001.XSHE"] == 1.0
    assert pd.isna(panel.loc[pd.Timestamp("2020-01-04"), "000001.XSHE"])


def test_event_state_builder_creates_complete_exit_snapshots():
    raw = pd.DataFrame(
        {
            "symbol": ["A", "B", "A"],
            "start": ["2020-01-01", "2020-01-02", "2020-01-04"],
            "end": ["2020-01-03", None, None],
            "state": [10.0, 20.0, 11.0],
        }
    )

    snapshots = build_event_state_snapshots(
        raw,
        symbol_col="symbol",
        start_col="start",
        end_col="end",
        value_col="state",
        dtype="float32",
    )

    assert snapshots.loc[pd.Timestamp("2020-01-02"), "A"] == 10.0
    assert snapshots.loc[pd.Timestamp("2020-01-02"), "B"] == 20.0
    assert pd.isna(snapshots.loc[pd.Timestamp("2020-01-03"), "A"])
    assert snapshots.loc[pd.Timestamp("2020-01-03"), "B"] == 20.0

    panel = event_state_asof_to_calendar(
        snapshots,
        pd.DatetimeIndex(["2020-01-03", "2020-01-04"]),
    )
    assert pd.isna(panel.loc[pd.Timestamp("2020-01-03"), "A"])
    assert panel.loc[pd.Timestamp("2020-01-04"), "A"] == 11.0

    long = event_state_snapshots_to_otv(
        snapshots,
        date_col="date",
        symbol_col="symbol",
        value_col="state",
    )
    exited = long[
        (long["date"] == pd.Timestamp("2020-01-03"))
        & (long["symbol"] == "A")
    ]
    assert exited.empty


def test_event_state_asof_accepts_mixed_timestamp_units():
    snapshots = pd.DataFrame(
        [[1.0], [2.0]],
        index=pd.DatetimeIndex(
            pd.Series(["2020-01-01", "2020-01-03"], dtype="datetime64[us]")
        ),
        columns=["A"],
    )
    calendar = pd.DatetimeIndex(
        pd.Series(["2020-01-02", "2020-01-04"], dtype="datetime64[ns]")
    )

    panel = event_state_asof_to_calendar(snapshots, calendar)

    assert panel.loc[pd.Timestamp("2020-01-02"), "A"] == 1.0
    assert panel.loc[pd.Timestamp("2020-01-04"), "A"] == 2.0
