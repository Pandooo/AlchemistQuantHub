"""字段映射 — rqalpha 字段名 → matrix unique_name + 上市日 / symbol 后缀规则.

设计:
- 默认映射放在 yaml 配置 (本模块同级 default_mapping.yaml), 不写死 Python 常量
- 调用方可在 RQAlphaPlusRunner.run / MatrixDataMod 配置里覆盖任意条
- secucode↔obid 后缀规则随中国 A 股交易所编码惯例固定 (代码内, 不可配置)
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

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
    """secucode (纯数字) → rqalpha order_book_id (含 .XSHE/.XSHG/.XBEI)."""
    if "." in secucode:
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
