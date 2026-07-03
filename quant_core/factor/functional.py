"""quant_core.factor.functional — function + 装饰器形态的因子声明层 (factor_def).

★ 定位: 装饰器只是「声明形态」的语法糖 — 内部用 type() 动态生成 BaseFactor 子类,
之后 FactorClassRegistry → FactorRunner → execute_factor 全链路与 class 形态完全一致,
不引入第二条执行路径。借鉴 XRQuant `@factor(inputs=...)` 的「函数收窗口、返截面」心智,
但语义全部是 AQH 原生契约 (Dependency / 逐 bar 只读窗口 / 返回 pd.Series)。

用法::

    from quant_core.factor import Dependency, factor_def

    @factor_def(
        factor_code="MOM_20_FN",
        author="panyue",
        origin="matrix_derived",
        category="momentum",
        market="cn",
        dependencies=(
            Dependency("ricequant_cn_eq_stock_quote_1d_close", window=21),
            Dependency("ricequant_cn_eq_stock_quote_1d_turnover", window=21),
        ),
    )
    def mom_20_fn(close, turnover):
        \"\"\"20 日动量 × 平均换手。\"\"\"
        return (close.iloc[-1] / close.iloc[0] - 1.0) * turnover.mean()

参数映射两模式 (arg_mode):
- "positional" (默认惯用): fn 的位置参数按 dependencies 声明顺序一一对应各 dep 的
  窗口 DataFrame; 个数不匹配在装饰期立即 TypeError。keyword-only 参数 `data_meta` /
  `universe` (inject_universe=True 时) 由 wrapper 转发。
- "dict": fn(data) 收到与 class calc 完全相同的 dict[field -> DataFrame]; 适用于
  需要访问 MODEL_UNIVERSE_FIELD、动态字段名等场景。
- "auto": 恰 1 个位置参数且名为 `data` → dict, 否则 positional。

边界:
- handle_artifacts 不支持 function 形态 — 需要模型/checkpoint 调度 hook 的因子请用 class。
- 因子间依赖走既有机制 Dependency("<FACTOR_CODE>"); 装饰后的名字绑定的是生成类,
  不能再被其他函数当普通函数调用 (复用逻辑请抽 `_` 前缀 helper 或 ops/<user>/)。
- StateIndex 扫描 / standard 入库依赖装饰器 keyword 的「可解析字面量子集」
  (见 factor/README.md 双形态约束表); runtime 不受此限制。

★ 实现纪律: 生成的 calc 禁止用 functools.wraps 包裹 — execute_factor 用
inspect.signature(instance.calc) 探测 data_meta 参数 (execute.py), wraps 会把签名
伪装成用户函数的而破坏探测。
"""

from __future__ import annotations

import inspect
from typing import Any, Callable

import pandas as pd

from quant_core.factor.base import (
    BaseFactor,
    Dependency,
    Mask,
    MODEL_UNIVERSE_FIELD,
    PostProcess,
)

__all__ = ["factor_def"]

_ARG_MODES = ("auto", "positional", "dict")


