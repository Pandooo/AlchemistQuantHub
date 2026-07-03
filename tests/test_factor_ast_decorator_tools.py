"""AST 工具链双形态单测 — F2 (XRQuant 融合内核).

覆盖:
1. scanner._extract_factor_meta 装饰器文件产出与 ClassDef 同构 (含 _dependencies /
   模块常量回退 / dependencies=_DEPS / _form 标记 / factor_name·description 缺省回填)
2. ast_extractor 混排文件 (class + 装饰函数 + 共享 helper/常量) 拆单个装饰器因子,
   helper/import 保留且产物可 load
3. meta_sync extract/rewrite 双形态双向 (含中文 description 的 UTF-8 偏移正确性)
4. validators 装饰器分支 (origin 字面量 / 可解析子集 / AST-runtime 依赖对拍)
"""

import textwrap

import pytest

from quant_core.factor import (
    load_factor_classes,
    rewrite_factor_def_kwargs,
    rewrite_meta_attrs,
    validate_factor,
)
from quant_core.factor.ast_extractor import extract_single_factor_class
from quant_core.factor.meta_sync import _extract_from_source
from quant_core.state_index.scanner import _extract_factor_meta_from_source


DECORATOR_SRC = textwrap.dedent(
    '''
    from quant_core.factor import Dependency, factor_def

    _CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
    _DEPS = (
        Dependency(_CLOSE, window=21),
        Dependency("ricequant_cn_eq_stock_quote_1d_turnover", window=21),
    )
    _AUTHOR = "panyue"


    def _rolling_ret(close):
        return close.iloc[-1] / close.iloc[0] - 1.0


    @factor_def(
        factor_code="MOM_20_FN",
        author=_AUTHOR,
        origin="matrix_derived",
        category="momentum",
        market="cn",
        dependencies=_DEPS,
    )
    def mom_20_fn(close, turnover):
        """20 日动量 × 平均换手。"""
        return _rolling_ret(close) * turnover.mean()


    @factor_def(
        factor_code="REV_5_FN",
        author="panyue",
        origin="self_built",
        category="reversal",
        market="cn",
        description="5 日反转",
        dependencies=(Dependency("ricequant_cn_eq_stock_quote_1d_close", window=6),),
    )
    def rev_5_fn(close):
        """5 日反转因子。"""
        return -(close.iloc[-1] / close.iloc[0] - 1.0)
    '''
)

CLASS_EQUIV_SRC = textwrap.dedent(
    '''
    from quant_core.factor import BaseFactor, Dependency

    _CLOSE = "ricequant_cn_eq_stock_quote_1d_close"
    _DEPS = (
        Dependency(_CLOSE, window=21),
        Dependency("ricequant_cn_eq_stock_quote_1d_turnover", window=21),
    )


    class Factor(BaseFactor):
        factor_code = "MOM_20_FN"
        factor_name = "mom_20_fn"
        author = "panyue"
        version = "0.1.0"
        category = "momentum"
        market = "cn"
        frequency = "D"
        description = "20 日动量 × 平均换手。"
        origin = "matrix_derived"
        dependencies = _DEPS

        def calc(self, data):
            close = data[_CLOSE]
            return (close.iloc[-1] / close.iloc[0] - 1.0)
    '''
)


# ---------------------------------------------------------------------------
# 1. scanner 双形态同构
# ---------------------------------------------------------------------------


def test_scanner_extracts_decorator_meta_isomorphic_to_class():
    meta_fn = _extract_factor_meta_from_source(DECORATOR_SRC)
    meta_cls = _extract_factor_meta_from_source(CLASS_EQUIV_SRC)

    # 单文件多装饰器: 最后一个 wins (与多 class 现行为一致); deps 应是 REV_5_FN 的
    assert meta_fn["_form"] == "function"
    assert meta_cls["_form"] == "class"
    assert meta_fn["factor_code"] == "REV_5_FN"
    assert meta_fn["description"] == "5 日反转"
    assert meta_fn["_dependencies"] == [
        {"field": "ricequant_cn_eq_stock_quote_1d_close", "window": 6},
    ]

    # class 形态的 _DEPS 常量机制在 function 形态同样工作 (对拍字段结构同构)
    assert meta_cls["_dependencies"] == [
        {"field": "ricequant_cn_eq_stock_quote_1d_close", "window": 21},
        {"field": "ricequant_cn_eq_stock_quote_1d_turnover", "window": 21},
    ]


