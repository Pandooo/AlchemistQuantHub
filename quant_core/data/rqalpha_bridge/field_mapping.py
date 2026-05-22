"""字段映射 — rqalpha 字段名 → matrix unique_name + 上市日 / symbol 后缀规则.

设计:
- 默认映射放在 yaml 配置 (本模块同级 default_mapping.yaml), 不写死 Python 常量
- 调用方可在 RQAlphaPlusRunner.run / MatrixDataMod 配置里覆盖任意条
- secucode↔obid 后缀规则随中国 A 股交易所编码惯例固定 (代码内, 不可配置)
- 代码标准化 (项目 .SZ/.SH ↔ rqalpha .XSHE/.XSHG): 优先调 rqdatac.id_convert
  (官方 SDK, 涵盖股票/期货/期权/北交所); rqdatac 未初始化或异常时降级到本地纯字符串规则
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import yaml

_DEFAULT_MAPPING_FILE = Path(__file__).parent / "default_mapping.yaml"


@lru_cache(maxsize=1)
def _load_default_yaml() -> dict[str, Any]:
    if not _DEFAULT_MAPPING_FILE.exists():
        return {}
    with open(_DEFAULT_MAPPING_FILE, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def default_field_mapping(instrument_type: str = "CS") -> dict[str, str]:
    """返回某 instrument_type (CS / INDX / FUTURE / ...) 默认字段映射 dict.

    Key = rqalpha 字段名 (open/high/low/close/volume/total_turnover/prev_close/adj_factor)
    Value = matrix unique_name (无 .parquet 后缀)
    缺失字段 = 没有对应 matrix; MatrixDataSource 容错跳过.
    """
    cfg = _load_default_yaml()
    mappings = cfg.get("instrument_field_mapping", {})
    return dict(mappings.get(instrument_type, {}))


def default_listed_date_mapping() -> dict[str, Any]:
    """返回 listed_date 的默认数据合约 (matrix_name + 编码方式).

    Returns
    -------
    {"matrix_name": str, "encoding": "days_since_epoch", "epoch": "YYYY-MM-DD"}
    """
    cfg = _load_default_yaml()
    return dict(cfg.get("listed_date", {}))


# ---- secucode ↔ rqalpha order_book_id (A 股交易所规则) ------------------
def secucode_to_obid(secucode: str, instrument_type: str = "CS") -> str:
    """secucode (纯数字 / 000001.SZ) → rqalpha order_book_id (含 .XSHE/.XSHG/.XBEI)."""
    if "." in secucode:
        parts = secucode.rsplit(".", 1)
        suffix = parts[1]
        _suffix_map = {"SZ": "XSHE", "SH": "XSHG", "BJ": "BJSE"}
        if suffix in _suffix_map:
            return f"{parts[0]}.{_suffix_map[suffix]}"
        return secucode
    s = str(secucode).zfill(6)
    if instrument_type == "INDX":
        if s.startswith("399"):
            return f"{s}.XSHE"
        return f"{s}.XSHG"
    # 股票
    if s[0] in ("6", "9"):
        return f"{s}.XSHG"
    if s.startswith(("000", "001", "002", "003", "300", "301", "200")):
        return f"{s}.XSHE"
    if s.startswith(("43", "82", "83", "87")):
        return f"{s}.XBEI"
    return f"{s}.XSHE"


def obid_to_secucode(order_book_id: str) -> str:
    return order_book_id.split(".")[0]


def obid_to_matrix_col(order_book_id: str) -> str:
    """rqalpha obid (000001.XSHE) → matrix 列名 (000001.SZ)."""
    if "." not in order_book_id:
        return order_book_id
    parts = order_book_id.rsplit(".", 1)
    _rq_to_std = {"XSHE": "SZ", "XSHG": "SH", "BJSE": "BJ", "XBEI": "BJ"}
    suffix = _rq_to_std.get(parts[1])
    if suffix:
        return f"{parts[0]}.{suffix}"
    return order_book_id


# ---- 项目标准代码 ↔ rqalpha order_book_id (双向, 任意格式入口) ------------
_STD_TO_RQ_SUFFIX = {"SZ": "XSHE", "SH": "XSHG", "BJ": "BJSE"}
_RQ_TO_STD_SUFFIX = {v: k for k, v in _STD_TO_RQ_SUFFIX.items()}
_RQ_NATIVE_SUFFIX = {"XSHE", "XSHG", "BJSE", "XBEI", "XHKG", "OF"}


def _to_obid_local(symbol: str) -> str:
    """本地纯字符串规则 — 不依赖 rqdatac, 覆盖 A 股 / 指数 / 北交所 / 期货品种."""
    s = str(symbol).strip()
    if not s:
        return s
    if "." in s:
        code, suffix = s.rsplit(".", 1)
        suffix_u = suffix.upper()
        if suffix_u in _RQ_NATIVE_SUFFIX:
            return f"{code}.{suffix_u}"
        if suffix_u in _STD_TO_RQ_SUFFIX:
            return f"{code}.{_STD_TO_RQ_SUFFIX[suffix_u]}"
        return s  # 未识别后缀 (期权某些格式), 原样
    # 无后缀: 纯数字股票 / 期货品种
    if s.isdigit():
        return secucode_to_obid(s, "CS")
    return s  # 期货品种 (IF2401 等)


def to_obid(symbol: str) -> str:
    """任意输入 → rqalpha order_book_id.

    支持: ``000001.SZ`` / ``000001SZ`` / ``SZ000001`` / 纯数字 ``000001`` /
    已是 rqalpha 格式 ``000001.XSHE`` / 期货 ``IF2401`` / 场外基金 ``000001.OF``.

    流程:
    1. 已是 rqalpha 原生后缀 (XSHE/XSHG/BJSE/XBEI/XHKG/OF) → 原样
    2. 尝试 ``rqdatac.id_convert`` (官方 SDK, 含 instrument cache);
       未 init 或转换失败时回落到本地规则
    """
    if not symbol:
        return symbol
    s = str(symbol).strip()
    if "." in s:
        code, suffix = s.rsplit(".", 1)
        suffix_u = suffix.upper()
        if suffix_u in _RQ_NATIVE_SUFFIX:
            return f"{code}.{suffix_u}"
    try:
        import rqdatac  # type: ignore
        return rqdatac.id_convert(s)
    except Exception:
        return _to_obid_local(s)


def to_std_code(order_book_id: str) -> str:
    """rqalpha order_book_id → 项目标准代码 (.SZ/.SH/.BJ).

    期货 / 场外基金 / 港股等无对应项目后缀的, 原样返回.
    """
    if not order_book_id or "." not in order_book_id:
        return order_book_id
    code, suffix = order_book_id.rsplit(".", 1)
    suffix_u = suffix.upper()
    mapped = _RQ_TO_STD_SUFFIX.get(suffix_u)
    if mapped:
        return f"{code}.{mapped}"
    return order_book_id


def to_obids(symbols: Iterable[str] | None) -> list[str] | None:
    """批量版 to_obid; None 透传, 保留输入顺序."""
    if symbols is None:
        return None
    return [to_obid(s) for s in symbols]
