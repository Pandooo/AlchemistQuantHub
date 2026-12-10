"""证券代码标准化与风格翻译 — 统一物理层为 Wind 格式 (XXXXXX.XX)。

物理存储层统一归一化为 Wind 风格 (``600519.SH`` / ``000001.SZ`` / ``920402.BJ``)，
消费出口按 ``code_style`` 统一翻译列名或索引，支持：

- ``'wind'``      : ``600519.SH`` / ``000001.SZ`` / ``920402.BJ``（默认）
- ``'ricequant'`` : ``600519.XSHG`` / ``000001.XSHE`` / ``920402.BJSE``
- ``'secucode'``  : ``600519`` / ``000001`` / ``920402``（纯数字）

非 A 股代码（美股/港股/期货/场外基金/自定义标识符）原样透传（幂等）。
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pandas as pd

CodeStyle = Literal["wind", "ricequant", "secucode"]
VALID_CODE_STYLES: tuple[CodeStyle, ...] = ("wind", "ricequant", "secucode")

# Wind <-> RiceQuant 后缀映射
_WIND_TO_RQ: dict[str, str] = {"SH": "XSHG", "SZ": "XSHE", "BJ": "BJSE"}
_RQ_TO_WIND: dict[str, str] = {v: k for k, v in _WIND_TO_RQ.items()}
_RQ_DOT_TO_WIND: dict[str, str] = {f".{v}": f".{k}" for k, v in _WIND_TO_RQ.items()}

# 前缀式: SH600519 / sz000001 / BJ920402
_PREFIX_PATTERN = re.compile(r"^(SH|SZ|BJ)(\d{6})$", re.IGNORECASE)
# 后缀无点式: 600519SH / 000001SZ
_SUFFIX_NO_DOT_PATTERN = re.compile(r"^(\d{6})(SH|SZ|BJ)$", re.IGNORECASE)
# 点分式: 600519.SH / 000001.XSHE / 430047.BJSE
_DOTTED_PATTERN = re.compile(r"^(\d{6})\.(SH|SZ|BJ|XSHG|XSHE|BJSE)$", re.IGNORECASE)
# 纯 6 位数字
_PURE_DIGIT = re.compile(r"^\d{6}$")


def _exchange_suffix_for_stock(code: str) -> str:
    """根据 A 股股票代码前缀推断交易所后缀。

    920xxx 为北交所代码段，必须在 "9 开头 -> .SH" 之前判定；
    4/8 开头归北交所/新三板 (.BJ)，6/9 开头归上交所 (.SH)，其余归深交所 (.SZ)。
    """
    if code.startswith(("43", "83", "87", "88", "92")):
        return ".BJ"
    c = code[0]
    if c in ("4", "8"):
        return ".BJ"
    if c in ("6", "9"):
        return ".SH"
    return ".SZ"


def _exchange_suffix_for_index(code: str) -> str:
    """根据 A 股指数代码推断交易所后缀。"""
    if code.startswith("399"):
        return ".SZ"
    return ".SH"


def _exchange_suffix_for_fund(code: str) -> str:
    """根据 A 股场内基金代码推断交易所后缀。"""
    c = code[0]
    if c in ("1", "5"):
        return ".SH"
    return ".SZ" if c in ("0", "1", "2") else ".SH"


_SUFFIX_DISPATCH = {
    "stock": _exchange_suffix_for_stock,
    "index": _exchange_suffix_for_index,
    "fund": _exchange_suffix_for_fund,
}


def _digit_to_wind(s: str, asset_cat: str = "stock") -> str:
    """纯数字代码 -> Wind 后缀。"""
    code = s.zfill(6)
    suffix_fn = _SUFFIX_DISPATCH.get(asset_cat, _exchange_suffix_for_stock)
    return f"{code}{suffix_fn(code)}"


def normalize_symbol(raw: str, asset_cat: str = "stock") -> str:
    """将单个证券代码标准化为 Wind 格式 (XXXXXX.SH / .SZ / .BJ)。

    不可识别格式（美股、港股、期货合约、宏观指标代码等）原样返回。
    """
    s = str(raw).strip()

    m = _DOTTED_PATTERN.match(s)
    if m:
        code, suffix = m.group(1), m.group(2).upper()
        suffix = _RQ_DOT_TO_WIND.get(f".{suffix}", f".{suffix}")
        return f"{code}{suffix}"

    m = _PREFIX_PATTERN.match(s)
    if m:
        exchange, code = m.group(1).upper(), m.group(2)
        return f"{code}.{exchange}"

    m = _SUFFIX_NO_DOT_PATTERN.match(s)
    if m:
        code, exchange = m.group(1), m.group(2).upper()
        return f"{code}.{exchange}"

    if _PURE_DIGIT.match(s):
        return _digit_to_wind(s, asset_cat=asset_cat)

    return s


def normalize_symbol_series(series: pd.Series, asset_cat: str = "stock") -> pd.Series:
    """矢量化标准化长表代码列（仅对唯一值计算一次正则映射）。"""
    mapping = {value: normalize_symbol(value, asset_cat) for value in series.unique()}
    return series.map(mapping)


def normalize_columns(df: pd.DataFrame, asset_cat: str = "stock") -> pd.DataFrame:
    """标准化 DataFrame 列名到 Wind 格式（支持普通 Index 与 MultiIndex）。"""
    if isinstance(df.columns, pd.MultiIndex):
        new_levels = []
        for i in range(df.columns.nlevels):
            level_vals = df.columns.get_level_values(i)
            if any(
                _PURE_DIGIT.match(str(v))
                or _DOTTED_PATTERN.match(str(v))
                or _PREFIX_PATTERN.match(str(v))
                or _SUFFIX_NO_DOT_PATTERN.match(str(v))
                for v in level_vals[:5]
            ):
                new_levels.append([normalize_symbol(str(v), asset_cat) for v in level_vals])
            else:
                new_levels.append(list(level_vals))
        out = df.copy(deep=False)
        out.columns = pd.MultiIndex.from_arrays(new_levels, names=df.columns.names)
        return out

    new_cols = pd.Index(
        [normalize_symbol(str(c), asset_cat) for c in df.columns],
        name=df.columns.name,
    )
    out = df.copy(deep=False)
    out.columns = new_cols
    return out


def normalize_dict_columns(
    fitted: dict[str, pd.DataFrame],
    asset_cat: str = "stock",
) -> dict[str, pd.DataFrame]:
    """批量标准化 ``dict[indicator -> DataFrame]`` 的列名。"""
    return {k: normalize_columns(v, asset_cat) for k, v in fitted.items()}


def parse_asset_cat(matrix_name: str) -> str:
    """从约定命名的 matrix 名启发式解析资产子类别，未知默认 ``'stock'``。"""
    parts = [p.lower() for p in matrix_name.split("_") if p]
    for token in ("index", "fund", "stock"):
        if token in parts:
            return token
    if len(parts) >= 4:
        return parts[3]
    return "stock"


def translate(symbol: str, target: CodeStyle) -> str:
    """单代码翻译到目标风格 (``'wind'`` / ``'ricequant'`` / ``'secucode'``)，幂等。"""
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
        # 支持前缀式/后缀无点式输入先归一化再翻译
        norm = normalize_symbol(s)
        if norm != s:
            return translate(norm, target)
        return s

    if target == "secucode":
        return s.zfill(6) if len(s) <= 6 else s
    wind = _digit_to_wind(s)
    if target == "wind":
        return wind
    if target == "ricequant":
        return translate(wind, "ricequant")
    raise ValueError(f"unknown code_style: {target!r}")


def translate_columns(df: pd.DataFrame, target: CodeStyle) -> pd.DataFrame:
    """翻译 DataFrame 列名到 target 风格（浅拷贝，不复制底层数值块）。"""
    if df is None or df.empty or not len(df.columns):
        return df
    if isinstance(df.columns, pd.MultiIndex):
        new_levels = [
            [translate(v, target) if isinstance(v, str) else v for v in lvl]
            for lvl in df.columns.levels
        ]
        new_columns = df.columns.set_levels(new_levels)
    else:
        new_columns = pd.Index(
            [translate(c, target) if isinstance(c, str) else c for c in df.columns],
            name=df.columns.name,
        )
    if new_columns.equals(df.columns):
        return df
    out = df.copy(deep=False)
    out.columns = new_columns
    return out


def translate_index(
    obj: pd.Series | pd.DataFrame,
    target: CodeStyle,
) -> pd.Series | pd.DataFrame:
    """翻译 Series.index / DataFrame.index 到 target 风格（浅拷贝）。"""
    if obj is None or obj.empty:
        return obj
    if isinstance(obj.index, pd.MultiIndex):
        new_levels = [
            [translate(v, target) if isinstance(v, str) else v for v in lvl]
            for lvl in obj.index.levels
        ]
        new_index = obj.index.set_levels(new_levels)
    else:
        new_index = pd.Index(
            [translate(c, target) if isinstance(c, str) else c for c in obj.index],
            name=obj.index.name,
        )
    if new_index.equals(obj.index):
        return obj
    out = obj.copy(deep=False)
    out.index = new_index
    return out


@lru_cache(maxsize=1)
def default_code_style() -> CodeStyle:
    """默认出口代码风格。

    优先级: 环境变量 ``MATRIX_CODE_STYLE`` > 当前工作目录 ``config/settings.yaml``
    的 ``data.code_style``（可选） > ``'wind'``。
    """
    env_val = os.environ.get("MATRIX_CODE_STYLE", "").strip().lower()
    if env_val in VALID_CODE_STYLES:
        return env_val  # type: ignore[return-value]

    settings_path = Path.cwd() / "config" / "settings.yaml"
    if settings_path.is_file():
        try:
            import yaml

            cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
            v = cfg.get("data", {}).get("code_style")
            if v in VALID_CODE_STYLES:
                return v  # type: ignore[return-value]
        except Exception:
            pass
    return "wind"


def resolve_code_style(code_style: CodeStyle | None) -> CodeStyle:
    """规范化入参 — None 走 default_code_style()，否则校验合法性。"""
    if code_style is None:
        return default_code_style()
    if code_style not in VALID_CODE_STYLES:
        raise ValueError(
            f"unknown code_style: {code_style!r}; supported: {VALID_CODE_STYLES}"
        )
    return code_style
