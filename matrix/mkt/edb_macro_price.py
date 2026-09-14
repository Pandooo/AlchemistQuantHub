"""mkt EDB 宏观价格 matrix (CPI / PPI 当月同比, 双 index PIT)。

★ EDB (MKT.EDBINFO/EDBDATA) 为项目宏观与产业数据第一优先级源 (2026-07-07 确立)。
EDB 结构性限制: EDBDATA.DT = 报告期, 无发布日列 → ann_date 层用混合锚定:

  1. 主: gild cn_macro_price 的 infopubldate 真实发布日 (统计局 CPI/PPI 同日发布;
     2026-07-07 质检: 135 月 100% 落在次月 5-20 日窗口, 滞后中位数 10 天, 非脏数据)
  2. 回退: gild 发布日缺失 / 落在质检窗口 [次月+5, 次月+20] 之外 → 规则近似
     (报告期次月第 10 日, 消费端顺延至交易日) — 构建时打印采用/回退统计

选码纪律: 不硬编码 TRADE_CODE — build 时从 edbinfo 字典按 SEC_NAME 精确名单检索,
断言唯一命中, 零/多命中即报错人工确认 (防 Wind 指标改名/多源重复静默错配)。

消费方: strategy timepoint_momentum_rotation S4 宏观披露信号 (SPEC v0.3.0 §4.1)。
值口径: EDB 原值 (% 同比, 如 0.7 = +0.7%; 与 gild 指数形态 100.7 不同, 单调一致)。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency

_EDB_DATA_DIR = ".data/raw/mkt/edb/edbdata"   # 全量 by_year (2026-07-07 起唯一数据路径)
_EDB_INFO = ".data/raw/mkt/edb/edbinfo/snapshot.parquet"
_GILD_DIR = ".data/raw/gild_legacy/cn_macro_price"


def _load_edb_series(project_root, code: str) -> pd.DataFrame:
    """按 trade_code 读 EDB 值序列 → columns [dt(str yyyymmdd), n_close].

    edbdata 全量 by_year 目录, pyarrow filters 谓词下推 — 全量落地、按码选读,
    选择性在 matrix 构建阶段完成 (2026-07-07 用户决策)。
    """
    df = pd.read_parquet(
        project_root / _EDB_DATA_DIR, filters=[("trade_code", "==", code)]
    ).rename(columns={"trade_date": "dt"})
    return df[["dt", "n_close"]].dropna()


def _resolve_code(project_root, sec_name_candidates: tuple[str, ...]) -> str:
    """edbinfo 字典按精确 SEC_NAME 名单选码, 断言唯一命中 (WIND 源优先)."""
    info = pd.read_parquet(project_root / _EDB_INFO)
    hit = info[info["sec_name"].isin(sec_name_candidates)]
    wind = hit[hit["remark"].astype(str).str.startswith("WIND")]
    if len(wind) >= 1:
        hit = wind
    codes = hit["trade_code"].unique()
    if len(codes) != 1:
        raise ValueError(
            f"EDB 选码失败: SEC_NAME {sec_name_candidates} 命中 {len(codes)} 个码 "
            f"{list(codes)[:5]} — 检查 edbinfo 字典人工确认精确名称"
        )
    return str(codes[0])


def _publish_calendar(project_root, gild_file: str) -> pd.Series:
    """gild infopubldate 发布日历 (质检窗口内才采用). 返回 Series: 报告期月末 → 发布日."""
    path = project_root / _GILD_DIR / gild_file
    if not path.exists():
        return pd.Series(dtype="datetime64[ns]")
    raw = pd.read_parquet(path)
    if "reportperiod" in raw.columns:
        raw = raw[raw["reportperiod"] == 11]
    sel = raw[["enddate", "infopubldate"]].dropna().drop_duplicates("enddate")
    end = pd.to_datetime(sel["enddate"])
    pub = pd.to_datetime(sel["infopubldate"])
    nm = end + pd.offsets.MonthBegin(1)
    ok = (pub >= nm + pd.Timedelta(days=4)) & (pub <= nm + pd.Timedelta(days=19))
    return pd.Series(pub[ok].values, index=end[ok].values)


def _build_yoy_frame(ctx, sec_name_candidates: tuple[str, ...], gild_calendar_file: str) -> pd.DataFrame:
    code = _resolve_code(ctx.project_root, sec_name_candidates)
    sub = _load_edb_series(ctx.project_root, code)
    if sub.empty:
        raise ValueError(f"EDB 数据为空: trade_code={code}")
    biz = pd.to_datetime(sub["dt"].astype(str), format="%Y%m%d") + pd.offsets.MonthEnd(0)
    frame = pd.DataFrame({"biz_date": biz.values, "value": sub["n_close"].astype(float).values})
    frame = frame.drop_duplicates("biz_date", keep="last").sort_values("biz_date")

    cal = _publish_calendar(ctx.project_root, gild_calendar_file)
    real = frame["biz_date"].map(cal)
    approx = frame["biz_date"] + pd.offsets.MonthBegin(1) + pd.Timedelta(days=9)
    ann = real.fillna(pd.Series(approx.values, index=real.index))
    n_real = real.notna().sum()
    print(f"  [edb_macro] {sec_name_candidates[0]}: {len(frame)} 月, "
          f"真实发布日 {n_real} / 规则近似 {len(frame) - n_real}")
    out = pd.DataFrame(
        {"CN": frame["value"].values},
        index=pd.MultiIndex.from_arrays(
            [pd.DatetimeIndex(ann.values), pd.DatetimeIndex(frame["biz_date"].values)],
            names=["ann_date", "biz_date"],
        ),
    ).sort_index()
    return out


class _EdbMacroBase(BaseMatrix):
    source = "mkt"
    author = "panyue"
    scope = "中国全国宏观 (单 symbol 'CN')"
    adjusted = "不复权 (宏观指标)"
    frequency = "1m"
    known_limitations = (
        "EDBDATA 无发布日列 (DT=报告期) — ann_date 为混合锚定: gild infopubldate 真实发布日 "
        "(质检窗口 次月5-20日) + 缺失/窗口外回退规则近似 (次月第10日); 构建日志含采用统计",
        "EDB 库存值为当前最新值, 统计局事后修正 (含换基) 时非首发值 — 修正前视风险同 gild 口径, "
        "策略 SPEC §10 F2 已声明",
        "值为 % 同比 (0.7=+0.7%), 与 gild 指数形态 (100.7) 口径不同, 单调方向一致",
    )
    dependencies = (
        MatrixDependency(ref=".data/raw/mkt/edb/edbdata", ref_type="raw",
                         fields=("trade_code", "trade_date", "n_close")),
        MatrixDependency(ref=".data/raw/mkt/edb/edbinfo", ref_type="raw",
                         fields=("trade_code", "sec_name", "remark")),
        MatrixDependency(ref=_GILD_DIR, ref_type="raw",
                         fields=("enddate", "infopubldate", "reportperiod")),
    )


class MktEdbCpiYoyMatrix(_EdbMacroBase):
    matrix_name = "mkt_cn_macro_edb_cpi_yoy"
    matrix_source = "mkt.EDBDATA (Wind EDB) - CPI 当月同比 + 混合发布日锚定"
    transform_desc = (
        "EDBINFO 精确选码 (CPI:当月同比, WIND 源) → EDBDATA 值 → 双 index PIT: "
        "ann=发布日 (gild infopubldate 主 + 规则近似回退), biz=报告期月末, symbol='CN'"
    )

    def build(self, ctx):
        return _build_yoy_frame(ctx, ("CPI:当月同比",), "cpi.parquet")


class MktEdbPpiYoyMatrix(_EdbMacroBase):
    matrix_name = "mkt_cn_macro_edb_ppi_yoy"
    matrix_source = "mkt.EDBDATA (Wind EDB) - PPI 全部工业品当月同比 + 混合发布日锚定"
    transform_desc = (
        "EDBINFO 精确选码 (PPI:全部工业品:当月同比, WIND 源) → EDBDATA 值 → 双 index PIT: "
        "ann=发布日 (gild CPI infopubldate 主 — 统计局 CPI/PPI 同日发布 + 规则近似回退), "
        "biz=报告期月末, symbol='CN'"
    )

    def build(self, ctx):
        # PPI 发布日历用 gild CPI 的 infopubldate (统计局同日发布; gild PPI raw 缺失)
        return _build_yoy_frame(
            ctx, ("PPI:全部工业品:当月同比", "PPI:当月同比"), "cpi.parquet"
        )
