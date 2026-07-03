"""factor_def 装饰器层单测 — F1 (XRQuant 融合内核).

覆盖:
1. runtime 等价性: 同逻辑 class vs 装饰器双形态, execute_factor 输出逐值相等
2. registry 发现: 装饰器 factor.py → load_factor_classes / load_from_path 命中
3. dict 模式 / data_meta 转发 / universe 转发
4. 装饰期 fail-fast (下划线名 / 参数个数 / origin / 空 deps / 缺 description / *args)
5. 类属性透传 + _validate_class 契约
6. 返回非 Series → execute 层 TypeError
"""

import textwrap

import pandas as pd
import pytest

from quant_core.factor import (
    BaseFactor,
    Dependency,
    MAD_WINSORIZE_3SIGMA,
    MODEL_UNIVERSE_FIELD,
    STANDARDIZE_RANK,
    execute_factor,
    factor_def,
    load_factor_classes,
)
from quant_core.factor.validators import _validate_class


CAL_FIELD = "ricequant_cn_all_market_trading_calendar_1d_is_open"


def _frames():
    calendar = pd.bdate_range("2020-01-02", periods=6)
    close = pd.DataFrame(
        [[10.0, 20.0], [11.0, 21.0], [12.0, 19.0], [13.0, 18.0], [12.5, 18.5], [14.0, 17.0]],
        index=calendar,
        columns=pd.Index(["000001.XSHE", "000002.XSHE"], name="symbol"),
    )
    volume = close * 100.0
    return {
        CAL_FIELD: pd.DataFrame({"is_open": 1.0}, index=calendar),
        "close": close,
        "volume": volume,
    }


@pytest.fixture()
def loader():
    frames = _frames()
    return lambda name: frames[name]


def _run(cls, loader, **kwargs):
    return execute_factor(
        cls,
        start="2020-01-06",
        end="2020-01-09",
        ids=["000001.XSHE", "000002.XSHE"],
        data_loader=loader,
        **kwargs,
    )


# ---------------------------------------------------------------------------
# 1. runtime 等价性
# ---------------------------------------------------------------------------


def test_decorator_output_equals_class_output(loader):
    class ClassForm(BaseFactor):
        factor_code = "EQ_CLS"
        factor_name = "equivalence class form"
        author = "test"
        version = "0.1.0"
        category = "test"
        market = "cn"
        frequency = "D"
        description = "demo"
        origin = "self_built"
        dependencies = (
            Dependency("close", window=3),
            Dependency("volume", window=3),
        )

        def calc(self, data):
            close = data["close"]
            volume = data["volume"]
            return (close.iloc[-1] / close.iloc[0] - 1.0) * volume.mean()

    @factor_def(
        factor_code="EQ_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(
            Dependency("close", window=3),
            Dependency("volume", window=3),
        ),
    )
    def eq_fn(close, volume):
        """equivalence function form."""
        return (close.iloc[-1] / close.iloc[0] - 1.0) * volume.mean()

    out_cls = _run(ClassForm, loader)
    out_fn = _run(eq_fn, loader)
    pd.testing.assert_frame_equal(out_cls, out_fn)


# ---------------------------------------------------------------------------
# 2. 生成类契约 + registry 发现
# ---------------------------------------------------------------------------


def test_generated_class_contract():
    @factor_def(
        factor_code="CONTRACT_FN",
        author="test",
        origin="matrix_derived",
        category="momentum",
        market="cn",
        dependencies=("close",),
        masks=(),
        post_processing=(MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK),
    )
    def contract_fn(close):
        """contract demo."""
        return close.iloc[-1]

    assert isinstance(contract_fn, type) and issubclass(contract_fn, BaseFactor)
    assert contract_fn.__name__ == "ContractFn"
    assert contract_fn.factor_code == "CONTRACT_FN"
    assert contract_fn.factor_name == "contract_fn"  # 默认 fn.__name__
    assert contract_fn.description == "contract demo."  # 默认 docstring 首行
    assert contract_fn.origin == "matrix_derived"
    assert contract_fn.dependencies == (Dependency(field="close", window=1),)
    assert contract_fn.post_processing == (MAD_WINSORIZE_3SIGMA, STANDARDIZE_RANK)
    assert contract_fn.__factor_def__ is True
    assert contract_fn.__module__ == __name__  # registry 发现关键
    # _validate_class 全过 (REQUIRED_FIELDS / origin / calc 签名白名单)
    assert _validate_class(contract_fn) == []
    # 原函数保留可直调
    win = pd.DataFrame({"A": [1.0, 2.0]})
    assert contract_fn._calc_fn(win).iloc[0] == 2.0


