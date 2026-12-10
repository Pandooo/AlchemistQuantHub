"""Feature Skill 内置证券代码归一化与风格翻译（零外部依赖，默认 Wind 风格）。"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Literal

import pandas as pd

CodeStyle = Literal["wind", "ricequant", "secucode"]
VALID_CODE_STYLES: tuple[CodeStyle, ...] = ("wind", "ricequant", "secucode")

_WIND_TO_RQ: dict[str, str] = {"SH": "XSHG", "SZ": "XSHE", "BJ": "BJSE"}
_RQ_TO_WIND: dict[str, str] = {v: k for k, v in _WIND_TO_RQ.items()}
_RQ_DOT_TO_WIND: dict[str, str] = {f".{v}": f".{k}" for k, v in _WIND_TO_RQ.items()}

_PREFIX_PATTERN = re.compile(r"^(SH|SZ|BJ)(\d{6})$", re.IGNORECASE)
_SUFFIX_NO_DOT_PATTERN = re.compile(r"^(\d{6})(SH|SZ|BJ)$", re.IGNORECASE)
_DOTTED_PATTERN = re.compile(r"^(\d{6})\.(SH|SZ|BJ|XSHG|XSHE|BJSE)$", re.IGNORECASE)
_PURE_DIGIT = re.compile(r"^\d{6}$")


def _exchange_suffix_for_stock(code: str) -> str:
    if code.startswith(("43", "83", "87", "88", "92")):
        return ".BJ"
    c = code[0]
    if c in ("4", "8"):
        return ".BJ"
    if c in ("6", "9"):
        return ".SH"
    return ".SZ"


def normalize_symbol(raw: str) -> str:
    """将证券代码标准化为 Wind 格式（XXXXXX.SH/.SZ/.BJ）；非 A 股代码原样透传。"""
    s = str(raw).strip()
    m = _DOTTED_PATTERN.match(s)
    if m:
        code, suffix = m.group(1), m.group(2).upper()
        return f"{code}{_RQ_DOT_TO_WIND.get(f'.{suffix}', f'.{suffix}')}"
    m = _PREFIX_PATTERN.match(s)
    if m:
        return f"{m.group(2)}.{m.group(1).upper()}"
    m = _SUFFIX_NO_DOT_PATTERN.match(s)
    if m:
        return f"{m.group(1)}.{m.group(2).upper()}"
    if _PURE_DIGIT.match(s):
        return f"{s}{_exchange_suffix_for_stock(s)}"
    return s


def normalize_symbol_series(series: pd.Series) -> pd.Series:
    mapping = {value: normalize_symbol(value) for value in series.unique()}
    return series.map(mapping)


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    new_cols = pd.Index([normalize_symbol(str(c)) for c in df.columns], name=df.columns.name)
    out = df.copy(deep=False)
    out.columns = new_cols
    return out


def translate(symbol: str, target: CodeStyle) -> str:
    if not isinstance(symbol, str) or not symbol:
        return symbol
    s = symbol.strip()
    if "." in s:
        code, sfx = s.rsplit(".", 1)
        sfx_u = sfx.upper()
        if target == "secucode":
            return code if code.isdigit() else s
        if target == "wind":
            if sfx_u in _WIND_TO_RQ:
                return f"{code}.{sfx_u}"
            if sfx_u in _RQ_TO_WIND:
                return f"{code}.{_RQ_TO_WIND[sfx_u]}"
            return s
        if target == "ricequant":
            if sfx_u in _RQ_TO_WIND:
                return f"{code}.{sfx_u}"
            if sfx_u in _WIND_TO_RQ:
                return f"{code}.{_WIND_TO_RQ[sfx_u]}"
            return s
        raise ValueError(f"unknown code_style: {target!r}")
    if not s.isdigit():
        norm = normalize_symbol(s)
        return translate(norm, target) if norm != s else s
    if target == "secucode":
        return s.zfill(6) if len(s) <= 6 else s
    wind = normalize_symbol(s.zfill(6))
    return wind if target == "wind" else translate(wind, target)


def translate_columns(df: pd.DataFrame, target: CodeStyle) -> pd.DataFrame:
    if df is None or df.empty or not len(df.columns):
        return df
    new_cols = pd.Index(
        [translate(c, target) if isinstance(c, str) else c for c in df.columns],
        name=df.columns.name,
    )
    if new_cols.equals(df.columns):
        return df
    out = df.copy(deep=False)
    out.columns = new_cols
    return out


@lru_cache(maxsize=1)
def default_code_style() -> CodeStyle:
    env_val = os.environ.get("FEATURE_CODE_STYLE") or os.environ.get("MATRIX_CODE_STYLE") or ""
    env_val = env_val.strip().lower()
    if env_val in VALID_CODE_STYLES:
        return env_val  # type: ignore[return-value]
    return "wind"


def resolve_code_style(code_style: CodeStyle | None) -> CodeStyle:
    if code_style is None:
        return default_code_style()
    if code_style not in VALID_CODE_STYLES:
        raise ValueError(f"unknown code_style: {code_style!r}; supported: {VALID_CODE_STYLES}")
    return code_style
