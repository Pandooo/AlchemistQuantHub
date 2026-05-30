import json
from pathlib import Path

from quant_core.runtime.checkpoint_registry import (
    parse_checkpoint_filename,
    scan_checkpoint_dir,
    write_checkpoint_registry,
)


def _manifest(year: int, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "checkpoint_version": 2,
        "dataset": "day",
        "mode": "uni",
        "model_year": year,
        "train_asof": f"{year - 1}-12-29",
        "symbol_universe_asof": f"{year - 1}-12-29",
        "label_cutoff": f"{year - 1}-12-29",
        "serving_start": f"{year}-01-01",
        "serving_end": f"{year}-12-31",
        "symbol_count": 3200,
        "universe_policy": {
            "source": "ricequant_cn_eq_stock_universe_1d_index_000985_xshg_member",
            "dense_matrix": False,
        },
        "eligibility_policy": {"filter_tradeable": True},
    }
    payload.update(overrides)
    return payload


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
    (ckpt_dir / "year_2023_manifest.json").write_text(
        json.dumps(_manifest(2023, best_epoch=3), ensure_ascii=False),
        encoding="utf-8",
    )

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
    (ckpt_dir / "year_2022_manifest.json").write_text(
        json.dumps(_manifest(2022), ensure_ascii=False),
        encoding="utf-8",
    )

    report = write_checkpoint_registry(tmp_path / "ckpt", expected_seed_count=1)

    registry = json.loads((tmp_path / "ckpt" / "checkpoint_registry.json").read_text(encoding="utf-8"))
    assert report.status == "PASS"
    assert registry["records"][0]["dataset"] == "day"