def test_registry_discovers_decorator_file(tmp_path):
    src = textwrap.dedent(
        '''
        from quant_core.factor import Dependency, factor_def


        @factor_def(
            factor_code="TMP_FN_A",
            author="test",
            origin="self_built",
            category="test",
            market="cn",
            dependencies=(Dependency("close", window=2),),
        )
        def tmp_fn_a(close):
            """tmp a."""
            return close.iloc[-1]


        @factor_def(
            factor_code="TMP_FN_B",
            author="test",
            origin="self_built",
            category="test",
            market="cn",
            dependencies=(Dependency("close", window=2),),
        )
        def tmp_fn_b(close):
            """tmp b."""
            return close.iloc[0]
        '''
    )
    path = tmp_path / "factor.py"
    path.write_text(src, encoding="utf-8")

    classes = load_factor_classes(path)
    codes = {c.factor_code for c in classes}
    assert codes == {"TMP_FN_A", "TMP_FN_B"}
    for cls in classes:
        assert issubclass(cls, BaseFactor)
        assert cls.__factor_def__ is True

    # load_from_path 修复: 装饰器文件 (无 Factor 名) 也可加载
    from quant_core.factor import FactorClassRegistry

    entry = FactorClassRegistry().load_from_path(path)
    assert entry.factor_code in codes


# ---------------------------------------------------------------------------
# 3. dict 模式 / data_meta / universe 转发
# ---------------------------------------------------------------------------


def test_dict_mode_auto_detection(loader):
    @factor_def(
        factor_code="DICT_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
    )
    def dict_fn(data):
        """dict mode demo."""
        assert isinstance(data, dict)
        return data["close"].iloc[-1]

    assert dict_fn._arg_mode == "dict"
    out = _run(dict_fn, loader)
    assert not out.empty


def test_positional_mode_forced_over_data_name():
    @factor_def(
        factor_code="POS_FORCED",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
        arg_mode="positional",
    )
    def pos_forced(data):
        """单依赖且参数名恰为 data 时可显式覆盖为 positional。"""
        return data.iloc[-1]

    assert pos_forced._arg_mode == "positional"


def test_data_meta_forwarding(loader):
    seen = {}

    @factor_def(
        factor_code="META_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
    )
    def meta_fn(close, *, data_meta=None):
        """data_meta forwarding demo."""
        seen["meta"] = data_meta
        return close.iloc[-1]

    import inspect

    # 生成 calc 的签名必须含 data_meta (execute 层 inspect 探测依据)
    assert "data_meta" in inspect.signature(meta_fn.calc).parameters
    _run(meta_fn, loader)
    assert seen["meta"] is not None and "close" in seen["meta"]


def test_universe_kwarg_wiring():
    @factor_def(
        factor_code="UNIV_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
        inject_universe=True,
    )
    def univ_fn(close, *, universe=None):
        """universe forwarding demo."""
        return close.iloc[-1] * (1.0 if universe is not None else float("nan"))

    win = pd.DataFrame({"A": [1.0, 2.0]})
    univ = pd.DataFrame({"A": [True, True]})
    out = univ_fn().calc({"close": win, MODEL_UNIVERSE_FIELD: univ})
    assert out.loc["A"] == 2.0


# ---------------------------------------------------------------------------
# 4. 装饰期 fail-fast
# ---------------------------------------------------------------------------


def _kw(**overrides):
    base = dict(
        factor_code="ERR_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
    )
    base.update(overrides)
    return base


def test_underscore_name_rejected():
    with pytest.raises(ValueError, match="下划线开头"):
        @factor_def(**_kw())
        def _hidden_fn(close):
            """hidden."""
            return close.iloc[-1]


def test_positional_count_mismatch_rejected():
    with pytest.raises(TypeError, match="一一对应"):
        @factor_def(**_kw())
        def bad_arity(close, volume):
            """arity mismatch: 1 dep, 2 args."""
            return close.iloc[-1]


def test_bad_origin_rejected():
    with pytest.raises(ValueError, match="origin"):
        factor_def(**_kw(origin="made_up"))


def test_empty_dependencies_rejected():
    with pytest.raises(ValueError, match="不能为空"):
        factor_def(**_kw(dependencies=()))


def test_missing_description_rejected():
    with pytest.raises(ValueError, match="description"):
        @factor_def(**_kw())
        def no_doc_fn(close):
            return close.iloc[-1]


def test_var_args_rejected():
    with pytest.raises(TypeError, match="args"):
        @factor_def(**_kw())
        def star_fn(*frames):
            """star args."""
            return frames[0].iloc[-1]


def test_dict_mode_universe_param_rejected():
    with pytest.raises(TypeError, match="dict 模式"):
        @factor_def(**_kw(arg_mode="dict"))
        def dict_univ(data, *, universe=None):
            """dict + universe conflict."""
            return data["close"].iloc[-1]


def test_inject_universe_requires_kwarg_in_positional():
    with pytest.raises(TypeError, match="universe"):
        @factor_def(**_kw(inject_universe=True))
        def no_univ_param(close):
            """inject_universe without kwarg."""
            return close.iloc[-1]


def test_unknown_kwonly_rejected():
    with pytest.raises(TypeError, match="keyword-only"):
        @factor_def(**_kw())
        def extra_kw(close, *, window=20):
            """unknown kwonly."""
            return close.iloc[-1]


# ---------------------------------------------------------------------------
# 5. 返回非 Series → execute 层 TypeError
# ---------------------------------------------------------------------------


def test_non_series_return_raises(loader):
    @factor_def(
        factor_code="BAD_RET_FN",
        author="test",
        origin="self_built",
        category="test",
        market="cn",
        dependencies=(Dependency("close", window=2),),
    )
    def bad_ret_fn(close):
        """returns DataFrame instead of Series."""
        return close

    with pytest.raises(TypeError, match="必须返回 pd.Series"):
        _run(bad_ret_fn, loader)