def test_scanner_decorator_const_and_defaults():
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def

        _DEPS = (Dependency("ricequant_cn_eq_stock_quote_1d_close", window=21),)
        _AUTHOR = "panyue"


        @factor_def(
            factor_code="ONE_FN",
            author=_AUTHOR,
            origin="matrix_derived",
            category="momentum",
            market="cn",
            dependencies=_DEPS,
        )
        def one_fn(close):
            """单因子文件。"""
            return close.iloc[-1]
        '''
    )
    meta = _extract_factor_meta_from_source(src)
    assert meta["factor_code"] == "ONE_FN"
    assert meta["author"] == "panyue"  # 模块常量 Name 回退
    assert meta["_dependencies"] == [
        {"field": "ricequant_cn_eq_stock_quote_1d_close", "window": 21},
    ]  # dependencies=_DEPS 常量引用
    assert meta["factor_name"] == "one_fn"  # 缺省回填 fn 名
    assert meta["description"] == "单因子文件。"  # 缺省回填 docstring 首行
    assert meta["_form"] == "function"


# ---------------------------------------------------------------------------
# 2. ast_extractor 混排拆散
# ---------------------------------------------------------------------------


def test_extract_decorator_factor_from_mixed_file(tmp_path):
    out = extract_single_factor_class(DECORATOR_SRC, "MOM_20_FN")
    # 装饰器函数 + 引用的 helper/常量/import 保留
    assert "@factor_def" in out
    assert "def mom_20_fn" in out
    assert "_rolling_ret" in out
    assert "_DEPS" in out and "_CLOSE" in out and "_AUTHOR" in out
    # 另一个因子被拆掉
    assert "rev_5_fn" not in out
    # 产物可加载可执行
    path = tmp_path / "factor.py"
    path.write_text(out, encoding="utf-8")
    classes = load_factor_classes(path)
    assert [c.factor_code for c in classes] == ["MOM_20_FN"]
    assert classes[0].__factor_def__ is True


def test_extract_class_factor_from_mixed_class_function_file():
    mixed = textwrap.dedent(
        '''
        from quant_core.factor import BaseFactor, Dependency, factor_def


        class Factor(BaseFactor):
            factor_code = "MOM_CLS"
            factor_name = "cls"
            author = "t"
            version = "0.1.0"
            category = "momentum"
            market = "cn"
            frequency = "D"
            description = "d"
            origin = "self_built"
            dependencies = (Dependency("close", window=2),)

            def calc(self, data):
                return data["close"].iloc[-1]


        @factor_def(
            factor_code="MOM_FN",
            author="t",
            origin="self_built",
            category="momentum",
            market="cn",
            dependencies=(Dependency("close", window=2),),
        )
        def mom_fn(close):
            """fn."""
            return close.iloc[-1]
        '''
    )
    out_cls = extract_single_factor_class(mixed, "MOM_CLS")
    assert "class Factor" in out_cls and "mom_fn" not in out_cls
    out_fn = extract_single_factor_class(mixed, "MOM_FN")
    assert "def mom_fn" in out_fn and "class Factor" not in out_fn
    # 未找到时报可用清单 (双形态)
    with pytest.raises(ValueError, match="MOM_CLS.*MOM_FN|MOM_FN.*MOM_CLS"):
        extract_single_factor_class(mixed, "NOT_EXIST")


# ---------------------------------------------------------------------------
# 3. meta_sync 双形态
# ---------------------------------------------------------------------------


def test_meta_extract_function_form_fallback():
    out = _extract_from_source(DECORATOR_SRC)
    # 无 class Factor → 回退首个装饰器函数 (MOM_20_FN)
    assert out["factor_code"] == "MOM_20_FN"
    assert out["origin"] == "matrix_derived"
    assert out["category"] == "momentum"
    assert out["author"] == ""  # _AUTHOR 是 Name 非字面量 → 空串 (missing 语义)


def test_rewrite_factor_def_kwargs_utf8_safe():
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def


        @factor_def(
            factor_code="ZH_FN",
            author="张三",
            origin="self_built",
            category="momentum",
            market="cn",
            description="旧的中文描述",
            dependencies=(Dependency("close", window=2),),
        )
        def zh_fn(close):
            """中文因子。"""
            return close.iloc[-1]
        '''
    )
    new_src, missing = rewrite_factor_def_kwargs(
        src, {"description": "新的中文描述 — 更长了", "author": "李四", "factor_name": "x"}
    )
    assert missing == ["factor_name"]  # keyword 不存在 → missing
    assert '"新的中文描述 — 更长了"' in new_src
    assert '"李四"' in new_src
    assert "旧的中文描述" not in new_src
    # 重写后仍可解析且其余部分未损坏
    meta = _extract_factor_meta_from_source(new_src)
    assert meta["factor_code"] == "ZH_FN"
    assert meta["description"] == "新的中文描述 — 更长了"
    assert meta["_dependencies"] == [{"field": "close", "window": 2}]


