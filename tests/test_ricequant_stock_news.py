"""RiceQuant 个股新闻：月分区、PIT 标记与增量刷新契约。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from data.pipeline.sources.ricequant.fetcher import (
    FetchResult,
    RqFetcher,
    _fetch_stock_news_monthly,
)
from data.pipeline.sources.ricequant.pipeline import RqPipeline
from data.pipeline.sources.ricequant.structurer import RqStructurer

NEWS_FIELDS = [
    "news_id",
    "title",
    "original_time",
    "url",
    "source",
    "news_emotion_indicator",
    "news_neutral_weight",
    "news_positive_weight",
    "news_negative_weight",
    "company_relevance",
    "company_emotion_indicator",
    "company_neutral_weight",
    "company_positive_weight",
    "company_negative_weight",
]


class FakeNewsApi:
    def __init__(self, *, empty: bool = False):
        self.empty = empty
        self.calls: list[dict] = []

    def get_stock_news(self, codes, *, start_date, end_date, fields):
        self.calls.append(
            {
                "codes": list(codes),
                "start_date": start_date,
                "end_date": end_date,
                "fields": list(fields),
            }
        )
        if self.empty:
            return pd.DataFrame()

        rows = []
        index = []
        for offset, code in enumerate(codes):
            available = pd.Timestamp(f"{start_date} 09:00:00")
            original = available + pd.Timedelta(minutes=1) if offset == 0 else available
            payload = {
                "news_id": 10_000 + offset,
                "title": f"news-{code}",
                "original_time": original,
                "url": f"https://example.invalid/{code}",
                "source": "fixture",
                "news_emotion_indicator": 1,
                "news_neutral_weight": 0.1,
                "news_positive_weight": 0.8,
                "news_negative_weight": 0.1,
                "company_relevance": 0.9,
                "company_emotion_indicator": 1,
                "company_neutral_weight": 0.1,
                "company_positive_weight": 0.8,
                "company_negative_weight": 0.1,
            }
            # 同一 batch 内故意重复，验证月内幂等键去重。
            rows.extend([payload, dict(payload)])
            index.extend([(code, available), (code, available)])
        return pd.DataFrame(
            rows,
            index=pd.MultiIndex.from_tuples(
                index,
                names=["order_book_id", "datetime"],
            ),
        )


class FakeRq:
    def __init__(self, news_api: FakeNewsApi):
        self.news = news_api


@dataclass
class FakeQuota:
    news_api: FakeNewsApi
    codes: list[str]
    records: list[tuple] = field(default_factory=list)

    def __post_init__(self):
        self.rq = FakeRq(self.news_api)

    def get_all_codes(self, _asset_type):
        return list(self.codes)

    def should_stop(self):
        return False

    def record(self, *args):
        self.records.append(args)
        return "INFO"

    def check_network_error(self, _exc):
        return False

    def is_quota_error(self, _exc):
        return False

    def handle_api_quota_error(self):
        return False


def _config(**overrides) -> dict:
    cfg = {
        "api": "news.get_stock_news",
        "start_year": 2024,
        "end_year": 2024,
        "start_date": "2024-08-01",
        "end_date": "2024-08-31",
        "asset_type": "CS",
        "batch_size": 2,
        "fields": NEWS_FIELDS,
        "dedup_keys": ["secu_code", "datetime", "news_id"],
        "refresh_open_month": True,
        "fail_on_empty_partition": True,
    }
    cfg.update(overrides)
    return cfg


def test_stock_news_fetch_is_month_bounded_batched_and_pit_marked():
    api = FakeNewsApi()
    quota = FakeQuota(api, ["000001.XSHE", "600000.XSHG", "000002.XSHE"])
    fetcher = RqFetcher(quota, RqStructurer())

    results = list(
        _fetch_stock_news_monthly(
            fetcher,
            "cn_cs_news_sentiment",
            _config(),
            years=[2024],
        )
    )

    assert len(results) == 1
    result = results[0]
    assert result.metadata["partition_filename"] == "2024-08.parquet"
    assert result.metadata["full_partition"] is True
    assert result.metadata["universe_size"] == 3
    assert result.metadata["pit_violation_count"] == 2
    assert len(result.df) == 3
    assert set(result.df["secu_code"]) == {"000001.SZ", "000002.SZ", "600000.SH"}
    assert result.df["pit_valid"].tolist().count(False) == 2
    assert str(result.df["news_id"].dtype) == "Int64"
    assert str(result.df["news_positive_weight"].dtype) == "Float64"
    assert str(result.df["title"].dtype) == "string"
    assert len(api.calls) == 2
    assert max(len(call["codes"]) for call in api.calls) == 2
    assert {call["start_date"] for call in api.calls} == {"2024-08-01"}
    assert {call["end_date"] for call in api.calls} == {"2024-08-31"}
    assert all(call["fields"] == NEWS_FIELDS for call in api.calls)
    assert len(quota.records) == 2


def test_stock_news_skips_closed_existing_month_without_api_call():
    api = FakeNewsApi()
    quota = FakeQuota(api, ["000001.XSHE"])
    fetcher = RqFetcher(quota, RqStructurer())
    cfg = _config(_existing_partition_files={"2024-08.parquet"})

    assert list(
        _fetch_stock_news_monthly(
            fetcher,
            "cn_cs_news_sentiment",
            cfg,
            years=[2024],
        )
    ) == []
    assert api.calls == []


def test_stock_news_refreshes_current_month_from_month_start():
    today = date.today()
    month_start = today.replace(day=1)
    api = FakeNewsApi()
    quota = FakeQuota(api, ["000001.XSHE"])
    fetcher = RqFetcher(quota, RqStructurer())
    cfg = _config(
        start_year=today.year,
        end_year=today.year,
        start_date=month_start.isoformat(),
        end_date=today.isoformat(),
        _existing_partition_files={f"{today.year:04d}-{today.month:02d}.parquet"},
    )

    results = list(
        _fetch_stock_news_monthly(
            fetcher,
            "cn_cs_news_sentiment",
            cfg,
            years=[today.year],
        )
    )

    assert len(results) == 1
    assert api.calls[0]["start_date"] == month_start.isoformat()
    assert api.calls[0]["end_date"] == today.isoformat()


def test_stock_news_rejects_all_market_empty_month():
    api = FakeNewsApi(empty=True)
    quota = FakeQuota(api, ["000001.XSHE", "600000.XSHG"])
    fetcher = RqFetcher(quota, RqStructurer())

    with pytest.raises(RuntimeError, match="全市场月份返回空结果"):
        list(
            _fetch_stock_news_monthly(
                fetcher,
                "cn_cs_news_sentiment",
                _config(),
                years=[2024],
            )
        )


@dataclass
class FakeStorage:
    cache_root: Path
    saves: list[dict] = field(default_factory=list)

    def save(self, frame, dataset, dedup_keys, **kwargs):
        self.saves.append(
            {
                "frame": frame.copy(),
                "dataset": dataset,
                "dedup_keys": list(dedup_keys),
                **kwargs,
            }
        )
        return len(frame)


class FakeFetcher:
    def __init__(self, result: FetchResult):
        self.result = result
        self.cfg = None

    def fetch(self, _name, cfg, **_kwargs):
        self.cfg = cfg
        yield self.result


def test_pipeline_replaces_one_month_atomically_and_passes_inventory(tmp_path):
    dataset = "cn_cs_news_sentiment"
    dataset_dir = tmp_path / dataset
    dataset_dir.mkdir()
    (dataset_dir / "2024-08.parquet").touch()
    frame = pd.DataFrame(
        {
            "secu_code": ["000001.SZ"],
            "datetime": [pd.Timestamp("2024-09-01")],
            "news_id": [1],
        }
    )
    result = FetchResult(
        frame,
        year=2024,
        dataset=dataset,
        metadata={
            "partition_filename": "2024-09.parquet",
            "full_partition": True,
        },
    )
    pipeline = object.__new__(RqPipeline)
    pipeline.cfg = {
        "datasets": {
            dataset: {
                "mode": "custom",
                "custom_handler": "fetch_stock_news_monthly",
                "partition_granularity": "month",
                "partition_pattern": "{year}-{month}.parquet",
                "date_col": "datetime",
                "dedup_keys": ["secu_code", "datetime", "news_id"],
            }
        },
        "defaults": {},
    }
    pipeline.storage = FakeStorage(tmp_path)
    pipeline.fetcher = FakeFetcher(result)
    pipeline._register_declaration = lambda *_args: None

    summary = pipeline.run_dataset(dataset)

    assert summary == {"dataset": dataset, "rows": 1}
    assert pipeline.fetcher.cfg["_existing_partition_files"] == {
        "2024-08.parquet"
    }
    assert pipeline.storage.saves[0]["filename"] == "2024-09.parquet"
    assert pipeline.storage.saves[0]["write_mode"] == "replace"


def test_monthly_update_never_forces_all_historical_partitions(monkeypatch):
    dataset = "cn_cs_news_sentiment"
    pipeline = object.__new__(RqPipeline)
    pipeline.resolve_dataset_config = lambda _name: {
        "mode": "custom",
        "partition_granularity": "month",
        "start_year": 2024,
        "end_year": date.today().year,
    }
    calls = []

    def fake_run(name, **kwargs):
        calls.append((name, kwargs))
        return {"dataset": name, "rows": 0}

    monkeypatch.setattr(pipeline, "run_dataset", fake_run)

    pipeline.update_dataset(dataset)

    assert calls == [
        (
            dataset,
            {"years": list(range(2024, date.today().year + 1))},
        )
    ]

