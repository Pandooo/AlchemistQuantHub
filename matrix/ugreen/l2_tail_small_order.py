"""尾盘小单中间量 matrix (owner: L2_TAIL_SMALL_ORDER; 研究项目 factor/panyue/tonglian_factors)。

上游 raw (SPEC 0.3.0 起): ``.data/raw/derived/cn_eq_stock_l2_tail_taker/<yyyymmdd>.parquet`` (新口径第一层, 管线
``data/pipeline/sources/ugreen/l2_tail_small_order`` 的 taker-* 命令; 文件名即交易日, 表内无日期列)。
(0.1.0 的旧第一层 cn_eq_stock_l2_tail_small_order 保留不再更新, 本类已不读它。)

六个日频中间量, 与 21 机 AlchemistLevel2 中间层 ``tail_small_order`` 的列一一对应 (口径 = 内部便携包, SPEC §4.1):
    smallbuy_n           尾盘 (成交时刻 ≥ 14:30) 小单 **主动买** 成交笔数                    ≙ bu_n  (便携包逐股一致)
    smallbuy_above_n     其中 成交价 > 收盘价 的笔数                                       ≙ bu_up_n
    smallsell_n          尾盘小单 **主动卖** 成交笔数                                      ≙ sr_n   [对称推断]
    smallsell_below_n    其中 成交价 < 收盘价 的笔数                                       ≙ sr_dn_n [对称推断]
    smallsell_below_qty  成交价 < 收盘价 的小单主动卖成交股数
    smallsell_below_qdev 同上 Σ 股数 × (成交价/收盘 − 1) × 1e4  (÷ qty = sr_dn_dev, bps)
小单 = 单笔成交金额 < 2 万 (第一层 tsb ∈ {0, 1}); 主动方按委托时刻先后 (第一层 act = 1); 收盘价 = 全天最后一笔成交价。
当日尾盘有小单主动成交 (任一方向) 的股票都出值 (某方向没有 / 无 p 越过收盘记 0), 其余缺失。
2021-07-23 前沪市买卖委托时刻都缺 → 无主动方 → 沪市整体缺失 (照口径, 不修补)。

★ 上游缺时段日: 按市场计算 尾盘成交额 ÷ 全天成交额, 低于前后各 5 个可用日中位数的 0.6 倍 → 该市场当日整体置空
(沿用 xy_hf10 用户裁定「缺时段日 L2 单日值置空」; 判据见 SPEC.5.5)。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput

_RAW = ".data/raw/derived/cn_eq_stock_l2_tail_taker"
_PREFIX = "ugreen_cn_eq_stock_l2tail_1d_"
SMALL_TSB = (0, 1)              # 单笔成交金额 < 2 万
GAP_RATIO = 0.6                 # 尾盘份额 < 0.6 × 邻近中位 → 置空
GAP_WINDOW = 11                 # 前后各 5 个可用日

_FIELDS = {
    "smallsell_n": ("尾盘小单主动卖成交笔数", "sum(CASE WHEN side=1 THEN n ELSE 0 END)"),
    "smallsell_below_n": ("尾盘小单主动卖 成交价<收盘 笔数", "sum(CASE WHEN side=1 AND prel=-1 THEN n ELSE 0 END)"),
    "smallbuy_n": ("尾盘小单主动买成交笔数", "sum(CASE WHEN side=0 THEN n ELSE 0 END)"),
    "smallbuy_above_n": ("尾盘小单主动买 成交价>收盘 笔数", "sum(CASE WHEN side=0 AND prel=1 THEN n ELSE 0 END)"),
    "smallsell_below_qty": ("尾盘小单主动卖 成交价<收盘 成交股数", "sum(CASE WHEN side=1 AND prel=-1 THEN qty ELSE 0 END)"),
    "smallsell_below_qdev": ("尾盘小单主动卖 成交价<收盘 Σ股数×偏离(bps)", "sum(CASE WHEN side=1 AND prel=-1 THEN qdev ELSE 0 END)"),
}

_KNOWN_LIMITS = (
    "2020-01-02 起 (本地 NAS al2_store 成交配对首日); 上游是 AlchemistLevel2 B 层成交配对, 本地加工第一层后汇总",
    "口径 = 内部便携包 L2_TAIL_HCVOLES2.compute_day: 单笔成交额 < 2 万 + 主动方 (委托时刻先后) + 收盘价 = 全天最后一笔成交价 + 尾盘 = 成交时刻 ≥ 14:30",
    "买入侧 (bu_*) 与便携包 2025-06-05 逐股一致 (5,058 只, 最大差 0); 卖出侧 (sr_*) 为对称推断, 未与 21 机中间层对账",
    "2021-07-23 前沪市无逐笔委托, 买卖委托时刻都缺 → 无主动方 → 沪市缺失, 这段只有深市",
    "上游缺时段日按市场置空 (尾盘份额 < 邻近中位 0.6 倍)",
)


def _project_root() -> Path:
    p = Path(__file__).resolve()
    for cand in p.parents:
        if (cand / "CLAUDE.md").exists() and (cand / ".data").exists():
            return cand
    return Path.cwd()


def gap_markets(root: Path) -> pd.DataFrame:
    """读第一层质检 → 每日每市场 尾盘份额 / 邻近中位 / 是否置空。"""
    rows = []
    for p in sorted((root / _RAW).glob("*.qc.json")):
        qc = json.loads(p.read_text(encoding="utf-8"))
        for mkt, v in qc["markets"].items():
            if v.get("amt_all"):
                rows.append({"date": pd.Timestamp(qc["date"]), "mkt": mkt, "share": (v.get("amt_tail") or 0) / v["amt_all"]})
    df = pd.DataFrame(rows).sort_values(["mkt", "date"])
    df["ref"] = df.groupby("mkt")["share"].transform(lambda s: s.rolling(GAP_WINDOW, center=True, min_periods=3).median())
    df["gap"] = df["share"] < GAP_RATIO * df["ref"]
    return df


def load_long(root: Path, since: pd.Timestamp | None = None) -> pd.DataFrame:
    """第一层 → (date, symbol, 6 个中间量) 长表; symbol 转米筐代码; 缺时段 (日, 市场) 已剔除。"""
    import duckdb

    sel = ", ".join(f"{expr}::DOUBLE AS {k}" for k, (_, expr) in _FIELDS.items())
    tsb = ",".join(str(x) for x in SMALL_TSB)
    con = duckdb.connect()
    df = con.execute(f"""
        SELECT strptime(regexp_extract(filename, '(\\d{{8}})\\.parquet$', 1), '%Y%m%d')::DATE AS date, thscode,
               {sel}
        FROM read_parquet('{root / _RAW}/*.parquet', filename=true)
        WHERE act = 1 AND tsb IN ({tsb})
        GROUP BY 1, 2""").df()
    con.close()
    df["date"] = pd.to_datetime(df["date"])
    if since is not None:
        df = df[df["date"] >= since]
    df["mkt"] = df["thscode"].str[-2:]
    gaps = gap_markets(root)
    bad = gaps.loc[gaps["gap"], ["date", "mkt"]]
    if len(bad):
        df = df.merge(bad.assign(_bad=True), on=["date", "mkt"], how="left")
        df = df[df["_bad"].isna()].drop(columns="_bad")
    df["symbol"] = df["thscode"].str[:6] + df["mkt"].map({"SH": ".XSHG", "SZ": ".XSHE"})
    return df.drop(columns=["thscode", "mkt"])


def _out(field: str) -> MatrixOutput:
    return MatrixOutput(
        matrix_name=f"{_PREFIX}{field}",
        md_overrides={
            "transform_desc": f"OTV (ann==biz=交易日); 第一层格子表按 (日, 标的) 汇总 → {field}",
            "derivation": _FIELDS[field][0] + "; 小单 = 单笔成交额 < 2 万, 只算主动方; 尾盘 = 成交时刻 ≥ 14:30",
            "raw_path": _RAW,
            "extract_snippet": f"load_long() → {field}; SPEC factor/panyue/tonglian_factors §4.2",
        },
    )


class L2TailSmallOrderMatrix(BaseMatrix):
    """尾盘小单中间量 6 个 (卖 / 买小单笔数, 相对收盘价的反弹 / 浮亏笔数, 反弹偏离的量与量×偏离)。"""

    matrix_name = "ugreen_cn_eq_stock_l2tail_1d_smallsell_n"
    matrix_class = "source_normalized"
    source = "ugreen"
    author = "panyue"
    owner_code = "L2_TAIL_SMALL_ORDER"
    rebuild_hint = (
        ".venv/bin/python3 -m data.pipeline.sources.ugreen.l2_tail_small_order.cli range <起> <止> "
        "&& .venv/bin/python3 -m quant_core.matrix build ugreen_cn_eq_stock_l2tail_1d_smallsell_n"
    )
    matrix_source = "raw cn_eq_stock_l2_tail_taker (L2 尾盘成交 × 主动方格子表, NAS al2_store 成交配对汇总)"
    transform_desc = "OTV (ann==biz=交易日); 第一层格子表按 (日, 标的) 汇总 → 6 个尾盘小单中间量"
    derivation = _FIELDS["smallsell_n"][0]
    scope = "A 股沪深 (无北交所), 当日尾盘有小单主动成交的标的, 深市 2020-01-02 起 / 沪市 2021-07-23 起"
    adjusted = "不复权 (日内比较, 价格只用于与当日收盘价比较)"
    frequency = "1d"
    known_limitations = _KNOWN_LIMITS
    dependencies = (
        MatrixDependency(ref=_RAW, ref_type="raw", fields=("thscode", "side", "act", "prel", "tsb", "n", "qty", "qdev")),
    )
    outputs = (
        _out("smallsell_n"),
        _out("smallsell_below_n"),
        _out("smallbuy_n"),
        _out("smallbuy_above_n"),
        _out("smallsell_below_qty"),
        _out("smallsell_below_qdev"),
    )

    def build(self, ctx):
        root = Path(ctx.project_root)
        long = load_long(root, since=ctx.since)
        if long.empty:
            raise ValueError(f"第一层为空: {root / _RAW}")
        # 第一层有文件的每个交易日都留一行 (整天置空 / 无小单主动成交的日子为全空行), 避免消费端按时点沿用前一日
        days = pd.DatetimeIndex(sorted(pd.Timestamp(p.stem) for p in (root / _RAW).glob("*.parquet")))
        if ctx.since is not None:
            days = days[days >= ctx.since]
        out = {}
        for f in _FIELDS:
            pit = ctx.to_pit(long, symbol="symbol", value=f, ann_date="date")
            out[f"{_PREFIX}{f}"] = pit.reindex(pd.MultiIndex.from_arrays([days, days], names=pit.index.names))
        return out