def factor_def(
    *,
    # ── 必填元信息 (与 BaseFactor 类属性 1:1) ──
    factor_code: str,
    author: str,
    origin: str,
    category: str,
    market: str,
    dependencies: tuple[Dependency | str, ...] | list[Dependency | str],
    # ── 有合理默认的元信息 ──
    factor_name: str = "",
    version: str = "0.1.0",
    frequency: str = "D",
    description: str = "",
    # ── 行为属性透传 ──
    masks: tuple[Mask, ...] = (),
    post_processing: tuple[PostProcess, ...] = (),
    inject_universe: bool = False,
    universe: str | None = None,
    # ── 装饰器专属 ──
    arg_mode: str = "auto",
    class_name: str | None = None,
) -> Callable[[Callable[..., pd.Series]], type[BaseFactor]]:
    """把纯函数声明为因子: 返回动态生成的 BaseFactor 子类 (绑定回原函数名)。"""

    normalized_deps = _normalize_dependencies(factor_code, dependencies)
    _validate_origin(factor_code, origin)
    if arg_mode not in _ARG_MODES:
        raise ValueError(
            f"factor_def({factor_code}): arg_mode={arg_mode!r} 非法, 取值 {_ARG_MODES}"
        )

    def decorator(fn: Callable[..., pd.Series]) -> type[BaseFactor]:
        if not callable(fn) or isinstance(fn, type):
            raise TypeError(
                f"factor_def({factor_code}): 只能装饰函数, 收到 {fn!r}; "
                "class 形态请直接继承 BaseFactor"
            )
        fn_name = fn.__name__
        if fn_name.startswith("_"):
            raise ValueError(
                f"factor_def({factor_code}): 函数名 {fn_name!r} 以下划线开头 — "
                "FactorClassRegistry 会跳过 `_` 开头的模块级名字导致因子静默失明; 请改名"
            )

        resolved_description = description or _first_docstring_line(fn)
        if not resolved_description:
            raise ValueError(
                f"factor_def({factor_code}): description 为空且函数无 docstring; "
                "二者至少提供其一 (REQUIRED_FIELDS 强制)"
            )

        mode, wants_meta, wants_universe = _resolve_signature(
            factor_code, fn, normalized_deps, arg_mode, inject_universe,
        )

        cls_name = class_name or _camel(fn_name)
        calc = _make_calc(fn, tuple(d.field for d in normalized_deps), mode, wants_meta, wants_universe)
        attrs: dict[str, Any] = {
            "factor_code": factor_code,
            "factor_name": factor_name or fn_name,
            "author": author,
            "version": version,
            "category": category,
            "market": market,
            "frequency": frequency,
            "description": resolved_description,
            "origin": origin,
            "dependencies": normalized_deps,
            "masks": tuple(masks),
            "post_processing": tuple(post_processing),
            "inject_universe": inject_universe,
            "universe": universe,
            "calc": calc,
            # ★ registry 发现条件: __module__ 必须等于宿主模块名 (load_factor_classes
            #   只收 obj.__module__ == module.__name__ 的类), type() 默认会指到本文件。
            "__module__": fn.__module__,
            "__qualname__": cls_name,
            "__doc__": fn.__doc__,
            # 形态标记 + 原函数句柄 (测试直调 / 工具 introspect 用)
            "__factor_def__": True,
            "_calc_fn": staticmethod(fn),
            "_arg_mode": mode,
        }
        return type(cls_name, (BaseFactor,), attrs)

    return decorator


# ---------------------------------------------------------------------------
# 内部
# ---------------------------------------------------------------------------


def _normalize_dependencies(
    factor_code: str,
    dependencies: tuple[Dependency | str, ...] | list[Dependency | str],
) -> tuple[Dependency, ...]:
    if isinstance(dependencies, (str, Dependency)):
        dependencies = (dependencies,)
    normalized: list[Dependency] = []
    for item in dependencies:
        if isinstance(item, Dependency):
            normalized.append(item)
        elif isinstance(item, str):
            normalized.append(Dependency(field=item, window=1))
        else:
            raise TypeError(
                f"factor_def({factor_code}): dependencies 元素必须是 Dependency 或 str, "
                f"收到 {type(item).__name__}"
            )
    if not normalized:
        raise ValueError(f"factor_def({factor_code}): dependencies 不能为空")
    return tuple(normalized)


def _validate_origin(factor_code: str, origin: str) -> None:
    from quant_core.factor.validators import ALLOWED_ORIGINS

    if origin not in ALLOWED_ORIGINS:
        raise ValueError(
            f"factor_def({factor_code}): origin={origin!r} 不在合法取值 "
            f"{sorted(ALLOWED_ORIGINS)} 内"
        )


def _first_docstring_line(fn: Callable[..., Any]) -> str:
    doc = inspect.getdoc(fn) or ""
    for line in doc.splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _camel(name: str) -> str:
    return "".join(part.capitalize() or "_" for part in name.split("_"))


