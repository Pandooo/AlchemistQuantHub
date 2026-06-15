from pathlib import Path

from quant_core.utils import sample_legacy_factor_values as sampler


def write_csv(path: Path, rows: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["order_book_id,value"]
    lines.extend(f"00000{i}.XSHE,{i}" for i in range(rows))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_default_selectors_collect_all_history(tmp_path: Path) -> None:
    source_root = tmp_path / "legacy"
    write_csv(source_root / "F1" / "n_raw" / "20200102.csv")
    write_csv(source_root / "F1" / "pct" / "20200101.csv")
    write_csv(source_root / "F2" / "n_raw" / "20190103.csv")

    factors = sampler.resolve_factor_names(source_root, None, None)
    dialects = sampler.resolve_dialect_names(None, all_dialects=False)
    copied, missing, expected, dates = sampler.collect_or_copy_all_history(
        source_root,
        None,
        archive_root_name="trans",
        factors=factors,
        dialects=dialects,
    )

    assert factors == ["F1", "F2"]
    assert dialects is None
    assert expected == 3
    assert missing == []
    assert dates == ["20190103", "20200101", "20200102"]
    assert [item["path"] for item in copied] == [
        "F1/n_raw/20200102.csv",
        "F1/pct/20200101.csv",
        "F2/n_raw/20190103.csv",
    ]


def test_name_selectors_support_all_commas_and_files(tmp_path: Path) -> None:
    source_root = tmp_path / "legacy"
    write_csv(source_root / "F1" / "n_raw" / "20200101.csv")
    write_csv(source_root / "F2" / "pct" / "20200101.csv")
    write_csv(source_root / "F3" / "pct" / "20200101.csv")

    factor_list = tmp_path / "factor_names.txt"
    factor_list.write_text("F2,F3\n# ignored\n", encoding="utf-8")

    assert sampler.resolve_factor_names(source_root, ["F1,F2", "F1"], None) == ["F1", "F2"]
    assert sampler.resolve_factor_names(source_root, ["all"], None) == ["F1", "F2", "F3"]
    assert sampler.resolve_factor_names(source_root, None, factor_list) == ["F2", "F3"]
    assert sampler.resolve_dialect_names(["n_raw,pct", "n_raw"], all_dialects=False) == [
        "n_raw",
        "pct",
    ]
    assert sampler.resolve_dialect_names(["all"], all_dialects=False) is None


def test_explicit_factors_and_dialects_limit_all_history(tmp_path: Path) -> None:
    source_root = tmp_path / "legacy"
    write_csv(source_root / "F1" / "n_raw" / "20200101.csv")
    write_csv(source_root / "F1" / "pct" / "20200102.csv")
    write_csv(source_root / "F2" / "n_raw" / "20200103.csv")

    copied, missing, expected, dates = sampler.collect_or_copy_all_history(
        source_root,
        None,
        archive_root_name="trans",
        factors=["F1"],
        dialects=["pct"],
    )

    assert expected == 1
    assert missing == []
    assert dates == ["20200102"]
    assert [item["path"] for item in copied] == ["F1/pct/20200102.csv"]