def test_rewrite_meta_attrs_dispatches_by_form():
    # class 形态走 rewrite_class_attrs
    new_cls, missing_cls = rewrite_meta_attrs(CLASS_EQUIV_SRC, {"author": "someone"})
    assert 'author = "someone"' in new_cls and not missing_cls
    # function 形态走 rewrite_factor_def_kwargs
    new_fn, missing_fn = rewrite_meta_attrs(DECORATOR_SRC, {"category": "value"})
    assert 'category="value"' in new_fn.replace(" ", "").replace("category=", "category=") or \
        '"value"' in new_fn
    assert not missing_fn


# ---------------------------------------------------------------------------
# 4. validators 装饰器分支
# ---------------------------------------------------------------------------


def _make_decorated(tmp_path, src):
    path = tmp_path / "factor.py"
    path.write_text(src, encoding="utf-8")
    cls = load_factor_classes(path)[0]
    return src, cls


def test_validate_factor_passes_for_literal_decorator(tmp_path):
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def


        @factor_def(
            factor_code="OK_FN",
            author="t",
            origin="self_built",
            category="momentum",
            market="cn",
            dependencies=(Dependency("close", window=2),),
        )
        def ok_fn(close):
            """ok."""
            return close.iloc[-1]
        '''
    )
    src, cls = _make_decorated(tmp_path, src)
    assert validate_factor(src, cls) == []


def test_validate_factor_flags_nonliteral_origin(tmp_path):
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def

        _ORIGIN = "self_built"


        @factor_def(
            factor_code="BAD_ORIGIN_FN",
            author="t",
            origin=_ORIGIN,
            category="momentum",
            market="cn",
            dependencies=(Dependency("close", window=2),),
        )
        def bad_origin_fn(close):
            """bad origin literal."""
            return close.iloc[-1]
        '''
    )
    src, cls = _make_decorated(tmp_path, src)
    errors = validate_factor(src, cls)
    assert any("origin" in e and "字面量" in e for e in errors)


def test_validate_factor_flags_unparseable_dependency(tmp_path):
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def


        def _make_dep():
            return Dependency("close", window=2)


        @factor_def(
            factor_code="BAD_DEP_FN",
            author="t",
            origin="self_built",
            category="momentum",
            market="cn",
            dependencies=(_make_dep(),),
        )
        def bad_dep_fn(close):
            """dep from factory call — AST 不可解析."""
            return close.iloc[-1]
        '''
    )
    src, cls = _make_decorated(tmp_path, src)
    errors = validate_factor(src, cls)
    assert any("依赖" in e or "dependencies" in e for e in errors)


def test_validate_factor_flags_fstring_metadata(tmp_path):
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def

        _N = 20


        @factor_def(
            factor_code="FSTR_FN",
            author="t",
            origin="self_built",
            category="momentum",
            market="cn",
            description=f"momentum {_N}d",
            dependencies=(Dependency("close", window=2),),
        )
        def fstr_fn(close):
            """fstring description."""
            return close.iloc[-1]
        '''
    )
    src, cls = _make_decorated(tmp_path, src)
    errors = validate_factor(src, cls)
    assert any("description" in e for e in errors)
