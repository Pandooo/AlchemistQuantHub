"""matrix 出口代码风格翻译.

matrix 物理层永远存 Wind 格式 (.SH/.SZ/.BJ, 由 raw_to_matrix + symbol_normalize
统一归一化); MatrixAdapter 在数据出口按 ``code_style`` 配置统一翻译列名 / Series.index,
让下游消费者 (factor / strategy / rqalpha_bridge / web) 拿到的代码格式一致.

支持的风格:

- ``'wind'``      : ``600519.SH`` / ``000001.SZ`` / ``430047.BJ`` (matrix 物理存储)
- ``'ricequant'`` : ``600519.XSHG`` / ``000001.XSHE`` / ``430047.BJSE`` (rqalpha order_book_id)
- ``'secucode'``  : ``600519`` / ``000001`` / ``430047`` (纯数字)

默认值从 ``config/settings.yaml`` 的 ``data.code_style`` 读, 缺省 ``'wind'``.
单 adapter 实例的 ``code_style`` 在构造时纲定, 之后不变 — 同一个 adapter 实例
的所有出口都是一种格式, 避免下游 join 时出现格式 gap.
(``rqalpha_bridge`` 在桥接边界显式消费 ``code_style='ricequant'``.)

期货品种 / 港股 / 场外基金 / 期权代码不动 (没有 wind/rq 风格分歧).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml

CodeStyle = Literal["wind", "ricequant", "secucode"]

_VALID_STYLES: tuple[CodeStyle, ...] = ("wind", "ricequant", "secucode")

# Wind ↔ rqalpha 后缀映射
_WIND_TO_RQ = {"SH": "XSHG", "SZ": "XSHE", "BJ": "BJSE"}
_RQ_TO_WIND = {v: k for k, v in _WIND_TO_RQ.items()}

# 期货品种 / 港股 / 场外基金 / 北交所旧编码 — 不动
_PASSTHROUGH_SFX = {"OF", "XHKG", "XBEI"}

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _digit_to_wind(s: str) -> str:
    """6 位纯数字 → wind 后缀 (按板块前缀推断, 920xxx 北交所优先于 9 开头上交所)."""
    s = s.zfill(6)
    if s.startswith(("43", "83", "87", "88", "92")):
        return f"{s}.BJ"
    if s[0] in ("6", "9"):
        return f"{s}.SH"
    return f"{s}.SZ"


def translate(symbol: str, target: CodeStyle) -> str:
    """单 symbol → target 风格. 已是目标格式 / 不可识别格式时原样返回 (幂等).

    Parameters
    ----------
    symbol : str
        输入代码 (任意支持的风格): ``000001.SZ`` / ``000001.XSHE`` / ``000001``
    target : {'wind', 'ricequant', 'secucode'}
        目标风格
    """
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
            return s  # 期货 / 港股 / 场外基金 / 期权 / 未识别
        if target == "ricequant":
            if sfx_u in _RQ_TO_WIND:
                return f"{code}.{sfx_u}"
            if sfx_u in _WIND_TO_RQ:
                return f"{code}.{_WIND_TO_RQ[sfx_u]}"
            return s
        raise ValueError(f"unknown code_style: {target!r}")
    # 无 "."  — 纯数字 6 位 / 期货品种 (IF2401) / 其他
    if not s.isdigit():
        return s  # 期货 / 其他 unrecognized
    if target == "secucode":
        return s.zfill(6) if len(s) <= 6 else s
    wind = _digit_to_wind(s)
    if target == "wind":
        return wind
    if target == "ricequant":
        return translate(wind, "ricequant")
    raise ValueError(f"unknown code_style: {target!r}")


def translate_columns(df: pd.DataFrame, target: CodeStyle) -> pd.DataFrame:
    """翻译 DataFrame 列名到 target 风格 (返回浅拷贝, 不动原 df).

    MultiIndex 列 (例: industry dummy 的 ``(industry, stock)``) 翻译每一 level 的
    string 元素 — 非 symbol 格式的 level 值原样返回 (translate 已幂等保护).
    """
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
            [
                translate(c, target) if isinstance(c, str) else c
                for c in df.columns
            ],
            name=df.columns.name,
        )
    if new_columns.equals(df.columns):
        return df
    # ``DataFrame.rename`` deep-copies numeric blocks when pandas CoW is off.
    # Matrix labels are metadata only, so preserve the physical value owner
    # (notably a read-only mmap preload) and replace only the axis object.
    out = df.copy(deep=False)
    out.columns = new_columns
    return out


def translate_index(obj: pd.Series | pd.DataFrame, target: CodeStyle) -> pd.Series | pd.DataFrame:
    """翻译 Series.index / DataFrame.index 到 target 风格.

    用于 state_at (返回 symbol→value Series) 和 row=symbol 的静态 wide 表.
    """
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
            [
                translate(c, target) if isinstance(c, str) else c
                for c in obj.index
            ],
            name=obj.index.name,
        )
    if new_index.equals(obj.index):
        return obj
    out = obj.copy(deep=False)
    out.index = new_index
    return out


@lru_cache(maxsize=1)
def default_code_style() -> CodeStyle:
    """默认 code_style — 读 ``config/settings.yaml`` 的 ``data.code_style``.

    缺省 / 未配置 / 不识别 → ``'wind'`` (标准层 matrix / pools / features 全局统一).
    """
    settings_path = _REPO_ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        try:
            cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
            v = cfg.get("data", {}).get("code_style")
            if v in _VALID_STYLES:
                return v  # type: ignore[return-value]
        except Exception:
            pass
    return "wind"


def resolve_code_style(code_style: CodeStyle | None) -> CodeStyle:
    """规范化入参 — None 走 default_code_style, 否则校验合法性."""
    if code_style is None:
        return default_code_style()
    if code_style not in _VALID_STYLES:
        raise ValueError(
            f"unknown code_style: {code_style!r}; supported: {_VALID_STYLES}"
        )
    return code_style
