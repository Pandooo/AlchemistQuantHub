"""ops_inline 单测 — F3 (ops/<user> 个人算子 harness).

覆盖:
1. 单函数内联 + 三方 import 合并去重
2. 递归闭包 (同文件 helper/常量 / 跨 ops 文件)
3. 报错分支 (类 / 装饰函数 / import ops.x / * / as / re-export / 名字冲突 /
   受限模块引用 / 缺失符号 / 非字面量常量)
4. 内联产物 ast.parse + load_factor_classes 可执行
5. collect_ops_module_files (handoff 携带清单)
"""

import textwrap

import pandas as pd
import pytest

from quant_core.factor import load_factor_classes
from quant_core.factor.ops_inline import (
    OpsInlineError,
    collect_ops_module_files,
    inline_ops_imports,
)


@pytest.fixture()
def repo(tmp_path):
    """伪造 repo 根: ops/panyue/{__init__,ta}.py + ops/other/base.py。"""
    (tmp_path / "ops" / "panyue").mkdir(parents=True)
    (tmp_path / "ops" / "other").mkdir(parents=True)
    (tmp_path / "ops" / "__init__.py").write_text('"""ops ns."""\n', encoding="utf-8")
    (tmp_path / "ops" / "panyue" / "__init__.py").write_text(
        textwrap.dedent(
            '''
            """panyue ops."""
            import numpy as np

            _EPS = 1e-9


            def _safe_log(x):
                return np.log(x + _EPS)


            def my_apb(vwap, volume):
                vwap_mean = np.nanmean(vwap, axis=0)
                volume_mean = np.nanmean(volume, axis=0)
                return _safe_log(vwap_mean * volume_mean)
            '''
        ),
        encoding="utf-8",
    )
    (tmp_path / "ops" / "panyue" / "ta.py").write_text(
        textwrap.dedent(
            '''
            """ta module."""
            from ops.other.base import base_ret


            def my_mom(close):
                return base_ret(close)
            '''
        ),
        encoding="utf-8",
    )
    (tmp_path / "ops" / "other" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "ops" / "other" / "base.py").write_text(
        textwrap.dedent(
            '''
            def base_ret(close):
                return close.iloc[-1] / close.iloc[0] - 1.0
            '''
        ),
        encoding="utf-8",
    )
    return tmp_path


FACTOR_TEMPLATE = textwrap.dedent(
    '''
    from quant_core.factor import Dependency, factor_def
    {ops_import}


    @factor_def(
        factor_code="OPS_FN",
        author="panyue",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=3),),
    )
    def ops_fn(close):
        """uses personal ops."""
        return {calc_expr}
    '''
)


def test_inline_single_function_with_imports(repo):
    src = FACTOR_TEMPLATE.format(
        ops_import="from ops.panyue import my_apb",
        calc_expr="close.iloc[-1] * 0 + my_apb(close.values, close.values).sum()",
    )
    out, symbols = inline_ops_imports(src, repo_root=repo)
    assert symbols == ["my_apb"]
    assert "from ops.panyue import my_apb" not in out
    assert "def my_apb" in out and "def _safe_log" in out and "_EPS = 1e-09" in out or "_EPS" in out
    assert "import numpy as np" in out
    assert "inlined from ops/panyue" in out


def test_inline_no_ops_import_noop():
    src = "import pandas as pd\n\nX = 1\n"
    out, symbols = inline_ops_imports(src)
    assert out == src and symbols == []


def test_inline_cross_ops_file_recursion(repo):
    src = FACTOR_TEMPLATE.format(
        ops_import="from ops.panyue.ta import my_mom",
        calc_expr="my_mom(close)",
    )
    out, symbols = inline_ops_imports(src, repo_root=repo)
    assert symbols == ["my_mom"]
    assert "def my_mom" in out and "def base_ret" in out
    assert "from ops." not in out.replace("inlined from ops/", "")  # 无残留 import (溯源注释除外)


def test_inline_product_is_loadable_and_runs(repo, tmp_path):
    src = FACTOR_TEMPLATE.format(
        ops_import="from ops.panyue.ta import my_mom",
        calc_expr="my_mom(close)",
    )
    out, _ = inline_ops_imports(src, repo_root=repo)
    path = tmp_path / "factor_out.py"
    path.write_text(out, encoding="utf-8")
    cls = load_factor_classes(path)[0]
    win = pd.DataFrame({"A": [1.0, 2.0, 4.0]})
    result = cls().calc({"close": win})
    assert result.loc["A"] == pytest.approx(3.0)


