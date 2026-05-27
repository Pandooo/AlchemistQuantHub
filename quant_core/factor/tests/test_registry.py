from pathlib import Path

import pytest

from quant_core.factor import FactorRegistry


def _write_factor(path: Path, *, code: str, version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "from quant_core.factor import BaseFactor",
                "",
                "class Factor(BaseFactor):",
                f"    factor_code = {code!r}",
                f"    version = {version!r}",
                "    category = 'other'",
                "",
            ]
        ),
        encoding="utf-8",
    )


def _write_manifest(path: Path, *, code: str, version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        (
            "{\n"
            f"  \"factor_code\": \"{code}\",\n"
            f"  \"version\": \"{version}\",\n"
            "  \"style\": \"other\",\n"
            "  \"origin\": \"self_built\"\n"
            "}\n"
        ),
        encoding="utf-8",
    )


def test_registry_defaults_to_latest_standard_and_shadows_research(tmp_path: Path) -> None:
    standard = tmp_path / "factor" / "standard"
    research = tmp_path / "factor" / "research"
    package = standard / "other" / "rnn_test"

    for version in ("v1", "v2"):
        _write_factor(package / version / "factor.py", code="RNN_TEST", version=version)
        _write_manifest(package / version / "MANIFEST.json", code="RNN_TEST", version=version)
    (package / "latest").symlink_to("v2")

    _write_factor(
        research / "panyue" / "rnn_test_project" / "exploration" / "factor.py",
        code="RNN_TEST",
        version="0.1.0",
    )

    registry = FactorRegistry(standard_root=standard, research_root=research).discover(strict=True)
    entries = [entry for entry in registry.list_factors() if entry.factor_code == "RNN_TEST"]

    assert len(entries) == 1
    assert entries[0].source == "standard"
    assert entries[0].version == "v2"
    assert entries[0].path.endswith("v2/factor.py")


def test_registry_can_include_inactive_versions_and_shadowed_research(tmp_path: Path) -> None:
    standard = tmp_path / "factor" / "standard"
    research = tmp_path / "factor" / "research"
    package = standard / "other" / "rnn_test"

    for version in ("v1", "v2"):
        _write_factor(package / version / "factor.py", code="RNN_TEST", version=version)
        _write_manifest(package / version / "MANIFEST.json", code="RNN_TEST", version=version)
    (package / "latest").symlink_to("v2")

    _write_factor(
        research / "panyue" / "rnn_test_project" / "exploration" / "factor.py",
        code="RNN_TEST",
        version="0.1.0",
    )

    with pytest.warns(UserWarning, match="FactorRegistry 全局命名冲突"):
        registry = FactorRegistry(
            standard_root=standard,
            research_root=research,
            include_inactive_standard_versions=True,
            include_shadowed_research=True,
        ).discover(strict=False)
    entries = [entry for entry in registry.list_factors() if entry.factor_code == "RNN_TEST"]

    assert [(entry.source, entry.version) for entry in entries] == [
        ("standard", "v1"),
        ("standard", "v2"),
        ("research", "0.1.0"),
    ]
