"""BaseMatrix 契约 + meta_sync 映射单测 (合成数据, 无外部依赖)。"""
import pytest

from quant_core.matrix import BaseMatrix, MatrixDependency, md_meta_from_matrix_class


class _RawDirect(BaseMatrix):
    matrix_name = "syn_cn_eq_stock_quote_1d_close"
    matrix_class = "raw_direct"
    source = "syn"
    author = "tester"
    matrix_source = "syn.quote - close"
    transform_desc = "OTV pivot"
    form = "OTV"
    raw_dataset = "syn_quote"
    fields_spec = {"symbol_col": "sym", "field": "close"}
    dependencies = (MatrixDependency(ref=".data/raw/syn/quote", ref_type="raw", fields=("sym", "close")),)


class _Factor(BaseMatrix):
    matrix_name = "syn_cn_eq_stock_profit_1d_roe"
    matrix_class = "factor"
    owner_code = "syn_owner"
    rebuild_hint = "rebuild roe"
    derivation = "roe = np/eq"
    dependencies = (
        MatrixDependency(ref="syn_np", ref_type="matrix"),
        MatrixDependency(ref="syn_eq", ref_type="matrix"),
    )


def test_metadata_snapshot():
    meta = _RawDirect.metadata()
    assert meta.matrix_name == "syn_cn_eq_stock_quote_1d_close"
    assert meta.matrix_class == "raw_direct"
    assert meta.source == "syn"


def test_definition_normalizes_str_dep():
    class C(BaseMatrix):
        matrix_name = "syn_x"
        matrix_class = "source_normalized"
        derivation = "x"
        dependencies = ("syn_up",)  # str shorthand → matrix ref

    defn = C.definition()
    assert defn.dependencies[0].ref == "syn_up"
    assert defn.dependencies[0].ref_type == "matrix"


def test_validate_raw_direct_requires_raw_source():
    class Bad(BaseMatrix):
        matrix_name = "syn_bad"
        matrix_class = "raw_direct"
        form = "OTV"
        # no raw_dataset / raw_cache_dir

    with pytest.raises(ValueError, match="raw_dataset 或 raw_cache_dir"):
        Bad.validate()


def test_validate_source_normalized_requires_derivation():
    class Bad(BaseMatrix):
        matrix_name = "syn_bad2"
        matrix_class = "source_normalized"

    with pytest.raises(ValueError, match="derivation"):
        Bad.validate()


def test_validate_factor_requires_owner_code():
    class Bad(BaseMatrix):
        matrix_name = "syn_bad3"
        matrix_class = "factor"

    with pytest.raises(ValueError, match="owner_code"):
        Bad.validate()


def test_md_meta_raw_direct_maps_four_sections():
    md = md_meta_from_matrix_class(_RawDirect)
    assert md["matrix_class"] == "raw_direct"
    assert md["raw_path"] == ".data/raw/syn/quote"
    assert md["raw_fields"] == ["sym", "close"]
    assert md["scope"] == "A 股"
    assert md["initialized_by"] == "tester"
    # rebuild_hint default points to class-based build cmd
    assert "quant_core.matrix build" in md["rebuild_hint"]


def test_md_meta_factor_uses_upstream_matrices():
    md = md_meta_from_matrix_class(_Factor)
    assert md["matrix_class"] == "factor"
    assert md["owner_code"] == "syn_owner"
    assert md["upstream_matrices"] == ["syn_np", "syn_eq"]
    assert md["raw_fields"] == ["syn_np", "syn_eq"]  # factor: raw_fields = upstream matrix names
    assert md["raw_path"] == ""  # factor has no raw path
