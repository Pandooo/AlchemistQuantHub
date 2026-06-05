import pandas as pd
import pytest

import quant_core.factor.runner as runner_module
from quant_core.data.matrix import MatrixAdapter
from quant_core.data.adapter.event_state import (
    build_event_state_snapshots,
    event_state_asof_to_calendar,
    event_state_snapshots_to_otv,
)
from quant_core.factor import (
    BaseFactor,
    Dependency,
    MAD_WINSORIZE_3SIGMA,
    PostProcess,
    STANDARDIZE_ZSCORE,
)
from quant_core.factor.runner import FactorRunner
from quant_core.factor.post_process import apply_post_processing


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


def test_temp_industry_postprocess_prefers_data_loader(monkeypatch):
    dates = pd.Index(["2020-01-02", "2020-01-03"], name="date")
    symbols = [f"{i:06d}.SZ" for i in range(40)]
    close = pd.DataFrame(
        [[float(i + row) for i in range(40)] for row in range(len(dates))],
        index=dates,
        columns=symbols,
    )
    temp_industry = pd.DataFrame(index=dates, columns=symbols, dtype=object)
    temp_industry.loc[:, symbols[:20]] = "A"
    temp_industry.loc[:, symbols[20:]] = "B"
    calls = []

    class FakeMatrixAdapter:
        def load_state_panel(self, name, *, calendar, universe=None, **kwargs):
            raise AssertionError("temp industry matrix should be loaded through data_loader")

    def loader(name):
        calls.append(name)
        if name == "close":
            return close
        if name == "temp_demo_industry_1d":
            return temp_industry
        raise FileNotFoundError(name)

    class DemoFactor(BaseFactor):
        factor_code = "DEMO_TEMP_INDUSTRY_POSTPROCESS"
        factor_name = "demo temp industry postprocess"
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
                "industry_group_zscore",
                {"field": "temp_demo_industry_1d", "ddof": 1},
                index=10,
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

    assert "temp_demo_industry_1d" in calls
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


def test_mad_zscore_matches_old_tail_mapping():
    raw = pd.Series(
        [-1000.0, -50.0, -1.0, 0.0, 1.0, 2.0, 50.0, 1000.0],
        index=[f"s{i}" for i in range(8)],
    )
    outputs = apply_post_processing(
        raw,
        (PostProcess("mad_nn", "mad_zscore", {}, index=1),),
        {},
    )

    clipped = apply_post_processing(
        raw,
        (PostProcess("mad_clip", "mad_winsorize", {}, index=1),),
        {},
    )["mad_clip"]

    assert clipped.loc["s0"] > raw.loc["s0"]
    assert clipped.loc["s7"] < raw.loc["s7"]
    assert outputs["mad_nn"].mean() == pytest.approx(0.0)
    assert outputs["mad_nn"].std(ddof=0) == pytest.approx(1.0)


def test_legacy_postprocess_five_public_scopes():
    symbols = [f"{i:06d}.SZ" for i in range(40)]
    raw = pd.Series([float(i) for i in range(40)], index=symbols)
    size = pd.DataFrame([[float(i * 2 + 1) for i in range(40)]], columns=symbols)
    industry = pd.DataFrame([["A"] * 20 + ["B"] * 20], columns=symbols)
    steps = (
        PostProcess("non_neutralized", "mad_zscore", {}, index=10),
        PostProcess(
            "market_neutralized",
            "neutralize",
            {
                "field": "size",
                "method": "ols_residual",
                "standardize_field": "mad_zscore",
                "fit_intercept": False,
                "min_count": 2,
                "source": "non_neutralized",
            },
            index=20,
        ),
        PostProcess(
            "market_industry_neutralized",
            "industry_group_zscore",
            {"field": "industry", "source": "market_neutralized"},
            index=30,
        ),
        PostProcess(
            "pct_nn",
            "standardize",
            {"method": "rank_pct", "source": "non_neutralized"},
            index=40,
        ),
        PostProcess(
            "pct",
            "standardize",
            {"method": "rank_pct", "source": "market_industry_neutralized"},
            index=50,
        ),
        PostProcess(
            "final_neutralized",
            "identity",
            {"source": "market_industry_neutralized"},
            index=60,
        ),
    )

    outputs = apply_post_processing(raw, steps, {"size": size, "industry": industry})

    assert set(outputs) == {
        "raw",
        "non_neutralized",
        "market_neutralized",
        "market_industry_neutralized",
        "pct_nn",
        "pct",
        "final_neutralized",
        "final",
    }
    assert outputs["pct_nn"].between(0.0, 1.0).all()
    assert outputs["pct"].between(0.0, 1.0).all()
    assert outputs["final"].equals(outputs["final_neutralized"])


def test_common_postprocess_atoms_are_generic():
    assert MAD_WINSORIZE_3SIGMA.method == "mad_winsorize"
    assert MAD_WINSORIZE_3SIGMA.params == {"sigma": 3.0, "tail_sigma": 3.5}
    assert STANDARDIZE_ZSCORE.method == "standardize"
    assert STANDARDIZE_ZSCORE.params == {"method": "zscore"}

    outputs = apply_post_processing(
        pd.Series([1.0, 2.0, 100.0], index=["a", "b", "c"]),
        (MAD_WINSORIZE_3SIGMA, STANDARDIZE_ZSCORE),
        {},
    )
    assert set(outputs) == {"raw", "mad_winsorize_3sigma", "standardize_zscore", "final"}
    assert outputs["final"].mean() == pytest.approx(0.0)
    assert outputs["final"].std(ddof=0) == pytest.approx(1.0)


def test_industry_group_zscore_postprocess_uses_state_panel(monkeypatch):
    dates = pd.Index(["2020-01-02", "2020-01-03"], name="date")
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
        factor_code = "DEMO_INDUSTRY_GROUP_ZSCORE_POSTPROCESS"
        factor_name = "demo industry group zscore postprocess"
        author = "test"
        version = "v1"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "demo"
        dependencies = (Dependency("close", window=1),)
        post_processing = (
            PostProcess("non_neutralized", "mad_zscore", {}, index=10),
            PostProcess(
                "industry_group_zscore",
                "industry_group_zscore",
                {"field": "industry", "source": "non_neutralized"},
                index=20,
            ),
            PostProcess(
                "market_industry_neutralized",
                "standardize",
                {"method": "zscore", "source": "industry_group_zscore"},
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

    assert calls == [("industry", tuple(dates), tuple(symbols))]
    assert result.factor_values.notna().sum().sum() > 0
    assert "market_industry_neutralized" in result.post_processing_results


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
