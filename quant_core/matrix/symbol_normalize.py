"""资产代码标准化 — 统一为 Wind 格式 (XXXXXX.XX)。

不同数据源的代码格式不统一 (纯数字 / SHxxxxxx / xxxxxx.XSHG 等),
matrix 层在 build 时统一标准化, 确保跨源可 join。

目标格式: 600591.SH / 000001.SZ / 430047.BJ
"""

from __future__ import annotations

import re

import pandas as pd

# ── 交易所后缀映射 ──

# RiceQuant 格式 → Wind 格式
_RQ_TO_WIND = {
    ".XSHG": ".SH",
    ".XSHE": ".SZ",
    ".BJSE": ".BJ",
}

# 前缀式 → 拆分 (SH600519 → 600519, SH)
_PREFIX_PATTERN = re.compile(r"^(SH|SZ|BJ)(\d{6})$", re.IGNORECASE)
# 后缀无点式 → 拆分 (600519SH → 600519, SH)
_SUFFIX_NO_DOT_PATTERN = re.compile(r"^(\d{6})(SH|SZ|BJ)$", re.IGNORECASE)
# 已有点分格式 → 验证 (600519.SH / 000001.XSHE / 430047.BJSE)
_DOTTED_PATTERN = re.compile(r"^(\d{6})\.(SH|SZ|BJ|XSHG|XSHE|BJSE)$", re.IGNORECASE)
# 纯数字 6 位
_PURE_DIGIT = re.compile(r"^\d{6}$")


def _exchange_suffix_for_stock(code: str) -> str:
    """根据 A 股股票代码前缀推断交易所后缀。

    ★ 920xxx 是北交所 2024-06 启用的新代码段, 必须在 "9 开头 → 上交所" 之前判 ——
      否则 348 只北交所股票 (硅烷科技 920402 / 天润科技 920564 …) 会被标成 `.SH`。
      能拿到数据源的交易所字段时优先用真值, 这里只是最后的兜底猜测。
    """
    if code.startswith("920"):
        return ".BJ"
    c = code[0]
    if c in ("0", "2", "3"):
        return ".SZ"
    if c in ("6", "9"):
        return ".SH"
    if c in ("4", "8"):
        return ".BJ"
    return ".SZ"


def _exchange_suffix_for_index(code: str) -> str:
    """根据 A 股指数代码推断交易所后缀。"""
    if code.startswith("399"):
        return ".SZ"
    return ".SH"


def _exchange_suffix_for_fund(code: str) -> str:
    c = code[0]
    if c in ("1", "5"):
        return ".SH"
    if c in ("1",):
        return ".SZ"
    return ".SZ" if c in ("0", "1", "2") else ".SH"


# asset_cat → suffix 推断函数
_SUFFIX_DISPATCH = {
    "stock": _exchange_suffix_for_stock,
    "index": _exchange_suffix_for_index,
    "fund": _exchange_suffix_for_fund,
}


def normalize_symbol(raw: str, asset_cat: str = "stock") -> str:
    """将单个资产代码标准化为 Wind 格式。

    Parameters
    ----------
    raw : str
        原始代码, 任意格式
    asset_cat : str
        资产子类别 (stock/index/fund), 用于纯数字代码推断交易所

    Returns
    -------
    str
        Wind 格式代码, 如 '600591.SH'
    """
    s = str(raw).strip()

    # 1. 已有点分格式: 600519.SH / 000001.XSHG
    m = _DOTTED_PATTERN.match(s)
    if m:
        code, suffix = m.group(1), m.group(2).upper()
        suffix = _RQ_TO_WIND.get(f".{suffix}", f".{suffix}")
        return f"{code}{suffix}"

    # 2. 前缀式: SH600519
    m = _PREFIX_PATTERN.match(s)
    if m:
        exchange, code = m.group(1).upper(), m.group(2)
        return f"{code}.{exchange}"

    # 3. 后缀无点: 600519SH
    m = _SUFFIX_NO_DOT_PATTERN.match(s)
    if m:
        code, exchange = m.group(1), m.group(2).upper()
        return f"{code}.{exchange}"

    # 4. 纯 6 位数字: 600519 → 根据 asset_cat 推断
    if _PURE_DIGIT.match(s):
        suffix_fn = _SUFFIX_DISPATCH.get(asset_cat, _exchange_suffix_for_stock)
        return f"{s}{suffix_fn(s)}"

    # 5. 无法识别 → 原样返回 (非 A 股代码、特殊标识等)
    return s


def normalize_symbol_series(series: pd.Series, asset_cat: str = "stock") -> pd.Series:
    """矢量化标准化长表代码列: 只对唯一值各算一次 normalize_symbol, 再 dict 映射回全列。

    事件长表常见 5 万+ 行但仅几千个唯一代码, 逐行 ``.map(lambda s: normalize_symbol(s))``
    每行跑一遍正则; 本函数把正则匹配次数降到唯一值数量级。normalize_symbol 是纯确定性
    函数, 输出与逐行 map 逐字节一致 (含 NaN — pandas dict-map 对 NaN 键正常命中)。

    Parameters
    ----------
    series : pd.Series
        原始代码列 (任意格式, 可含 NaN)
    asset_cat : str
        资产子类别 (stock/index/fund)

    Returns
    -------
    pd.Series
        Wind 格式代码列 (index 不变)
    """
    mapping = {value: normalize_symbol(value, asset_cat) for value in series.unique()}
    return series.map(mapping)


def normalize_columns(
    df: pd.DataFrame,
    asset_cat: str = "stock",
) -> pd.DataFrame:
    """标准化 DataFrame 的 columns (资产代码)。

    支持:
    - 普通 Index columns (OTV/OTTV/OV)
    - MultiIndex columns (OOTV) — 逐 level 标准化含数字代码的层

    Parameters
    ----------
    df : pd.DataFrame
        handler.fit() 产出的 matrix DataFrame
    asset_cat : str
        资产子类别

    Returns
    -------
    pd.DataFrame
        columns 已标准化的 DataFrame (原 df 不修改)
    """
    if isinstance(df.columns, pd.MultiIndex):
        new_levels = []
        for i in range(df.columns.nlevels):
            level_vals = df.columns.get_level_values(i)
            if any(_PURE_DIGIT.match(str(v)) or _DOTTED_PATTERN.match(str(v))
                   for v in level_vals[:5]):
                new_levels.append([normalize_symbol(str(v), asset_cat) for v in level_vals])
            else:
                new_levels.append(list(level_vals))
        df = df.copy()
        df.columns = pd.MultiIndex.from_arrays(new_levels, names=df.columns.names)
        return df

    new_cols = [normalize_symbol(str(c), asset_cat) for c in df.columns]
    df = df.copy()
    df.columns = pd.Index(new_cols, name=df.columns.name)
    return df


def normalize_dict_columns(
    fitted: dict[str, pd.DataFrame],
    asset_cat: str = "stock",
) -> dict[str, pd.DataFrame]:
    """标准化 OTIV handler 返回的 dict[indicator → DataFrame]。"""
    return {k: normalize_columns(v, asset_cat) for k, v in fitted.items()}


def parse_asset_cat(matrix_name: str) -> str:
    """从 matrix_name 解析 asset 子类别 (第 4 段)。

    matrix_name 格式: <src>_<region>_<asset>_<cat>_...
    例: gild_cn_eq_stock_quote_1d_close → 'stock'
    """
    parts = matrix_name.split("_")
    if len(parts) >= 4:
        return parts[3]
    return "stock"
