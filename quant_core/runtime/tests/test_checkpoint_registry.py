import json
from pathlib import Path

from quant_core.runtime.checkpoint_registry import (
    parse_checkpoint_filename,
    scan_checkpoint_dir,
    write_checkpoint_registry,
)


def test_parse_checkpoint_filename_supports_year_seed_and_manifest() -> None:
    assert parse_checkpoint_filename("year_2023_seed_2.pt") == {
        "kind": "checkpoint",
        "year": 2023,
        "seed": 2,
    }
    assert parse_checkpoint_filename("year_2023_manifest.json") == {
        "kind": "manifest",
        "year": 2023,
    }


def test_scan_checkpoint_dir_reports_missing_seeds(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "checkpoints" / "ms" / "multi"
    ckpt_dir.mkdir(parents=True)
    (ckpt_dir / "year_2023_seed_0.pt").write_bytes(b"a")
    (ckpt_dir / "year_2023_seed_2.pt").write_bytes(b"b")
    (ckpt_dir / "year_2023_manifest.json").write_text(json.dumps({"best_epoch": 3}), encoding="utf-8")

    report = scan_checkpoint_dir(tmp_path / "checkpoints", expected_seed_count=3, factor_code="RNN_TEST")

    assert report.status == "WARN"
    assert len(report.records) == 2
    assert report.records[0].dataset == "ms"
    assert report.records[0].mode == "multi"
    assert report.records[0].manifest_path.endswith("year_2023_manifest.json")
    assert report.missing[0].missing_seeds == [1]


def test_write_checkpoint_registry(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "ckpt" / "day" / "uni"
    ckpt_dir.mkdir(parents=True)
    (ckpt_dir / "year_2022_seed_0.pt").write_bytes(b"a")

    report = write_checkpoint_registry(tmp_path / "ckpt", expected_seed_count=1)

    registry = json.loads((tmp_path / "ckpt" / "checkpoint_registry.json").read_text(encoding="utf-8"))
    assert report.status == "PASS"
    assert registry["records"][0]["dataset"] == "day"
