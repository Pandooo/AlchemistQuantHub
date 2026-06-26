import inspect
from concurrent.futures import Future

import pandas as pd
import pytest

from data.pipeline.sources.ricequant.fetcher import FetchResult
from data.pipeline.sources.ricequant.pipeline import FACTOR_ALL_DATASET_ROOT, RqPipeline
from data.pipeline.sources.ricequant import pipeline as rq_pipeline_module
from data.pipeline.sources.ricequant.storage import RqStorage


def test_run_all_factors_defaults_to_chunk1000_root():
    params = inspect.signature(RqPipeline.run_all_factors).parameters

    assert params["dataset_root"].default == FACTOR_ALL_DATASET_ROOT
    assert params["field_chunk_size"].default == 1000
    assert params["category_workers"].default == 4


def test_update_all_factors_defaults_to_four_category_workers():
    params = inspect.signature(RqPipeline.update_all_factors).parameters

    assert params["category_workers"].default == 4


def test_run_all_factors_rejects_deprecated_root():
    pipeline = RqPipeline.__new__(RqPipeline)

    with pytest.raises(ValueError, match="已废弃"):
        pipeline.run_all_factors(dataset_root="cn_cs_factor_all_1d")


def test_factor_category_parallel_dispatches_independent_categories(monkeypatch, tmp_path):
    pipeline = RqPipeline.__new__(RqPipeline)
    pipeline.cfg = {}
    pipeline.storage = type("Storage", (), {"cache_root": tmp_path})()

    class Rq:
        def get_all_factor_names(self):
            return ["factor_a", "factor_b"]

    class Quota:
        rq = Rq()

        def should_stop(self):
            return False

    pipeline.quota = Quota()
    pipeline._factor_category_pipelines = lambda **kwargs: [
        {"category": "cat_a", "dataset": "cn_cs_factor_1d/cat_a", "fields": ["factor_a"]},
        {"category": "cat_b", "dataset": "cn_cs_factor_1d/cat_b", "fields": ["factor_b"]},
    ]
    pipeline._write_factor_category_manifest = lambda **kwargs: None
    pipeline._get_factor_year_codes = lambda year: ["000001.XSHE"]
    pipeline._factor_target_end_date = lambda year: "2026-01-02"
    pipeline._factor_category_start_date = lambda **kwargs: ("2026-01-01", "missing_year")

    synced = []
    pipeline._sync_factor_category_state = lambda **kwargs: synced.append(kwargs)

    created_workers = []
    submitted_tasks = []

    class ImmediateExecutor:
        def __init__(self, max_workers):
            created_workers.append(max_workers)

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def submit(self, fn, task):
            submitted_tasks.append(task)
            future = Future()
            future.set_result({"rows": 10, "parts": 1, "field_chunks": 1})
            return future

    monkeypatch.setattr(rq_pipeline_module, "ProcessPoolExecutor", ImmediateExecutor)

    result = pipeline._run_all_factor_categories(
        years=[2026],
        start_year=2026,
        end_year=2026,
        field_chunk_size=1000,
        code_batch_size=200,
        dataset_root="cn_cs_factor_1d",
        categories=None,
        limit_categories=None,
        force=False,
        workers=1,
        category_workers=4,
    )

    assert created_workers == [4]
    assert [task["category"] for task in submitted_tasks] == ["cat_a", "cat_b"]
    assert {item["category"] for item in result["completed"]} == {"cat_a", "cat_b"}
    assert {item["category"] for item in synced} == {"cat_a", "cat_b"}
    assert result["category_workers"] == 4


def test_update_all_respects_exclude(tmp_path):
    pipeline = RqPipeline.__new__(RqPipeline)
    pipeline.cfg = {
        "datasets": {
            "keep_a": {},
            "cn_indx_component": {},
            "manual_skip": {},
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

    result = pipeline.update_all(exclude={"cn_indx_component", "manual_skip"})

    assert seen == ["keep_a", "keep_b"]
    assert result == {
        "updated": ["keep_a", "keep_b"],
        "skipped": ["cn_indx_component", "manual_skip"],
        "errors": [],
        "quota_stopped": False,
    }


def test_storage_merge_fields_by_key_preserves_existing_columns(tmp_path):
    storage = RqStorage(tmp_path)
    dataset = "cn_cs_fin/bs/ALL"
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


def test_storage_merge_wide_columns_by_date_preserves_existing_columns(tmp_path):
    storage = RqStorage(tmp_path)
    dataset = "cn_risk_specific_return_1d"
    base = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-02", "2020-01-03"]),
            "000001.XSHE": [1.0, 2.0],
        }
    )
    storage.save(base, dataset, ["date"], year=2020, write_mode="replace")

    incoming = pd.DataFrame(
        {
            "date": pd.to_datetime(["2020-01-02", "2020-01-03"]),
            "000002.XSHE": [10.0, 20.0],
        }
    )

    rows = storage.merge_wide_columns_by_date(
        incoming,
        dataset,
        ["000002.XSHE", "000003.XSHE"],
        year=2020,
    )

    merged = pd.read_parquet(tmp_path / dataset / "2020.parquet")
    assert rows == 2
    assert set(merged.columns) == {"date", "000001.XSHE", "000002.XSHE", "000003.XSHE"}
    assert merged["000001.XSHE"].tolist() == [1.0, 2.0]
    assert merged["000002.XSHE"].tolist() == [10.0, 20.0]
    assert merged["000003.XSHE"].isna().all()


def test_pipeline_backfill_wide_columns_fetches_only_missing_columns(tmp_path):
    storage = RqStorage(tmp_path)
    dataset = "cn_risk_stock_beta_1d"
    storage.save(
        pd.DataFrame(
            {
                "date": pd.to_datetime(["2020-01-02"]),
                "000001.XSHE": [1.0],
            }
        ),
        dataset,
        ["date"],
        year=2020,
        write_mode="replace",
    )
    storage.save(
        pd.DataFrame(
            {
                "date": pd.to_datetime(["2021-01-04"]),
                "000001.XSHE": [2.0],
                "000002.XSHE": [3.0],
            }
        ),
        dataset,
        ["date"],
        year=2021,
        write_mode="replace",
    )

    class Fetcher:
        requested_codes = None

        def fetch(self, name, cfg, years=None, skip_check=None, incremental_start=None):
            self.requested_codes = cfg["_codes"]
            assert name == dataset
            assert years == [2020]
            yield FetchResult(
                df=pd.DataFrame(
                    {
                        "date": pd.to_datetime(["2020-01-02"]),
                        "000002.XSHE": [4.0],
                    }
                ),
                year=2020,
                dataset=dataset,
            )

    class Quota:
        def should_stop(self):
            return False

    fetcher = Fetcher()
    pipeline = RqPipeline.__new__(RqPipeline)
    pipeline.cfg = {"datasets": {dataset: {"mode": "A", "api": "get_stock_beta"}}}
    pipeline.storage = storage
    pipeline.fetcher = fetcher
    pipeline.quota = Quota()
    pipeline._progress = {}
    pipeline._save_progress = lambda: None

    result = pipeline.backfill_wide_columns(dataset, years=[2020])

    merged = pd.read_parquet(tmp_path / dataset / "2020.parquet")
    assert fetcher.requested_codes == ["000002.XSHE"]
    assert result["requested_columns"] == 1
    assert set(merged.columns) == {"date", "000001.XSHE", "000002.XSHE"}
    assert merged["000002.XSHE"].tolist() == [4.0]
