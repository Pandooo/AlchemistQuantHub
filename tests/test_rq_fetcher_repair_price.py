"""RQData 点状 repair bundle：联网 fetch、离线流式事务 apply 与 COW overlay。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "agent" / "skills" / "data" / "ricequant" / "scripts"
SCRIPT = SCRIPTS / "rq_fetcher.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import rq_fetcher as rf  # noqa: E402, I001


FIELDS = list(rf._REPAIR_PRICE_FIELDS)
CORE_FIELDS = list(rf._REPAIR_PRICE_CORE_FIELDS)


def _row(code: str, stamp: str, value: float) -> dict:
    return {
        "secu_code": code,
        "datetime": pd.Timestamp(stamp),
        "open": value,
        "high": value + 0.2,
        "low": value - 0.2,
        "close": value + 0.1,
        "volume": 100.0,
        "total_turnover": value * 100.0,
        "num_trades": 1.0,
    }


@pytest.fixture
def isolated_raw(tmp_path, monkeypatch):
    cache_root = tmp_path / "raw" / "ricequant"
    dataset_dir = cache_root / "cn_cs_quote_1m"
    dataset_dir.mkdir(parents=True)
    progress_dir = tmp_path / "logs" / ".progress"
    monkeypatch.setattr(rf, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(rf, "PROGRESS_DIR", progress_dir)
    monkeypatch.setattr(rf, "_rq", None)
    return dataset_dir, progress_dir


def _write_annual(path: Path) -> pd.DataFrame:
    old = pd.DataFrame(
        [
            _row("600001.SH", "2020-01-02 09:31", 0.0),
            _row("600001.SH", "2020-01-02 09:32", 0.0),
            _row("600002.SH", "2020-01-02 09:31", 20.0),
            _row("600002.SH", "2020-01-03 09:31", 0.0),
            _row("600003.SH", "2020-01-03 09:31", 30.0),
        ]
    )
    old.to_parquet(path, index=False)
    return old


class FakeRq:
    def __init__(self):
        self.calls: list[dict] = []

    def get_price(self, **kwargs):
        self.calls.append(kwargs)
        day = kwargs["start_date"]
        rows = []
        index = []
        for offset, rq_code in enumerate(kwargs["order_book_ids"]):
            base = 101.0 + offset
            for minute in (31, 32):
                index.append((rq_code, pd.Timestamp(f"{day} 09:{minute}")))
                rows.append(
                    {
                        "open": base,
                        "high": base + 0.2,
                        "low": base - 0.2,
                        "close": base + 0.1,
                        "volume": 100.0,
                        "total_turnover": base * 100.0,
                        "num_trades": 1.0,
                    }
                )
        frame = pd.DataFrame(
            rows,
            index=pd.MultiIndex.from_tuples(index, names=["order_book_id", "datetime"]),
        )
        return frame


def _patch_api(monkeypatch, fake: FakeRq) -> None:
    monkeypatch.setattr(rf, "_init_rq", lambda: fake)
    monkeypatch.setattr(rf, "_check_quota_before", lambda: ("INFO", 10**9))
    monkeypatch.setattr(rf, "_record_quota", lambda *args, **kwargs: "INFO")


def test_repair_price_targets_days_and_writes_once_per_year(isolated_raw, tmp_path, monkeypatch):
    dataset_dir, progress_dir = isolated_raw
    old = _write_annual(dataset_dir / "2020.parquet")
    inventory = tmp_path / "repair.csv"
    pd.DataFrame(
        {
            "date": ["2020-01-02", "2020-01-03"],
            "secu_code": ["600001.SH", "600002.SH"],
        }
    ).to_csv(inventory, index=False)

    fake = FakeRq()
    _patch_api(monkeypatch, fake)
    real_write = rf._write_repair_price_year
    writes = []

    def counted_write(path, frame):
        writes.append(path)
        return real_write(path, frame)

    monkeypatch.setattr(rf, "_write_repair_price_year", counted_write)
    result = rf.repair_price_from_inventory(inventory, batch_size=10)

    assert len(fake.calls) == 2
    assert {call["start_date"] for call in fake.calls} == {"2020-01-02", "2020-01-03"}
    assert all(call["start_date"] == call["end_date"] for call in fake.calls)
    assert all(call["frequency"] == "1m" for call in fake.calls)
    assert all(call["adjust_type"] == "none" for call in fake.calls)
    assert all(call["skip_suspended"] is False for call in fake.calls)
    assert all(call["fields"] == CORE_FIELDS for call in fake.calls)
    assert writes == [dataset_dir / "2020.parquet"]

    repaired = pd.read_parquet(dataset_dir / "2020.parquet")
    assert not repaired.duplicated(["secu_code", "datetime"]).any()
    target = repaired[
        repaired["secu_code"].eq("600001.SH")
        & repaired["datetime"].dt.normalize().eq(pd.Timestamp("2020-01-02"))
    ]
    assert len(target) == 2
    assert target["close"].gt(100).all()
    untouched = repaired[
        repaired["secu_code"].eq("600003.SH")
        & repaired["datetime"].eq(pd.Timestamp("2020-01-03 09:31"))
    ].iloc[0]
    assert untouched["close"] == old.iloc[-1]["close"]

    progress = pd.read_json(progress_dir / "cn_cs_quote_1m.repair_price.json", typ="series")
    assert set(progress["completed_stock_days"]) == {
        "2020-01-02|600001.SH",
        "2020-01-03|600002.SH",
    }
    assert result["year_stats"]["2020"]["changed_keys"] >= 2
    assert result["year_stats"]["2020"]["sample_changed_values"]

    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("completed repair 不应初始化 API"))
    second = rf.repair_price_from_inventory(inventory)
    assert second["pending_stock_days"] == 0


def test_repair_price_dry_run_never_initializes_or_writes(isolated_raw, tmp_path, monkeypatch):
    dataset_dir, progress_dir = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    _write_annual(year_path)
    before = year_path.read_bytes()
    inventory = tmp_path / "repair.parquet"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_parquet(inventory)
    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("dry-run 不应初始化 API"))
    monkeypatch.setattr(rf, "_write_repair_price_year", lambda *args: pytest.fail("dry-run 不应写 raw"))

    result = rf.repair_price_from_inventory(inventory, dry_run=True)

    assert result["pending_stock_days"] == 1
    assert year_path.read_bytes() == before
    assert not progress_dir.exists()


def test_repair_price_annual_symlink_is_copy_on_write(isolated_raw, tmp_path, monkeypatch):
    dataset_dir, _ = isolated_raw
    shared = tmp_path / "shared" / "2020.parquet"
    shared.parent.mkdir()
    _write_annual(shared)
    shared_before = shared.read_bytes()
    personal_year = dataset_dir / "2020.parquet"
    personal_year.symlink_to(shared)
    inventory = tmp_path / "repair.csv"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_csv(
        inventory,
        index=False,
    )
    fake = FakeRq()
    _patch_api(monkeypatch, fake)

    rf.repair_price_from_inventory(inventory)

    assert shared.read_bytes() == shared_before
    assert not personal_year.is_symlink()
    repaired = pd.read_parquet(personal_year)
    assert repaired.loc[repaired["secu_code"].eq("600001.SH"), "close"].gt(100).all()


def test_repair_price_refuses_dataset_directory_symlink(tmp_path, monkeypatch):
    shared_dataset = tmp_path / "shared" / "cn_cs_quote_1m"
    shared_dataset.mkdir(parents=True)
    _write_annual(shared_dataset / "2020.parquet")
    cache_root = tmp_path / "personal" / "raw" / "ricequant"
    cache_root.mkdir(parents=True)
    (cache_root / "cn_cs_quote_1m").symlink_to(shared_dataset, target_is_directory=True)
    monkeypatch.setattr(rf, "CACHE_ROOT", cache_root)
    monkeypatch.setattr(rf, "PROGRESS_DIR", tmp_path / "progress")
    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("symlink guard 前不得初始化 API"))
    inventory = tmp_path / "repair.csv"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_csv(
        inventory,
        index=False,
    )

    with pytest.raises(RuntimeError, match="目录级 symlink"):
        rf.repair_price_from_inventory(inventory, dry_run=True)


def test_repair_price_rejects_missing_requested_stock_day_before_write(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, progress_dir = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    _write_annual(year_path)
    before = year_path.read_bytes()
    inventory = tmp_path / "repair.csv"
    pd.DataFrame(
        {
            "date": ["2020-01-02", "2020-01-02"],
            "secu_code": ["600001.SH", "600002.SH"],
        }
    ).to_csv(inventory, index=False)

    fake = FakeRq()

    def missing_one(**kwargs):
        narrowed = dict(kwargs)
        narrowed["order_book_ids"] = kwargs["order_book_ids"][:1]
        return FakeRq().get_price(**narrowed)

    fake.get_price = missing_one
    _patch_api(monkeypatch, fake)
    monkeypatch.setattr(rf, "_write_repair_price_year", lambda *args: pytest.fail("校验失败前不得写 raw"))

    with pytest.raises(RuntimeError, match="请求股日无任何 bar"):
        rf.repair_price_from_inventory(inventory, batch_size=10)
    assert year_path.read_bytes() == before
    assert not progress_dir.exists()


def test_repair_price_write_failure_does_not_commit_progress(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, progress_dir = isolated_raw
    _write_annual(dataset_dir / "2020.parquet")
    inventory = tmp_path / "repair.csv"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_csv(
        inventory,
        index=False,
    )
    _patch_api(monkeypatch, FakeRq())
    monkeypatch.setattr(
        rf,
        "_write_repair_price_year",
        lambda *args: (_ for _ in ()).throw(OSError("synthetic write failure")),
    )

    with pytest.raises(OSError, match="synthetic write failure"):
        rf.repair_price_from_inventory(inventory)
    assert not progress_dir.exists()


def test_repair_price_rejects_any_preexisting_year_duplicate_before_api(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, progress_dir = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    old = _write_annual(year_path)
    pd.concat([old, old.iloc[[-1]]], ignore_index=True).to_parquet(year_path, index=False)
    before = year_path.read_bytes()
    inventory = tmp_path / "repair.csv"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_csv(
        inventory,
        index=False,
    )
    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("年度重复 gate 前不得初始化 API"))

    with pytest.raises(RuntimeError, match="全年度主键重复"):
        rf.repair_price_from_inventory(inventory)
    assert year_path.read_bytes() == before
    assert not progress_dir.exists()


def test_repair_price_post_validation_failure_rolls_back(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, progress_dir = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    _write_annual(year_path)
    before = year_path.read_bytes()
    inventory = tmp_path / "repair.csv"
    pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.SH"]}).to_csv(
        inventory,
        index=False,
    )
    _patch_api(monkeypatch, FakeRq())
    monkeypatch.setattr(
        rf,
        "_validate_repair_price_year_file",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("synthetic post failure")),
    )

    with pytest.raises(RuntimeError, match="写后验证失败，已原子回滚"):
        rf.repair_price_from_inventory(inventory)
    assert year_path.read_bytes() == before
    assert not progress_dir.exists()
    assert not list(dataset_dir.glob("*.repair-backup"))


def test_repair_price_post_gate_detects_fresh_value_mismatch(isolated_raw):
    dataset_dir, _ = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    old = _write_annual(year_path)
    fresh = old.loc[
        old["secu_code"].eq("600001.SH")
        & old["datetime"].dt.normalize().eq(pd.Timestamp("2020-01-02"))
    ].copy()
    fresh["close"] = 999.0

    with pytest.raises(RuntimeError, match="fresh 值未精确覆盖"):
        rf._validate_repair_price_year_file(year_path, fresh, label="synthetic 写后")


@pytest.mark.parametrize(
    "inventory",
    [
        pd.DataFrame({"date": ["bad"], "secu_code": ["600001.SH"]}),
        pd.DataFrame({"date": ["2020-01-02"], "secu_code": ["600001.BAD"]}),
        pd.DataFrame(
            {
                "date": ["2020-01-02", "2020-01-02"],
                "secu_code": ["600001.SH", "600001.SH"],
            }
        ),
    ],
)
def test_repair_price_inventory_is_strict(tmp_path, inventory):
    path = tmp_path / "bad.csv"
    inventory.to_csv(path, index=False)
    with pytest.raises(ValueError):
        rf._load_repair_price_inventory(path)


def test_repair_price_help_documents_fixed_contract():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "repair-price", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "date,secu_code" in proc.stdout
    assert "get_price" in proc.stdout
    assert "1m" in proc.stdout
    assert "不初始化 API" in proc.stdout


def _make_raw_overlay_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    mount = tmp_path / "lakebasedata"
    shared_raw = mount / "data" / "raw"
    shared_dataset = shared_raw / "ricequant" / "cn_cs_quote_1m"
    shared_dataset.mkdir(parents=True)
    (shared_raw / "README.md").write_text("shared raw\n", encoding="utf-8")
    (shared_raw / "gild").mkdir()
    shared_ricequant = shared_raw / "ricequant"
    (shared_ricequant / "README.md").write_text("ricequant\n", encoding="utf-8")
    (shared_ricequant / "FIELD_INDEX.md").write_text("fields\n", encoding="utf-8")
    (shared_ricequant / "cn_cs_quote_1d").mkdir()
    (shared_dataset / "README.md").write_text("quote 1m\n", encoding="utf-8")
    (shared_dataset / "2012.parquet").write_bytes(b"annual-2012")
    (shared_dataset / "2013.parquet").write_bytes(b"annual-2013")
    (shared_dataset / ".daily_parts").mkdir()

    personal_parent = mount / "panyue" / "aqh-data"
    personal_parent.mkdir(parents=True)
    return mount, shared_raw, personal_parent / "raw"


def _shared_file_snapshot(shared_raw: Path) -> dict[str, tuple[bytes, int]]:
    return {
        str(path.relative_to(shared_raw)): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in shared_raw.rglob("*")
        if path.is_file()
    }


def test_prepare_repair_overlay_is_relative_dry_run_idempotent_and_mount_portable(
    tmp_path,
):
    mount, shared_raw, personal_raw = _make_raw_overlay_fixture(tmp_path)
    shared_before = _shared_file_snapshot(shared_raw)

    dry = rf.prepare_repair_price_overlay(shared_raw, personal_raw, dry_run=True)
    assert dry["summary"] == {"mkdir": 3, "symlink": 8, "noop": 0}
    assert dry["applied"] == {"mkdir": 0, "symlink": 0}
    assert not personal_raw.exists()
    assert _shared_file_snapshot(shared_raw) == shared_before

    first = rf.prepare_repair_price_overlay(shared_raw, personal_raw)
    personal_ricequant = personal_raw / "ricequant"
    personal_dataset = personal_ricequant / "cn_cs_quote_1m"
    for required_dir in (personal_raw, personal_ricequant, personal_dataset):
        assert required_dir.is_dir()
        assert not required_dir.is_symlink()
    expected_links = (
        personal_raw / "README.md",
        personal_raw / "gild",
        personal_ricequant / "README.md",
        personal_ricequant / "FIELD_INDEX.md",
        personal_ricequant / "cn_cs_quote_1d",
        personal_dataset / "README.md",
        personal_dataset / "2012.parquet",
        personal_dataset / "2013.parquet",
    )
    # .daily_parts 不共享，repair 只对 README/年度文件逐文件 COW。
    assert not (personal_dataset / ".daily_parts").exists()
    assert first["applied"] == {"mkdir": 3, "symlink": len(expected_links)}
    for link in expected_links:
        assert link.is_symlink()
        assert not os.path.isabs(os.readlink(link))
        assert link.resolve().is_dir() or link.resolve().is_file()
    assert _shared_file_snapshot(shared_raw) == shared_before

    targets_before = {str(link): os.readlink(link) for link in expected_links}
    second = rf.prepare_repair_price_overlay(shared_raw, personal_raw)
    assert second["applied"] == {"mkdir": 0, "symlink": 0}
    assert second["summary"]["noop"] == 11
    assert {str(link): os.readlink(link) for link in expected_links} == targets_before

    # 同一树从 ECS 的 /lakebasedata 切到 Pod 的 /lakebase 后链接仍可解析。
    moved_mount = tmp_path / "lakebase"
    mount.rename(moved_mount)
    moved_personal = moved_mount / "panyue" / "aqh-data" / "raw"
    assert (moved_personal / "gild").is_dir()
    assert (
        moved_personal
        / "ricequant"
        / "cn_cs_quote_1m"
        / "2012.parquet"
    ).read_bytes() == b"annual-2012"


def test_prepare_repair_overlay_conflict_is_fail_closed_before_any_write(tmp_path):
    _, shared_raw, personal_raw = _make_raw_overlay_fixture(tmp_path)
    rf.prepare_repair_price_overlay(shared_raw, personal_raw)

    missing_link = personal_raw / "README.md"
    missing_link.unlink()
    conflict = personal_raw / "ricequant" / "cn_cs_quote_1m" / "2013.parquet"
    conflict.unlink()
    conflict.write_bytes(b"personal-conflict")

    with pytest.raises(RuntimeError, match="非 symlink 冲突"):
        rf.prepare_repair_price_overlay(shared_raw, personal_raw)
    assert not missing_link.exists()
    assert conflict.read_bytes() == b"personal-conflict"


def test_prepare_repair_overlay_rejects_absolute_link_and_directory_symlink(tmp_path):
    _, shared_raw, personal_raw = _make_raw_overlay_fixture(tmp_path)
    personal_raw.mkdir()
    personal_ricequant = personal_raw / "ricequant"
    personal_ricequant.symlink_to(shared_raw / "ricequant", target_is_directory=True)
    with pytest.raises(RuntimeError, match="必须是真目录"):
        rf.prepare_repair_price_overlay(shared_raw, personal_raw, dry_run=True)

    personal_ricequant.unlink()
    personal_ricequant.mkdir()
    personal_dataset = personal_ricequant / "cn_cs_quote_1m"
    personal_dataset.mkdir()
    source = shared_raw / "ricequant" / "cn_cs_quote_1m" / "2012.parquet"
    (personal_dataset / "2012.parquet").symlink_to(source)
    with pytest.raises(RuntimeError, match="绝对 symlink"):
        rf.prepare_repair_price_overlay(shared_raw, personal_raw, dry_run=True)


def test_prepare_repair_overlay_rejects_personal_parent_resolving_into_shared(tmp_path):
    _, shared_raw, _ = _make_raw_overlay_fixture(tmp_path)
    escaped_parent = tmp_path / "looks-personal"
    escaped_parent.symlink_to(shared_raw, target_is_directory=True)
    escaped_raw = escaped_parent / "new-personal-raw"

    with pytest.raises(ValueError, match="互不包含"):
        rf.prepare_repair_price_overlay(shared_raw, escaped_raw)
    assert not (shared_raw / "new-personal-raw").exists()


def test_prepare_repair_overlay_help_documents_roots_plan_and_zero_write():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "prepare-repair-overlay", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0
    assert "--shared-raw-root" in proc.stdout
    assert "--personal-raw-root" in proc.stdout
    assert "--dry-run" in proc.stdout
    assert "相对 symlink" in proc.stdout


class CoreOnlyPatchRq:
    """旧年份 get_price：停牌股空返回，且官方不提供 num_trades。"""

    def __init__(self):
        self.calls: list[dict] = []

    def get_price(self, **kwargs):
        self.calls.append(kwargs)
        day = kwargs["start_date"]
        rows = []
        index = []
        for offset, rq_code in enumerate(kwargs["order_book_ids"]):
            if rq_code == "600817.XSHG":
                continue
            base = 111.0 + offset
            for minute in (31, 32):
                index.append((rq_code, pd.Timestamp(f"{day} 09:{minute}")))
                rows.append({
                    "open": base,
                    "high": base + 0.2,
                    "low": base - 0.2,
                    "close": base + 0.1,
                    "volume": 100.0,
                    "total_turnover": base * 100.0,
                })
        if not rows:
            return pd.DataFrame()
        return pd.DataFrame(
            rows,
            index=pd.MultiIndex.from_tuples(
                index,
                names=["order_book_id", "datetime"],
            ),
        )


def _write_multirow_annual(path: Path, year: int = 2020) -> pd.DataFrame:
    frame = pd.DataFrame([
        _row("600001.SH", f"{year}-01-02 09:31", 0.0),
        _row("600001.SH", f"{year}-01-02 09:32", 0.0),
        _row("600002.SH", f"{year}-01-02 09:31", 20.0),
        _row("600817.SH", f"{year}-01-02 09:31", 7.0),
        _row("600817.SH", f"{year}-01-02 09:32", 7.0),
        _row("600900.SH", f"{year}-01-03 09:31", 30.0),
    ]).sort_values(["secu_code", "datetime"]).reset_index(drop=True)
    table = rf.pa.Table.from_pandas(frame, preserve_index=False)
    rf.pq.write_table(table, path, compression="snappy", row_group_size=2)
    assert rf.pq.ParquetFile(path).num_row_groups == 3
    return frame


def _fetch_test_patch(tmp_path: Path, monkeypatch, inventory: pd.DataFrame):
    inventory_path = tmp_path / "inventory.csv"
    inventory.to_csv(inventory_path, index=False)
    patch_path = tmp_path / "repair.parquet"
    fake = CoreOnlyPatchRq()
    _patch_api(monkeypatch, fake)
    result = rf.fetch_repair_patch(inventory_path, patch_path)
    manifest_path = Path(result["manifest"])
    return fake, inventory_path, patch_path, manifest_path


def _refresh_patch_manifest(patch_path: Path, manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text("utf-8"))
    manifest["patch"]["sha256"] = hashlib.sha256(patch_path.read_bytes()).hexdigest()
    manifest["patch"]["rows"] = rf.pq.ParquetFile(patch_path).metadata.num_rows
    manifest["patch"]["schema"] = rf._arrow_schema_contract(rf.pq.read_schema(patch_path))
    manifest_path.write_bytes(json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
    return manifest


def _patch_inventory(year: int = 2020) -> pd.DataFrame:
    return pd.DataFrame({
        "date": [f"{year}-01-02", f"{year}-01-02"],
        "secu_code": ["600001.SH", "600817.SH"],
        "allow_empty": [False, True],
    })


def test_fetch_repair_patch_writes_only_bundle_with_explicit_delete_only(
    tmp_path,
    monkeypatch,
):
    raw_root = tmp_path / "must-not-be-created" / "ricequant"
    monkeypatch.setattr(rf, "CACHE_ROOT", raw_root)
    fake, _, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )

    assert not raw_root.exists()
    assert len(fake.calls) == 1
    assert fake.calls[0]["fields"] == CORE_FIELDS
    assert fake.calls[0]["skip_suspended"] is False
    patch = pd.read_parquet(patch_path)
    assert set(patch["secu_code"]) == {"600001.SH"}
    assert patch["num_trades"].eq(0.0).all()
    manifest = json.loads(manifest_path.read_text("utf-8"))
    assert manifest["api_contract"]["requested_fields"] == CORE_FIELDS
    assert manifest["api_contract"]["skip_suspended"] is False
    assert manifest["patch"]["sha256"] == hashlib.sha256(patch_path.read_bytes()).hexdigest()
    assert manifest["empty_stock_days"] == [
        {"date": "2020-01-02", "secu_code": "600817.SH"}
    ]
    assert manifest["synthetic_fields"]["num_trades"]["fill_value"] == 0.0
    assert manifest["synthetic_fields"]["num_trades"]["stock_days"] == [
        "2020-01-02|600001.SH"
    ]


def test_fetch_repair_patch_empty_without_allow_empty_is_hard_failure(
    tmp_path,
    monkeypatch,
):
    inventory = pd.DataFrame({
        "date": ["2020-01-02"],
        "secu_code": ["600817.SH"],
        "allow_empty": [False],
    })
    inventory_path = tmp_path / "inventory.csv"
    inventory.to_csv(inventory_path, index=False)
    patch_path = tmp_path / "repair.parquet"
    _patch_api(monkeypatch, CoreOnlyPatchRq())

    with pytest.raises(RuntimeError, match="非 allow_empty"):
        rf.fetch_repair_patch(inventory_path, patch_path)
    assert not patch_path.exists()
    assert not rf._repair_patch_manifest_path(patch_path).exists()


def test_apply_repair_patch_is_offline_multirowgroup_and_delete_only(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, progress_dir = isolated_raw
    _write_multirow_annual(dataset_dir / "2020.parquet")
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )
    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("apply 不得初始化 API"))

    result = rf.apply_repair_patch(
        patch_path,
        inventory_path,
        manifest_path=manifest_path,
        dataset_dir=dataset_dir,
    )

    repaired = pd.read_parquet(dataset_dir / "2020.parquet")
    repaired_day = repaired["datetime"].dt.normalize().eq(pd.Timestamp("2020-01-02"))
    assert not repaired.loc[repaired_day, "secu_code"].eq("600817.SH").any()
    normal = repaired.loc[repaired_day & repaired["secu_code"].eq("600001.SH")]
    assert len(normal) == 2
    assert normal["close"].gt(100).all()
    assert result["year_stats"]["2020"] == {
        "input_rows": 6,
        "deleted_rows": 4,
        "inserted_rows": 2,
        "output_rows": 4,
        "deleted_by_stock_day": {
            "2020-01-02|600001.SH": 2,
            "2020-01-02|600817.SH": 2,
        },
    }
    assert list(progress_dir.glob("*.apply_repair_patch.*.json"))


def test_apply_repair_patch_delete_only_is_idempotent_on_rerun(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, _ = isolated_raw
    _write_multirow_annual(dataset_dir / "2020.parquet")
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )
    first = rf.apply_repair_patch(
        patch_path,
        inventory_path,
        manifest_path=manifest_path,
        dataset_dir=dataset_dir,
    )
    after_first = pd.read_parquet(dataset_dir / "2020.parquet")

    second = rf.apply_repair_patch(
        patch_path,
        inventory_path,
        manifest_path=manifest_path,
        dataset_dir=dataset_dir,
    )
    after_second = pd.read_parquet(dataset_dir / "2020.parquet")

    pd.testing.assert_frame_equal(after_first, after_second, check_exact=True)
    assert first["year_stats"]["2020"]["deleted_by_stock_day"][
        "2020-01-02|600817.SH"
    ] == 2
    assert second["year_stats"]["2020"]["deleted_by_stock_day"][
        "2020-01-02|600817.SH"
    ] == 0


def test_apply_repair_patch_still_rejects_missing_existing_for_nonempty_patch(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, _ = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    existing = _write_multirow_annual(year_path)
    existing = existing.loc[~existing["secu_code"].eq("600001.SH")]
    rf.pq.write_table(
        rf.pa.Table.from_pandas(existing, preserve_index=False),
        year_path,
        compression="snappy",
        row_group_size=2,
    )
    before = year_path.read_bytes()
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )

    with pytest.raises(RuntimeError, match="跨年度事务失败") as caught:
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
        )
    assert "待修股日在现有 raw 无任何行" in str(caught.value.__cause__)
    assert year_path.read_bytes() == before


def test_apply_repair_patch_rejects_sha_tamper_extra_row_and_missing_stock_day(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, _ = isolated_raw
    _write_multirow_annual(dataset_dir / "2020.parquet")
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )
    original_patch = patch_path.read_bytes()
    original_manifest = manifest_path.read_bytes()

    patch_path.write_bytes(original_patch + b"tampered")
    with pytest.raises(ValueError, match="sha256"):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
        )

    patch_path.write_bytes(original_patch)
    manifest_path.write_bytes(original_manifest)
    patch = pd.read_parquet(patch_path)
    extra = patch.iloc[[0]].copy()
    extra["secu_code"] = "600999.SH"
    pd.concat([patch, extra], ignore_index=True).to_parquet(patch_path, index=False)
    _refresh_patch_manifest(patch_path, manifest_path)
    with pytest.raises(ValueError, match="额外股日"):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
        )

    patch_path.write_bytes(original_patch)
    manifest_path.write_bytes(original_manifest)
    empty_patch = rf._normalize_repair_patch_output_schema(
        pd.read_parquet(patch_path).iloc[0:0]
    )
    empty_patch.to_parquet(patch_path, index=False)
    _refresh_patch_manifest(patch_path, manifest_path)
    with pytest.raises(ValueError, match="缺非 allow_empty"):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
        )


def test_apply_repair_patch_rejects_manifest_scope_expansion_against_inventory(
    isolated_raw,
    tmp_path,
    monkeypatch,
):
    dataset_dir, _ = isolated_raw
    year_path = dataset_dir / "2020.parquet"
    _write_multirow_annual(year_path)
    before = year_path.read_bytes()
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )
    manifest = json.loads(manifest_path.read_text("utf-8"))
    # 保持行数、patch 和 patch SHA 不变，仅把原 delete-only 股日换成额外股日，
    # 并同步重算 manifest 自哈希；外部 inventory 必须阻断这种 scope 扩张。
    manifest["requested_stock_days"][1] = {
        "date": "2020-01-02",
        "secu_code": "600900.SH",
        "allow_empty": True,
    }
    manifest["empty_stock_days"] = [
        {"date": "2020-01-02", "secu_code": "600900.SH"}
    ]
    manifest["scope_sha256"] = rf._repair_scope_sha256(
        manifest["requested_stock_days"]
    )
    manifest_path.write_bytes(
        json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    )

    with pytest.raises(ValueError, match="外部 inventory"):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset_dir,
        )
    assert year_path.read_bytes() == before


def test_same_repair_patch_applies_to_two_independent_copies(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(rf, "PROGRESS_DIR", tmp_path / "progress")
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        _patch_inventory(),
    )
    copies = []
    for name in ("local", "cloud"):
        dataset = tmp_path / name / "raw" / "ricequant" / "cn_cs_quote_1m"
        dataset.mkdir(parents=True)
        _write_multirow_annual(dataset / "2020.parquet")
        copies.append(dataset)
    monkeypatch.setattr(rf, "_init_rq", lambda: pytest.fail("apply 不得初始化 API"))

    for dataset in copies:
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset,
        )

    local = pd.read_parquet(copies[0] / "2020.parquet")
    cloud = pd.read_parquet(copies[1] / "2020.parquet")
    pd.testing.assert_frame_equal(local, cloud, check_exact=True)
    assert len(list((tmp_path / "progress").glob("*.json"))) == 2


def test_apply_repair_patch_rolls_back_all_years_if_later_year_fails(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(rf, "PROGRESS_DIR", tmp_path / "progress")
    inventory = pd.concat([_patch_inventory(2020), _patch_inventory(2021)], ignore_index=True)
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        inventory,
    )
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    for year in (2020, 2021):
        _write_multirow_annual(dataset / f"{year}.parquet", year)
    before = {year: (dataset / f"{year}.parquet").read_bytes() for year in (2020, 2021)}
    real_validate = rf._validate_repair_price_year_file

    def fail_later(path, *args, **kwargs):
        if Path(path).name == "2021.parquet":
            raise RuntimeError("synthetic later-year failure")
        return real_validate(path, *args, **kwargs)

    monkeypatch.setattr(rf, "_validate_repair_price_year_file", fail_later)
    with pytest.raises(RuntimeError, match="跨年度事务失败，已全部原子回滚"):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset,
        )

    assert {year: (dataset / f"{year}.parquet").read_bytes() for year in (2020, 2021)} == before
    assert not (tmp_path / "progress").exists()
    assert not list(dataset.glob("*.repair-backup"))
    assert not list(dataset.glob("*.repair.parquet.tmp"))
    assert not rf._repair_transaction_journal_path(dataset).exists()
    assert not list(dataset.glob(".repair-txn-*"))


def test_apply_repair_patch_keyboard_interrupt_rolls_back_and_propagates(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setattr(rf, "PROGRESS_DIR", tmp_path / "progress")
    inventory = pd.concat([_patch_inventory(2020), _patch_inventory(2021)], ignore_index=True)
    _, inventory_path, patch_path, manifest_path = _fetch_test_patch(
        tmp_path,
        monkeypatch,
        inventory,
    )
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    for year in (2020, 2021):
        _write_multirow_annual(dataset / f"{year}.parquet", year)
    before = {year: (dataset / f"{year}.parquet").read_bytes() for year in (2020, 2021)}
    real_validate = rf._validate_repair_price_year_file

    def interrupt_later(path, *args, **kwargs):
        if Path(path).name == "2021.parquet":
            raise KeyboardInterrupt
        return real_validate(path, *args, **kwargs)

    monkeypatch.setattr(rf, "_validate_repair_price_year_file", interrupt_later)
    with pytest.raises(KeyboardInterrupt):
        rf.apply_repair_patch(
            patch_path,
            inventory_path,
            manifest_path=manifest_path,
            dataset_dir=dataset,
        )

    assert {year: (dataset / f"{year}.parquet").read_bytes() for year in (2020, 2021)} == before
    assert not rf._repair_transaction_journal_path(dataset).exists()
    assert not list(dataset.glob(".repair-txn-*"))
    assert not (tmp_path / "progress").exists()


def _make_prepared_repair_journal(dataset: Path, years: tuple[int, ...]):
    transaction_id = "b" * 32
    patch_sha = "a" * 64
    entries = []
    originals = {}
    for year in years:
        target = dataset / f"{year}.parquet"
        originals[year] = target.read_bytes()
        backup = dataset / f".repair-txn-{transaction_id}-{year}.backup"
        staged = dataset / f".repair-txn-{transaction_id}-{year}.staged.parquet"
        os.link(target, backup)
        staged.write_bytes(b"orphan staged candidate")
        replacement = dataset / f".{year}.committed.tmp"
        replacement.write_bytes(b"partially committed target")
        os.replace(replacement, target)
        entries.append({
            "year": year,
            "target": str(target),
            "backup": str(backup),
            "staged": str(staged),
        })
    journal = {
        "format": rf._REPAIR_TRANSACTION_FORMAT,
        "version": rf._REPAIR_TRANSACTION_VERSION,
        "transaction_id": transaction_id,
        "state": "prepared",
        "created_at": "2026-07-11T00:00:00",
        "dataset_dir": str(dataset),
        "patch_sha256": patch_sha,
        "entries": entries,
    }
    rf._atomic_write_json(journal, rf._repair_transaction_journal_path(dataset))
    return entries, originals


def test_repair_transaction_recovery_is_restartable_and_preserves_unique_backups(
    tmp_path,
    monkeypatch,
):
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    for year in (2020, 2021):
        _write_multirow_annual(dataset / f"{year}.parquet", year)
    entries, originals = _make_prepared_repair_journal(dataset, (2020, 2021))
    real_clone = rf._clone_repair_backup_to_target
    calls = 0

    def interrupted_recovery(backup, target):
        nonlocal calls
        real_clone(backup, target)
        calls += 1
        if calls == 1:
            raise KeyboardInterrupt

    monkeypatch.setattr(rf, "_clone_repair_backup_to_target", interrupted_recovery)
    with pytest.raises(KeyboardInterrupt):
        rf._recover_repair_patch_transaction(dataset)
    assert rf._repair_transaction_journal_path(dataset).exists()
    assert all(os.path.lexists(entry["backup"]) for entry in entries)

    monkeypatch.setattr(rf, "_clone_repair_backup_to_target", real_clone)
    recovered = rf._recover_repair_patch_transaction(dataset)
    assert recovered["recovered"] is True
    assert {year: (dataset / f"{year}.parquet").read_bytes() for year in (2020, 2021)} == originals
    assert not rf._repair_transaction_journal_path(dataset).exists()
    assert all(not os.path.lexists(entry["backup"]) for entry in entries)
    assert all(not os.path.lexists(entry["staged"]) for entry in entries)
    assert rf._recover_repair_patch_transaction(dataset) == {"recovered": False}


def test_apply_starts_by_recovering_crashed_transaction_before_bundle_validation(
    tmp_path,
):
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    _write_multirow_annual(dataset / "2020.parquet")
    _, originals = _make_prepared_repair_journal(dataset, (2020,))

    with pytest.raises(FileNotFoundError, match="repair patch parquet"):
        rf.apply_repair_patch(
            tmp_path / "missing.parquet",
            tmp_path / "missing.csv",
            dataset_dir=dataset,
        )
    assert (dataset / "2020.parquet").read_bytes() == originals[2020]
    assert not rf._repair_transaction_journal_path(dataset).exists()
    assert not list(dataset.glob(".repair-txn-*"))


def test_repair_transaction_journal_cannot_target_other_same_directory_file(tmp_path):
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    _write_multirow_annual(dataset / "2020.parquet")
    entries, _ = _make_prepared_repair_journal(dataset, (2020,))
    victim = dataset / "do-not-touch.parquet"
    victim.write_bytes(b"victim")
    journal_path = rf._repair_transaction_journal_path(dataset)
    journal = json.loads(journal_path.read_text("utf-8"))
    journal["entries"][0]["backup"] = str(victim)
    rf._atomic_write_json(journal, journal_path)

    with pytest.raises(RuntimeError, match="backup 路径不匹配"):
        rf._recover_repair_patch_transaction(dataset)
    assert victim.read_bytes() == b"victim"
    assert journal_path.exists()
    assert os.path.lexists(entries[0]["backup"])


def test_apply_repair_patch_single_writer_lock_rejects_concurrent_writer(tmp_path):
    dataset = tmp_path / "target" / "raw" / "ricequant" / "cn_cs_quote_1m"
    dataset.mkdir(parents=True)
    _write_multirow_annual(dataset / "2020.parquet")
    lock_path = dataset / ".repair_patch_writer.lock"

    with rf._repair_patch_single_writer_lock(dataset):
        with pytest.raises(RuntimeError, match="已有活跃单写者"):
            rf.apply_repair_patch(
                tmp_path / "missing.parquet",
                tmp_path / "missing.csv",
                dataset_dir=dataset,
            )
    assert lock_path.is_file()
    # 常驻 lock 文件的旧内容不代表活锁；fd 释放后必须可以再次获取。
    with rf._repair_patch_single_writer_lock(dataset):
        pass


def test_safe_connection_check_never_calls_info_or_echoes_license(monkeypatch, capsys):
    secret = "license-super-secret"

    class ConnectedRq:
        __version__ = "9.9.9"

        def info(self):
            raise AssertionError("safe check 禁止调用 info()")

    monkeypatch.setattr(rf, "_init_rq", lambda: ConnectedRq())
    result = rf.safe_connection_check()
    output = capsys.readouterr().out
    assert result == {"status": "CONNECTED", "rqdatac_version": "9.9.9"}
    assert output.strip() == "CONNECTED rqdatac_version=9.9.9"
    assert secret not in output


def test_two_stage_cli_help_and_skill_do_not_expose_license():
    fetch_help = subprocess.run(
        [sys.executable, str(SCRIPT), "fetch-repair-patch", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    apply_help = subprocess.run(
        [sys.executable, str(SCRIPT), "apply-repair-patch", "--help"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert fetch_help.returncode == apply_help.returncode == 0
    assert "allow_empty" in fetch_help.stdout
    assert "不读取、不修改" in fetch_help.stdout
    assert "云端不需要 rqdatac" in apply_help.stdout
    assert "--inventory" in apply_help.stdout
    assert "row-count" in apply_help.stdout

    skill = (SCRIPTS.parent / "SKILL.md").read_text("utf-8")
    assert "rq_fetcher.py check-connection" in skill
    assert 'print(rqdatac.info())' not in skill
    assert "完整 license" in skill
