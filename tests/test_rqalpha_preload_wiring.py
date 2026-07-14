from __future__ import annotations

from types import SimpleNamespace

import pandas as pd

from quant_core.data.rqalpha_bridge.mod import MatrixDataMod
from quant_core.matrix import MatrixPreloadBundle
from quant_core.strategy import RQAlphaPlusRunner, StrategyBase, rqalpha_runner


def _preload_spec(tmp_path) -> dict:
    frame = pd.DataFrame(
        {"000001.SZ": [10.0]},
        index=pd.MultiIndex.from_tuples(
            [(pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-02"))],
            names=["ann_date", "biz_date"],
        ),
    )
    identity = {"snapshot": "wiring-fixture"}
    frame_source_identities = {
        "close": {
            "generation": "fixture-close",
        }
    }
    frame_semantics = {
        "close": {
            "index_nlevels": 2,
            "watermark": "2024-01-02",
            "event_state_snapshot": False,
            "non_pit": False,
            "non_pit_warning": None,
        }
    }
    bundle = MatrixPreloadBundle.build(
        tmp_path / "preload",
        {"close": frame},
        identity=identity,
        frame_source_identities=frame_source_identities,
        frame_semantics=frame_semantics,
    )
    spec = {
        "root": str(bundle.root),
        "identity": identity,
        "frame_source_identities": frame_source_identities,
        "frame_semantics": frame_semantics,
        "verify_hashes": False,
    }
    bundle.close()
    return spec


def test_matrix_data_mod_attaches_strict_bundle_and_closes_it(tmp_path) -> None:
    spec = _preload_spec(tmp_path)
    config = SimpleNamespace(
        matrix_root=str(tmp_path / "forbidden-remote-store"),
        matrix_preload=spec,
        constraints=None,
        stock_fields=None,
        index_fields=None,
        universe=None,
        listed_date_mapping=None,
    )

    class Environment:
        data_source = None

        def set_data_source(self, data_source) -> None:
            self.data_source = data_source

    env = Environment()
    mod = MatrixDataMod()
    mod.start_up(env, config)

    assert env.data_source is not None
    adapter = env.data_source.adapter
    assert adapter.strict_preload
    assert adapter.is_preloaded
    assert adapter.get_matrix("close", T="2024-01-02", warn_stale=False).iat[0, 0] == 10.0

    attached_bundle = adapter._preload_bundle
    mod.tear_down(0)
    assert attached_bundle.closed


def test_matrix_data_mod_passes_structured_bar_cache_size(tmp_path) -> None:
    config = SimpleNamespace(
        matrix_root=str(tmp_path / "matrix"),
        matrix_preload=None,
        constraints=None,
        stock_fields=None,
        index_fields=None,
        universe=None,
        listed_date_mapping=None,
        structured_bar_cache_size=321,
    )

    class Environment:
        data_source = None

        def set_data_source(self, data_source) -> None:
            self.data_source = data_source

    env = Environment()
    mod = MatrixDataMod()
    mod.start_up(env, config)

    assert env.data_source is not None
    assert env.data_source._structured_bar_cache_size == 321
    mod.tear_down(0)


class _NoopStrategy(StrategyBase):
    def handle_bar(self, context, bar_dict) -> None:
        return None


def test_runner_passes_preload_descriptor_to_matrix_mod(
    monkeypatch,
) -> None:
    captured = {}

    def fake_run_func(*, config, **_callbacks):
        captured.update(config)
        return {"sys_analyser": {}}

    import rqalpha

    monkeypatch.setattr(rqalpha, "run_func", fake_run_func)
    monkeypatch.setattr(rqalpha_runner, "_reset_rqalpha_api_dispatch_cache", lambda: 0)
    preload = {
        "root": "/tmp/preload",
        "identity": {"snapshot": "fixture"},
        "frame_source_identities": {"close": {"generation": "fixture"}},
        "frame_semantics": {
            "close": {
                "index_nlevels": 2,
                "watermark": "2024-01-02",
                "event_state_snapshot": False,
                "non_pit": False,
                "non_pit_warning": None,
            }
        },
    }

    RQAlphaPlusRunner().run(
        _NoopStrategy(),
        start_date="2024-01-02",
        end_date="2024-01-03",
        matrix_root="/forbidden-remote-store",
        matrix_preload=preload,
        structured_bar_cache_size=12_345,
    )

    matrix_mod = captured["mod"]["matrix_data"]
    assert matrix_mod["matrix_root"] == "/forbidden-remote-store"
    assert matrix_mod["matrix_preload"] == preload
    assert matrix_mod["structured_bar_cache_size"] == 12_345
