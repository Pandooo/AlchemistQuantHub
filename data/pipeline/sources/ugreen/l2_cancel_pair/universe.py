"""标的范围判定与交易所归属。

## ★ 归档的交易所后缀不可信

归档目录名 (以及 CSV 内的「万得代码」列) 把**所有沪市非股票品种都标成了 `.SZ`**:
`510010.SZ` (沪市 ETF)、`588000.SZ` (科创 ETF)、`113033.SZ` (沪市可转债) —— 但它们的
数据格式明明是上交所的 (委托类型 `A`/`D`/`S`)。A 股不受影响 (`600000.SH` 正确)。

所以**交易所一律由 6 位代码前缀推定, 不看后缀**; `events.py` 另有一道按委托类型值域的
格式自检, 两者冲突时以实际格式为准并计入 qc。产出的 `symbol` 用推定后的正确后缀。

## 默认口径

2026-09-09 用户裁定 **A 股 + ETF**, 不含 LOF / 可转债 / B 股 / 债券。
注意归档内 **ETF 自 2024 年才出现** (2024 首日 351 只, 2026 首日 585 只);
2017–2023 归档只有 A 股与可转债, 该区间 ETF 口径为空集。
"""

from __future__ import annotations

# ── A 股 ──────────────────────────────────────────────────────────────
# 深市: 000/001 主板, 002/003 原中小板并入主板, 300/301/302 创业板
# 沪市: 600/601/603/605 主板, 688/689 科创板
A_SHARE_SZ = ("000", "001", "002", "003", "300", "301", "302")
A_SHARE_SH = ("600", "601", "603", "605", "688", "689")
# 北交所 (43x/83x/87x/920) 归档内暂未出现 (2017-2026 实测全无); 列出以备将来覆盖。
# 必须与注释声称的范围一致 —— 半覆盖比全不覆盖更糟 (产出一个无声的任意子集)。
A_SHARE_BJ = ("430", "830", "831", "832", "833", "834", "835", "836", "837", "838",
              "839", "870", "871", "872", "873", "874", "875", "876", "877", "878",
              "879", "920")

# ── ETF ───────────────────────────────────────────────────────────────
# 深市: 159 单一段; 沪市: 51x/52x/56x/58x 各段
ETF_SZ = ("159",)
ETF_SH = ("510", "511", "512", "513", "515", "516", "517", "518",
          "520", "560", "561", "562", "563", "588", "589")

UNIVERSE_PRESETS = {
    "a_share": {"A"},
    "a_share_etf": {"A", "ETF"},
    "all": None,          # 不过滤
}
DEFAULT_UNIVERSE = "a_share_etf"

_KIND_BY_PREFIX: dict[str, tuple[str, str]] = {}       # 前缀 -> (品种, 交易所)
for _p in A_SHARE_SZ:
    _KIND_BY_PREFIX[_p] = ("A", "SZ")
for _p in A_SHARE_SH:
    _KIND_BY_PREFIX[_p] = ("A", "SH")
for _p in A_SHARE_BJ:
    _KIND_BY_PREFIX[_p] = ("A", "BJ")
for _p in ETF_SZ:
    _KIND_BY_PREFIX[_p] = ("ETF", "SZ")
for _p in ETF_SH:
    _KIND_BY_PREFIX[_p] = ("ETF", "SH")


def code_of(name: str) -> str:
    """从归档目录名取 6 位代码 (`510010.SZ` → `510010`)。"""
    return name.split(".")[0]


def classify(name: str) -> str:
    """品种标签: ``A`` / ``ETF`` / ``OTHER``。只看代码, 不看后缀。"""
    code = code_of(name)
    if len(code) != 6 or not code.isdigit():
        return "OTHER"
    return _KIND_BY_PREFIX.get(code[:3], ("OTHER", ""))[0]


def exchange_of(name: str) -> str:
    """交易所归属: ``SH`` / ``SZ`` / ``BJ``; 口径外品种返回 ``""``。

    **不采信归档后缀** —— 归档把沪市 ETF / 可转债一律标成 `.SZ`。
    """
    code = code_of(name)
    if len(code) != 6 or not code.isdigit():
        return ""
    return _KIND_BY_PREFIX.get(code[:3], ("", ""))[1]


def normalize_symbol(name: str) -> str:
    """归一为带正确交易所后缀的代码; 口径外品种原样返回。"""
    ex = exchange_of(name)
    return f"{code_of(name)}.{ex}" if ex else name


def make_filter(universe: str = DEFAULT_UNIVERSE):
    """返回 ``归档目录名 -> bool`` 判定函数。"""
    if universe not in UNIVERSE_PRESETS:
        raise ValueError(f"未知 universe 口径: {universe}; 可选 {sorted(UNIVERSE_PRESETS)}")
    keep = UNIVERSE_PRESETS[universe]
    if keep is None:
        return lambda _s: True
    return lambda s: classify(s) in keep