def test_inline_import_dedup_against_existing(repo):
    src = (
        "import numpy as np\nfrom ops.panyue import my_apb\n\n\n"
        "def use(x):\n    return my_apb(x, x)\n"
    )
    out, _ = inline_ops_imports(src, repo_root=repo)
    assert out.count("import numpy as np") == 1


# ---------------------------------------------------------------------------
# 报错分支 (宁拒绝不错内联)
# ---------------------------------------------------------------------------


def _write_ops(repo, rel, content):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(content), encoding="utf-8")


def test_reject_attribute_chain_import(repo):
    with pytest.raises(OpsInlineError, match="属性链式"):
        inline_ops_imports("import ops.panyue\n", repo_root=repo)


def test_reject_star_import(repo):
    with pytest.raises(OpsInlineError, match="通配"):
        inline_ops_imports("from ops.panyue import *\n", repo_root=repo)


def test_reject_as_rename(repo):
    with pytest.raises(OpsInlineError, match="as 重命名"):
        inline_ops_imports("from ops.panyue import my_apb as apb\n", repo_root=repo)


def test_reject_missing_symbol(repo):
    with pytest.raises(OpsInlineError, match="找不到"):
        inline_ops_imports("from ops.panyue import nonexistent\n", repo_root=repo)


def test_reject_class_symbol(repo):
    _write_ops(repo, "ops/panyue/cls.py", "class MyOp:\n    pass\n")
    with pytest.raises(OpsInlineError, match="是类"):
        inline_ops_imports("from ops.panyue.cls import MyOp\n", repo_root=repo)


def test_reject_decorated_function(repo):
    _write_ops(
        repo, "ops/panyue/deco.py",
        """
        import functools


        @functools.lru_cache
        def cached_op(x):
            return x
        """,
    )
    with pytest.raises(OpsInlineError, match="装饰器"):
        inline_ops_imports("from ops.panyue.deco import cached_op\n", repo_root=repo)


def test_reject_thirdparty_reexport(repo):
    _write_ops(repo, "ops/panyue/rex.py", "from numpy import nanmean\n")
    with pytest.raises(OpsInlineError, match="re-export"):
        inline_ops_imports("from ops.panyue.rex import nanmean\n", repo_root=repo)


def test_reject_forbidden_dependency(repo):
    _write_ops(
        repo, "ops/panyue/bad.py",
        """
        from quant_core.factor import Dependency


        def bad_op(x):
            return Dependency(x)
        """,
    )
    with pytest.raises(OpsInlineError, match="受限模块"):
        inline_ops_imports("from ops.panyue.bad import bad_op\n", repo_root=repo)


def test_reject_non_literal_constant(repo):
    _write_ops(
        repo, "ops/panyue/dyn.py",
        """
        import numpy as np

        GRID = np.arange(10)
        """,
    )
    with pytest.raises(OpsInlineError, match="字面量"):
        inline_ops_imports("from ops.panyue.dyn import GRID\n", repo_root=repo)


def test_reject_name_conflict_with_factor_toplevel(repo):
    src = (
        "from ops.panyue import my_apb\n\n\n"
        "def _safe_log(x):\n    return x\n\n\n"
        "def use(x):\n    return my_apb(x, x)\n"
    )
    # my_apb 的闭包含 _safe_log, 与 factor.py 既有 _safe_log 冲突
    with pytest.raises(OpsInlineError, match="冲突"):
        inline_ops_imports(src, repo_root=repo)


# ---------------------------------------------------------------------------
# collect_ops_module_files (handoff)
# ---------------------------------------------------------------------------


def test_collect_ops_module_files(repo):
    research = repo / "factor" / "panyue" / "demo"
    research.mkdir(parents=True)
    (research / "factor.py").write_text(
        "from ops.panyue.ta import my_mom\n", encoding="utf-8"
    )
    files, warnings = collect_ops_module_files(research, repo_root=repo)
    rels = {f.as_posix() for f in files}
    # 被引模块 + 跨文件闭包 + 命名空间 __init__
    assert "ops/panyue/ta.py" in rels
    assert "ops/other/base.py" in rels
    assert "ops/panyue/__init__.py" in rels
    assert "ops/other/__init__.py" in rels
    assert not warnings


def test_collect_missing_module_warns_not_raises(repo):
    research = repo / "factor" / "panyue" / "demo2"
    research.mkdir(parents=True)
    (research / "factor.py").write_text(
        "from ops.ghost import phantom\n", encoding="utf-8"
    )
    files, warnings = collect_ops_module_files(research, repo_root=repo)
    assert files == []
    assert any("ghost" in w for w in warnings)
