"""dep_scan 三层依赖发现单测 (合成数据, 不依赖 .data/)。

覆盖:
- AST 层: Dependency()/get_matrix() 调用 + 已知源前缀字符串常量 + regex 兜底
- 因子类层: 静态类 + type() 动态类的 dependencies/masks/post_processing
- SPEC 层: 反引号名提取 + manual_accept_ 排除
- 解析: glob pattern / 缺失警告 (前缀 + manual) / 去重合并 window/sources
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pandas as pd
import pytest

from quant_core.factor import dep_scan


@pytest.fixture
def synth_root(tmp_path: Path) -> Path:
    """合成项目根: .data/matrix + .data/temp_matrix 各落 2 个 parquet+md。"""
    matrix_dir = tmp_path / ".data" / "matrix"
    temp_dir = tmp_path / ".data" / "temp_matrix"
    matrix_dir.mkdir(parents=True)
    temp_dir.mkdir(parents=True)
    df = pd.DataFrame({"a": [1.0, 2.0]})
    for name in ("ricequant_cn_eq_stock_quote_1d_close", "gild_cn_eq_stock_industry_zx1_code"):
        df.to_parquet(matrix_dir / f"{name}.parquet")
        (matrix_dir / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    df.to_parquet(temp_dir / "temp_alice_cn_eq_signal_1d_alpha.parquet")
    (temp_dir / "temp_alice_cn_eq_signal_1d_alpha.md").write_text("# temp\n", encoding="utf-8")
    # 故意缺 .md 的 matrix
    df.to_parquet(matrix_dir / "wind_cn_eq_stock_quote_1d_open.parquet")
    return tmp_path


@pytest.fixture
def research_dir(synth_root: Path) -> Path:
    target = synth_root / "factor" / "alice" / "demo_factor"
    target.mkdir(parents=True)
    return target


FACTOR_PY = textwrap.dedent('''
    from quant_core.factor import BaseFactor, Dependency

    class DemoFactor(BaseFactor):
        factor_code = "DEMO"
        factor_name = "demo"
        author = "alice"
        version = "0.1.0"
        frequency = "D"
        dependencies = (
            Dependency("ricequant_cn_eq_stock_quote_1d_close", window=20),
        )

        def calc(self, data):
            close = data["ricequant_cn_eq_stock_quote_1d_close"]
            return close.iloc[-1]

    # type() 动态注册类 — AST 看不到其 dependencies
    DynFactor = type("DynFactor", (BaseFactor,), {
        "factor_code": "DYN",
        "factor_name": "dyn",
        "author": "alice",
        "version": "0.1.0",
        "frequency": "D",
        "dependencies": (Dependency("gild_cn_eq_stock_industry_zx1_code", window=5),),
        "calc": lambda self, data: data["gild_cn_eq_stock_industry_zx1_code"].iloc[-1],
    })
''')


def test_ast_scan_finds_dependency_and_get_matrix(research_dir: Path, synth_root: Path):
    (research_dir / "exploration").mkdir()
    (research_dir / "exploration" / "build.py").write_text(textwrap.dedent('''
        adapter.get_matrix("temp_alice_cn_eq_signal_1d_alpha")
        dep = Dependency("ricequant_cn_eq_stock_quote_1d_close", window=10)
        # 字符串常量启发: 已知前缀 + 物理存在
        name = "wind_cn_eq_stock_quote_1d_open"
        # 不存在的不应入选
        ghost = "wind_cn_eq_stock_quote_1d_ghost"
    '''), encoding="utf-8")
    candidates = dep_scan.scan_ast_matrix_dep_candidates(research_dir, root=synth_root)
    assert "temp_alice_cn_eq_signal_1d_alpha" in candidates
    assert "ricequant_cn_eq_stock_quote_1d_close" in candidates
    assert "wind_cn_eq_stock_quote_1d_open" in candidates
    assert "wind_cn_eq_stock_quote_1d_ghost" not in candidates


def test_factor_class_scan_covers_dynamic_type_classes(research_dir: Path, synth_root: Path):
    factor_py = research_dir / "factor.py"
    factor_py.write_text(FACTOR_PY, encoding="utf-8")
    candidates, warnings = dep_scan.scan_factor_class_dep_candidates(factor_py, root=synth_root)
    assert warnings == []
    # 静态类声明
    assert candidates["ricequant_cn_eq_stock_quote_1d_close"]["window"] == 20
    # type() 动态类 — AST 扫不到, 类加载层必须扫到
    assert candidates["gild_cn_eq_stock_industry_zx1_code"]["window"] == 5
    assert "factor_class.dependencies" in candidates["gild_cn_eq_stock_industry_zx1_code"]["sources"]


def test_spec_scan_extracts_backtick_names(research_dir: Path):
    spec = research_dir / "SPEC.md"
    spec.write_text(
        "依赖 `ricequant_cn_eq_stock_quote_1d_close` 与 `manual_accept_something`\n",
        encoding="utf-8",
    )
    candidates = dep_scan.scan_spec_dep_candidates(spec)
    assert "ricequant_cn_eq_stock_quote_1d_close" in candidates
    assert "manual_accept_something" not in candidates


def test_resolve_marks_layer_and_metadata(synth_root: Path):
    candidates: dict[str, dict] = {}
    dep_scan.add_dep_candidate(candidates, "temp_alice_cn_eq_signal_1d_alpha", source="ast")
    dep_scan.add_dep_candidate(candidates, "wind_cn_eq_stock_quote_1d_open", source="spec")
    dep_scan.add_dep_candidate(candidates, "ricequant_cn_eq_stock_missing", source="manual")
    deps, warnings = dep_scan.resolve_data_deps(candidates, root=synth_root)
    by_name = {d["name"]: d for d in deps}
    assert by_name["temp_alice_cn_eq_signal_1d_alpha"]["layer"] == "temp_matrix"
    assert by_name["wind_cn_eq_stock_quote_1d_open"]["metadata_exists"] is False
    assert any("ricequant_cn_eq_stock_missing" in w for w in warnings)


def test_scan_research_deps_end_to_end(research_dir: Path, synth_root: Path):
    (research_dir / "exploration").mkdir()
    (research_dir / "exploration" / "factor.py").write_text(FACTOR_PY, encoding="utf-8")
    (research_dir / "SPEC.md").write_text(
        "数据合约: `temp_alice_cn_eq_signal_1d_alpha`\n", encoding="utf-8"
    )
    deps, warnings = dep_scan.scan_research_deps(
        research_dir,
        extra_names=["wind_cn_eq_stock_quote_1d_open"],
        root=synth_root,
    )
    names = {d["name"] for d in deps}
    assert names == {
        "ricequant_cn_eq_stock_quote_1d_close",
        "gild_cn_eq_stock_industry_zx1_code",
        "temp_alice_cn_eq_signal_1d_alpha",
        "wind_cn_eq_stock_quote_1d_open",
    }
    close = next(d for d in deps if d["name"] == "ricequant_cn_eq_stock_quote_1d_close")
    # window 取各层最大值; sources 记录全部溯源
    assert close["window"] == 20
    assert "factor_class.dependencies" in close["sources"]


def test_manual_extra_name_missing_warns(research_dir: Path, synth_root: Path):
    deps, warnings = dep_scan.scan_research_deps(
        research_dir, extra_names=["nonexistent_custom_matrix"], root=synth_root
    )
    assert any("nonexistent_custom_matrix" in w for w in warnings)
