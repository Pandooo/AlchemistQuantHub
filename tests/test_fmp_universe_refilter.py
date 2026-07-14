"""FMP us_acs 三数据集 universe 重筛事务回归。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from data.pipeline.sources.fmp.refilter import (
    apply_us_acs_refilter_plan,
    build_us_acs_refilter_plan,
    load_us_acs_refilter_plan,
    sha256_file,
    write_us_acs_refilter_plan,
)


def _make_raw(root: Path, *, orphan: bool = False) -> None:
    info_dir = root / "us_acs_info"
    eod_dir = root / "us_acs_eod"
    cap_dir = root / "us_acs_mkt_cap"
    for directory in (info_dir, eod_dir, cap_dir):
        directory.mkdir(parents=True)

    pd.DataFrame(
        {
            "symbol": ["AAPL", "BCM", "CBX"],
            "companyName": [
                "Apple Inc.",
                "iPath Pure Beta Broad Commodity ETN",
                "IEX Test Common Stock ZXIET",
            ],
            "isEtf": [False, False, False],
            "isFund": [False, False, False],
            "exchangeShortName": ["NASDAQ", "AMEX", "NYSE"],
            "universe_source": ["fixture", "fixture", "fixture"],
        }
    ).to_parquet(info_dir / "snapshot.parquet", index=False)

    symbols = ["AAPL", "BCM", "CBX"] + (["ORPHAN"] if orphan else [])
    dates = pd.to_datetime(["2020-01-02"] * len(symbols))
    pd.DataFrame(
        {
            "symbol": symbols,
            "date": dates,
            "open": list(range(1, len(symbols) + 1)),
            "close": list(range(11, 11 + len(symbols))),
        }
    ).to_parquet(eod_dir / "2020.parquet", index=False)
    pd.DataFrame(
        {
            "symbol": symbols,
            "date": dates,
            "marketCap": list(range(101, 101 + len(symbols))),
        }
    ).to_parquet(cap_dir / "2020.parquet", index=False)


def _archive(path: Path) -> str:
    path.write_bytes(b"immutable original provider archive")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_refilter_plan_is_raw_read_only_and_apply_is_idempotent(tmp_path: Path):
    raw_root = tmp_path / "raw" / "fmp"
    _make_raw(raw_root)
    archive = tmp_path / "us_abcm_fmp_raw_2005_2026.tar.gz"
    archive_sha = _archive(archive)
    before = {
        path.relative_to(raw_root).as_posix(): (sha256_file(path), path.stat().st_mtime_ns)
        for path in raw_root.rglob("*.parquet")
    }

    plan = build_us_acs_refilter_plan(
        cache_root=raw_root,
        etf_reference={"BCM": ("IPATHPUREBETABROADCOMMODITYETN",)},
        backup_archive_name=archive.name,
        backup_archive_sha256=archive_sha,
        operation_id="fixture-operation",
    )
    assert plan["blockers"] == []
    assert plan["universe"]["before_symbols"] == 3
    assert plan["universe"]["after_symbols"] == 1
    assert before == {
        path.relative_to(raw_root).as_posix(): (sha256_file(path), path.stat().st_mtime_ns)
        for path in raw_root.rglob("*.parquet")
    }

    plan_path = write_us_acs_refilter_plan(tmp_path / "plan.json", plan)
    journal_root = tmp_path / "journals"
    first = apply_us_acs_refilter_plan(
        plan_path=plan_path,
        cache_root=raw_root,
        source_archive=archive,
        expected_archive_sha256=archive_sha,
        journal_root=journal_root,
    )
    assert first["status"] == "committed"
    assert archive.read_bytes() == b"immutable original provider archive"
    for relative in (
        "us_acs_info/snapshot.parquet",
        "us_acs_eod/2020.parquet",
        "us_acs_mkt_cap/2020.parquet",
    ):
        frame = pd.read_parquet(raw_root / relative)
        assert frame["symbol"].tolist() == ["AAPL"]

    audit_path = raw_root / first["audit_manifest"]
    assert audit_path.is_file()
    output_hashes = {
        relative: sha256_file(raw_root / relative)
        for relative in (
            "us_acs_info/snapshot.parquet",
            "us_acs_eod/2020.parquet",
            "us_acs_mkt_cap/2020.parquet",
        )
    }
    second = apply_us_acs_refilter_plan(
        plan_path=plan_path,
        cache_root=raw_root,
        source_archive=archive,
        expected_archive_sha256=archive_sha,
        journal_root=journal_root,
    )
    assert second["status"] == "committed"
    assert output_hashes == {
        relative: sha256_file(raw_root / relative)
        for relative in output_hashes
    }


def test_refilter_plan_blocks_orphan_symbols(tmp_path: Path):
    raw_root = tmp_path / "raw" / "fmp"
    _make_raw(raw_root, orphan=True)
    plan = build_us_acs_refilter_plan(
        cache_root=raw_root,
        etf_reference={"BCM": ("IPATHPUREBETABROADCOMMODITYETN",)},
        backup_archive_name="archive.tar.gz",
        backup_archive_sha256="a" * 64,
        operation_id="orphan-operation",
    )
    assert any(blocker.startswith("orphan_symbols:") for blocker in plan["blockers"])
    plan_path = write_us_acs_refilter_plan(tmp_path / "plan.json", plan)
    with pytest.raises(ValueError, match="blocker"):
        load_us_acs_refilter_plan(plan_path)


def test_refilter_plan_tamper_is_rejected(tmp_path: Path):
    raw_root = tmp_path / "raw" / "fmp"
    _make_raw(raw_root)
    plan = build_us_acs_refilter_plan(
        cache_root=raw_root,
        etf_reference={"BCM": ("IPATHPUREBETABROADCOMMODITYETN",)},
        backup_archive_name="archive.tar.gz",
        backup_archive_sha256="a" * 64,
        operation_id="tamper-operation",
    )
    plan["universe"]["after_symbols"] = 999
    plan_path = write_us_acs_refilter_plan(tmp_path / "plan.json", plan)
    with pytest.raises(ValueError, match="plan SHA"):
        load_us_acs_refilter_plan(plan_path)

