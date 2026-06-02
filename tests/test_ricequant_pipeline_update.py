import pandas as pd

from data.pipeline.sources.ricequant.pipeline import RqPipeline
from data.pipeline.sources.ricequant.storage import RqStorage


def test_update_all_respects_exclude(tmp_path):
    pipeline = RqPipeline.__new__(RqPipeline)
    pipeline.cfg = {
        "datasets": {
            "keep_a": {},
            "cn_indx_component": {},
            "cn_indx_weight": {},
            "keep_b": {},
        }
    }

    class Quota:
        def should_stop(self):
            return False

    class Storage:
        cache_root = tmp_path

        def get_cached_years(self, dataset):
            return [2026]

    seen = []
    pipeline.quota = Quota()
    pipeline.storage = Storage()
    pipeline.update_dataset = seen.append

    result = pipeline.update_all(exclude={"cn_indx_component", "cn_indx_weight"})

    assert seen == ["keep_a", "keep_b"]
    assert result == {
        "updated": ["keep_a", "keep_b"],
        "skipped": ["cn_indx_component", "cn_indx_weight"],
        "quota_stopped": False,
    }


def test_storage_merge_fields_by_key_preserves_existing_columns(tmp_path):
    storage = RqStorage(tmp_path)
    dataset = "cn_cs_factor_financial_1d"
    base = pd.DataFrame(
        {
            "secu_code": ["000001.SZ", "000002.SZ"],
            "date": pd.to_datetime(["2020-01-02", "2020-01-02"]),
            "old_factor": [1.0, 2.0],
        }
    )
    storage.save(base, dataset, ["secu_code", "date"], year=2020, write_mode="replace")

    incoming = pd.DataFrame(
        {
            "secu_code": ["000001.SZ", "000002.SZ"],
            "date": pd.to_datetime(["2020-01-02", "2020-01-02"]),
            "new_factor": [10.0, 20.0],
        }
    )

    rows = storage.merge_fields_by_key(
        incoming,
        dataset,
        ["secu_code", "date"],
        ["new_factor"],
        year=2020,
    )

    merged = pd.read_parquet(tmp_path / dataset / "2020.parquet")
    assert rows == 2
    assert set(merged.columns) == {"secu_code", "date", "old_factor", "new_factor"}
    assert merged["old_factor"].tolist() == [1.0, 2.0]
    assert merged["new_factor"].tolist() == [10.0, 20.0]