def _resolve_signature(
    factor_code: str,
    fn: Callable[..., Any],
    deps: tuple[Dependency, ...],
    arg_mode: str,
    inject_universe: bool,
) -> tuple[str, bool, bool]:
    """解析 fn 签名 → (mode, wants_meta, wants_universe), 装饰期 fail-fast。"""
    sig = inspect.signature(fn)
    positional: list[str] = []
    kwonly: set[str] = set()
    for name, param in sig.parameters.items():
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD):
            positional.append(name)
        elif param.kind == param.KEYWORD_ONLY:
            kwonly.add(name)
        elif param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            raise TypeError(
                f"factor_def({factor_code}): 函数 {fn.__name__} 不允许 *args/**kwargs — "
                "参数必须与 dependencies 一一对应 (positional) 或单一 data (dict)"
            )

    unknown_kwonly = kwonly - {"data_meta", "universe"}
    if unknown_kwonly:
        raise TypeError(
            f"factor_def({factor_code}): 不认识的 keyword-only 参数 {sorted(unknown_kwonly)}; "
            "仅支持 data_meta / universe"
        )
    wants_meta = "data_meta" in kwonly
    wants_universe = "universe" in kwonly

    if arg_mode == "dict" or (
        arg_mode == "auto" and len(positional) == 1 and positional[0] == "data"
    ):
        mode = "dict"
        if len(positional) != 1:
            raise TypeError(
                f"factor_def({factor_code}): arg_mode='dict' 要求恰 1 个位置参数 (data), "
                f"实际 {len(positional)} 个: {positional}"
            )
        if wants_universe:
            raise TypeError(
                f"factor_def({factor_code}): dict 模式下不接受 universe 参数 — "
                f"请直接从 data[{MODEL_UNIVERSE_FIELD!r}] 读取"
            )
    else:
        mode = "positional"
        if len(positional) != len(deps):
            dep_fields = [d.field for d in deps]
            raise TypeError(
                f"factor_def({factor_code}): 函数 {fn.__name__} 声明 {len(positional)} 个"
                f"位置参数 {positional}, 但 dependencies 有 {len(deps)} 项 {dep_fields}; "
                "positional 模式要求一一对应 (顺序=dependencies 声明顺序)。"
                "若确需整包 dict, 请把参数改为单一 `data` 或显式 arg_mode='dict'"
            )
        if inject_universe and not wants_universe:
            raise TypeError(
                f"factor_def({factor_code}): inject_universe=True 时 positional 模式要求 "
                "keyword-only 参数 `universe` (def fn(a, b, *, universe=None)); "
                "或改用 dict 模式自行读取 MODEL_UNIVERSE_FIELD"
            )
    return mode, wants_meta, wants_universe


def _make_calc(
    fn: Callable[..., Any],
    dep_fields: tuple[str, ...],
    mode: str,
    wants_meta: bool,
    wants_universe: bool,
):
    """生成精确签名的 calc — 二选一签名兼容 execute_factor 的 inspect 探测与
    validators 的 calc 签名白名单; 严禁 functools.wraps (见模块 docstring)。"""
    if mode == "dict":
        if wants_meta:
            def calc(self, data, *, data_meta=None):
                return fn(data, data_meta=data_meta)
        else:
            def calc(self, data):
                return fn(data)
        return calc

    if wants_meta:
        def calc(self, data, *, data_meta=None):
            kwargs: dict[str, Any] = {"data_meta": data_meta}
            if wants_universe:
                kwargs["universe"] = data.get(MODEL_UNIVERSE_FIELD)
            return fn(*(data[f] for f in dep_fields), **kwargs)
    else:
        def calc(self, data):
            if wants_universe:
                return fn(
                    *(data[f] for f in dep_fields),
                    universe=data.get(MODEL_UNIVERSE_FIELD),
                )
            return fn(*(data[f] for f in dep_fields))
    return calc
