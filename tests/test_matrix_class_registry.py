"""MatrixClassRegistry / load_matrix_classes 单测 (合成 matrix.py, 无外部依赖)。"""
import pytest

from quant_core.matrix import MatrixClassRegistry, load_matrix_classes, resolve_matrix_class

MULTI_CLASS_SRC = '''
from quant_core.matrix import BaseMatrix, MatrixDependency


class _Base(BaseMatrix):
    """下划线开头 → 应被跳过。"""
    matrix_class = "raw_direct"
    source = "syn"


class Alpha(_Base):
    matrix_name = "syn_alpha"
    form = "OTV"
    raw_dataset = "syn_ds"


class Beta(_Base):
    matrix_name = "syn_beta"
    form = "OTV"
    raw_dataset = "syn_ds"
'''

DUP_SRC = '''
from quant_core.matrix import BaseMatrix


class A(BaseMatrix):
    matrix_name = "dup_name"
    matrix_class = "raw_direct"
    form = "OTV"
    raw_dataset = "d"


class B(BaseMatrix):
    matrix_name = "dup_name"
    matrix_class = "raw_direct"
    form = "OTV"
    raw_dataset = "d"
'''


def test_load_multi_class_skips_underscore_base(tmp_path):
    py = tmp_path / "matrix.py"
    py.write_text(MULTI_CLASS_SRC, encoding="utf-8")
    classes = load_matrix_classes(py)
    names = {c.__name__ for c in classes}
    assert names == {"Alpha", "Beta"}  # _Base skipped
    assert {c.matrix_name for c in classes} == {"syn_alpha", "syn_beta"}


def test_load_duplicate_matrix_name_raises(tmp_path):
    py = tmp_path / "matrix.py"
    py.write_text(DUP_SRC, encoding="utf-8")
    with pytest.raises(ValueError, match="matrix_name 重复"):
        load_matrix_classes(py)


def test_registry_discover_and_collision(tmp_path):
    src_dir = tmp_path / "ricequant"
    src_dir.mkdir()
    (src_dir / "quote.py").write_text(MULTI_CLASS_SRC, encoding="utf-8")

    reg = MatrixClassRegistry(root=tmp_path).discover(strict=True)
    entries = {e.matrix_name for e in reg.list_matrices()}
    assert entries == {"syn_alpha", "syn_beta"}
    # source inferred from matrix/<source>/ layout
    assert reg.get("syn_alpha").source == "syn"  # class-declared source wins

    # cross-file collision → strict discover raises
    dup_across = (
        "from quant_core.matrix import BaseMatrix\n\n\n"
        "class Gamma(BaseMatrix):\n"
        '    matrix_name = "syn_alpha"\n'  # 与 quote.py 的 Alpha 同名 (跨文件)
        '    matrix_class = "raw_direct"\n'
        '    form = "OTV"\n'
        '    raw_dataset = "syn_ds"\n'
    )
    (tmp_path / "gild").mkdir()
    (tmp_path / "gild" / "quote2.py").write_text(dup_across, encoding="utf-8")
    with pytest.raises(ValueError, match="跨类重复"):
        MatrixClassRegistry(root=tmp_path).discover(strict=True)


def test_resolve_matrix_class_ast_fast_path(tmp_path):
    """AST 定位 + 单文件 import: 命中返回类, 未命中返回 None, 不执行无关文件。"""
    src_dir = tmp_path / "ricequant"
    src_dir.mkdir()
    (src_dir / "quote.py").write_text(MULTI_CLASS_SRC, encoding="utf-8")
    # 无关文件含模块级副作用 — 快路径不得执行它
    (src_dir / "other.py").write_text(
        "from quant_core.matrix import BaseMatrix\n"
        'raise RuntimeError("此文件被 import 即失败 — AST 快路径不应执行无关模块")\n',
        encoding="utf-8",
    )

    cls = resolve_matrix_class("syn_beta", root=tmp_path)
    assert cls is not None and cls.__name__ == "Beta"
    assert resolve_matrix_class("no_such_matrix", root=tmp_path) is None
