"""MatrixRunner 分派单测: raw_state / source_normalized / factor 落对 builder 方法。

合成数据 + monkeypatch post_matrix_operation (no-op), 不触碰真实 state DB / catalog。
"""
import pandas as pd
import pytest

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixRunner


@pytest.fixture(autouse=True)
def _no_sync(monkeypatch):
    monkeypatch.setattr(
        "quant_core.data.matrix.builder.post_matrix_operation",
        lambda *a, **k: None,
    )


def _ann_biz_wide():
    idx = pd.MultiIndex.from_arrays(
        [pd.to_datetime(["2020-03-31", "2020-06-30"]), pd.to_datetime(["2020-03-31", "2020-06-30"])],
        names=["ann_date", "biz_date"],
    )
    return pd.DataFrame({"000001.SZ": [1.0, 2.0], "600000.SH": [3.0, 4.0]}, index=idx)


class _EventMatrix(BaseMatrix):
    matrix_name = "syn_cn_eq_stock_evt"
    matrix_class = "raw_state"
    source = "syn"
    matrix_source = "syn events"
    transform_desc = "event long table"
    time_range_col = "date"
    dependencies = (MatrixDependency(ref=".data/raw/syn/evt", ref_type="raw", fields=("symbol", "date", "value")),)

    def build(self, ctx):
        return pd.DataFrame(
            {"symbol": ["000001.SZ"], "date": pd.to_datetime(["2020-01-02"]), "value": [1.0]}
        )


class _NormMatrix(BaseMatrix):
    matrix_name = "syn_cn_eq_stock_norm"
    matrix_class = "source_normalized"
    source = "syn"
    matrix_source = "syn normalized"
    transform_desc = "normalized wide"
    derivation = "value = a * b"
    dependencies = (MatrixDependency(ref=".data/raw/syn/norm", ref_type="raw", fields=("a", "b")),)

    def build(self, ctx):
        return _ann_biz_wide()


class _FactorMatrix(BaseMatrix):
    matrix_name = "syn_cn_eq_stock_roe"
    matrix_class = "factor"
    source = "syn"
    owner_code = "syn_pipeline"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build syn_cn_eq_stock_roe"
    matrix_source = "syn IS + BS"
    transform_desc = "roe = np / eq"
    derivation = "roe = np / eq"
    dependencies = (
        MatrixDependency(ref="syn_np", ref_type="matrix"),
        MatrixDependency(ref="syn_eq", ref_type="matrix"),
    )

    def build(self, ctx):
        return _ann_biz_wide()


def _run(cls, tmp_path):
    root = tmp_path / ".data" / "matrix"
    root.mkdir(parents=True)
    runner = MatrixRunner(matrix_root=root, project_root=tmp_path)
    result = runner.run(cls)
    md = (root / f"{cls.matrix_name}.md").read_text(encoding="utf-8")
    df = pd.read_parquet(root / f"{cls.matrix_name}.parquet")
    return result, md, df


def test_raw_state_routes_to_base_frame(tmp_path):
    result, md, df = _run(_EventMatrix, tmp_path)
    assert result.status == "built"
    assert "## 1. 来源信息" in md and "## 4. 数据替代方向" in md
    assert list(df.columns) == ["symbol", "date", "value"]


def test_source_normalized_renders_derivation(tmp_path):
    _, md, df = _run(_NormMatrix, tmp_path)
    assert "派生公式: value = a * b" in md
    assert df.index.names == ["ann_date", "biz_date"]


def test_factor_injects_owner_and_upstream(tmp_path):
    """factor-derived 路径: build_factor_frame 注入 owner_code / rebuild_hint / upstream。"""
    _, md, df = _run(_FactorMatrix, tmp_path)
    assert "owner_code: syn_pipeline" in md
    assert "rebuild_hint:" in md
    # §2 渲染上游 matrix (非 raw)
    assert "syn_np" in md and "syn_eq" in md
    assert df.index.names == ["ann_date", "biz_date"]


def test_owner_code_optional_matrix_derived_builds(tmp_path):
    # matrix 无类型区分: owner_code 可选, 缺 owner 的 matrix 派生产物照常构建
    class NoOwner(BaseMatrix):
        matrix_name = "syn_no_owner"
        source = "syn"
        matrix_source = "syn derived"
        transform_desc = "matrix derived"
        dependencies = (MatrixDependency(ref="syn_np", ref_type="matrix"),)

        def build(self, ctx):
            return _ann_biz_wide()

    root = tmp_path / ".data" / "matrix"
    root.mkdir(parents=True)
    result = MatrixRunner(matrix_root=root, project_root=tmp_path).run(NoOwner)
    assert result.status == "built"
