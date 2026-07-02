"""wind consensus rolling 180d 复刻 matrix (契约 wind_consensus_rolling_180d_rebuild 整搬, class-base)。

考证源 (逻辑真搬进类, 不 import 原脚本):
``data/pipeline/sources/wind/cn_eq_stock_consensus/build_rolling_yoy_matrix.py``
— 用存续更新的 AShareConsensusData 复刻已停更 AShareConsensusRollingData 的滚动同比口径。

背景 (2026-06-12): Wind 落地库 ``AShareConsensusRollingData`` (raw
cn_eq_stock_consensus_rolling) 已停止更新, 数据截至 2025-01-24; 其 YOY/YOY2
滚动同比字段是 4 个 standard 因子 (FORECAST_{NP,OP}_YOY_{FY1,FY2}_WIND) 的上游。
``AShareConsensusData`` (raw cn_eq_stock_consensus) 存续更新, 本类用它 + RQ 年报
实际值复刻同口径, 一次 build 落 4 个替代 matrix。

公式 (对旧表逐日逐股实证反推, 见 raw README 已知限制章节):
    FY1/FY2 取 consen_data_cycle_typ=263003000 (180 天综合) 的 s_est_yeartype 切片
      — 与旧表 FY1/FY2 行全样本中位相对误差 0
    YOY  = (FY1_est / FY0_actual − 1) × 100      (百分数, 对齐旧表单位)
    YOY2 = (FY2_est / FY1_est − 1) × 100
    FY0_actual = FY1 目标年前一年的年报实际值 (PIT, RQ cn_cs_fin ALL 全版本):
      净利润口径 = 归母净利润 net_profit_parent_company (601857 实证: 1611 亿=归母)
      营收口径   = 营业总收入 revenue (600519 实证: 1505.6 亿=营业总收入)
    基准滚动: consensus FY1 行的 est_report_dt 由 Wind 随年报披露自动切换,
      FY0 用 merge_asof(ann<=est_dt) 按 (symbol, 目标年-1) 精确对齐, 切换时点同步。

输出 (4 产出, 与原脚本 OUTPUTS 一致):
    wind_cn_eq_stock_consensus_net_profit_yoy_180d
    wind_cn_eq_stock_consensus_net_profit_yoy2_180d
    wind_cn_eq_stock_consensus_oper_revenue_yoy_180d
    wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d
    — 自然日网格 ffill(limit=180, 与 180d 综合窗口语义一致), ann=biz=日期,
      值为百分数, 与旧 matrix 形态/单位对齐, 下游可直接换依赖名。

成形口径: 原脚本经 ``MatrixBuilder.build_from_raw(form="OTV")`` 落盘; 本类 build()
返回 dict 走 ``build_factor_frame``, 因此在 build 内显式复用同一 ``OTVHandler.fit``
+ ``normalize_columns`` (ann=biz=date, float32, symbol 标准化), 与旧 convert 路径
逐字节一致。旧脚本 ``verify()`` (与旧 rolling matrix 重叠期对齐验证) 为一次性运维
工具, 不属于构建契约, 其对齐结论沉淀在各产出 known_limitations。

parity 结论 (2026-07-02, 同当前 raw / 上游 matrix): 旧脚本 == 新类, 4 产出
``assert_frame_equal(check_exact=True)`` 全部通过。
"""

from __future__ import annotations

import pandas as pd

from quant_core.matrix import BaseMatrix, MatrixDependency, MatrixOutput
from quant_core.matrix.form_handlers.otv_handler import OTVHandler
from quant_core.matrix.symbol_normalize import normalize_columns, parse_asset_cat

CYCLE_180D = "263003000"
FFILL_LIMIT_DAYS = 180  # 与 Wind 180 天综合窗口语义一致, 防退市/停更僵尸值

_RAW_CONSENSUS = ".data/raw/wind/cn_eq_stock_consensus"
_RAW_PROFITEXPRESS = ".data/raw/wind/cn_eq_stock_profitexpress"
_RQ_FIN_NP = "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company"
_RQ_FIN_REV = "ricequant_cn_eq_stock_fin_is_all_revenue"

_CONSENSUS_COLS = (
    "wind_code",
    "est_dt",
    "est_report_dt",
    "consen_data_cycle_typ",
    "s_est_yeartype",
    "net_profit_avg",
    "main_bus_inc_avg",
)

# 事件同比列 → 产出 matrix 名 (顺序与原脚本 OUTPUTS 一致)
_OUTPUT_MATRIX = {
    "net_profit_yoy": "wind_cn_eq_stock_consensus_net_profit_yoy_180d",
    "net_profit_yoy2": "wind_cn_eq_stock_consensus_net_profit_yoy2_180d",
    "oper_revenue_yoy": "wind_cn_eq_stock_consensus_oper_revenue_yoy_180d",
    "oper_revenue_yoy2": "wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d",
}


def _load_consensus_events(ctx, dep: MatrixDependency) -> pd.DataFrame:
    """读 180d 综合 FY1/FY2 事件: (wind_code, est_dt) x {fy1_np, fy2_np, fy1_rev, fy2_rev, fy1_target_year}。

    装载走 ``ctx.load_raw`` (row_filters 逐分区过滤, 与原脚本逐分区 filter 后 concat
    的行序/内存模式一致); 过滤条件 cycle=263003000 & s_est_yeartype∈{FY1,FY2}
    (值域 FY0/FY1/FY2/FY3/None, regex ``FY[12]$`` 精确等价 isin)。
    """
    df = ctx.load_raw(
        dep,
        loader={
            "select_columns": list(_CONSENSUS_COLS),
            "row_filters": [
                {"column": "consen_data_cycle_typ", "equals": CYCLE_180D},
                {"column": "s_est_yeartype", "regex": r"FY[12]$"},
            ],
        },
    )
    if df.empty:
        raise FileNotFoundError(f"no consensus rows under {dep.ref}")
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df["est_dt"] = pd.to_datetime(df["est_dt"], errors="coerce").dt.normalize()
    df["est_report_dt"] = pd.to_datetime(df["est_report_dt"], errors="coerce")
    df = df.dropna(subset=["wind_code", "est_dt", "est_report_dt"])
    df = df.drop_duplicates(subset=["wind_code", "est_dt", "s_est_yeartype"], keep="last")

    wide = df.pivot_table(
        index=["wind_code", "est_dt"],
        columns="s_est_yeartype",
        values=["net_profit_avg", "main_bus_inc_avg"],
        aggfunc="last",
        observed=True,
    )
    wide.columns = [f"{'np' if f == 'net_profit_avg' else 'rev'}_{yt.lower()}" for f, yt in wide.columns]
    target = (
        df[df["s_est_yeartype"] == "FY1"]
        .set_index(["wind_code", "est_dt"])["est_report_dt"].dt.year.rename("fy1_target_year")
    )
    events = wide.join(target, how="left").reset_index()
    return events.dropna(subset=["fy1_target_year"])


def _annual_actual_events(ctx, matrix_name: str) -> pd.DataFrame:
    """RQ PIT matrix → 年报实际值事件长表: (wind_code, biz_year, ann, actual), 同 (sym,year) 多版本保留。

    读上游走 ``ctx.load_matrix(keep_ann=True)`` (双 index PIT 历史原样, 与原脚本
    直读 parquet 等价 — 物理已排序, wind code_style 出口翻译幂等)。
    """
    df = ctx.load_matrix(matrix_name, keep_ann=True)
    if not isinstance(df.index, pd.MultiIndex) or df.index.nlevels != 2:
        raise ValueError(f"{matrix_name} 不是 ann/biz 双 index matrix")
    long = df.stack().rename("actual").reset_index()
    long.columns = ["ann", "biz", "wind_code", "actual"]
    long["ann"] = pd.to_datetime(long["ann"]).dt.normalize()
    long["biz"] = pd.to_datetime(long["biz"])
    annual = long[(long["biz"].dt.month == 12) & (long["biz"].dt.day == 31)].copy()
    annual["biz_year"] = annual["biz"].dt.year.astype("int64")
    annual["wind_code"] = annual["wind_code"].astype(str).str.upper()
    return annual[["wind_code", "biz_year", "ann", "actual"]].sort_values("ann")


def _express_annual_events(ctx, dep: MatrixDependency, field: str) -> pd.DataFrame:
    """wind 业绩快报 (AShareProfitExpress) 年度事件: 旧表基准在年报披露前由快报先行切换。

    688515 实证: 旧表 2024-02 快报日 (ann=02-24) 即把 FY0 切到 2023 快报值,
    早于 4 月年报 — FY0 事件流必须含快报, 否则 1-4 月偏差集中。
    快报净利润字段 net_profit_excl_min_int_inc 即归母口径, 单位元。
    """
    cols = ["wind_code", "ann_dt", "report_period", field]
    df = ctx.load_raw(dep, loader={"select_columns": cols})
    if df.empty:
        return pd.DataFrame(columns=["wind_code", "biz_year", "ann", "actual"])
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df["ann"] = pd.to_datetime(df["ann_dt"], errors="coerce").dt.normalize()
    df["report_period"] = pd.to_datetime(df["report_period"], errors="coerce")
    df["actual"] = pd.to_numeric(df[field], errors="coerce")
    df = df.dropna(subset=["wind_code", "ann", "report_period", "actual"])
    annual = df[(df["report_period"].dt.month == 12) & (df["report_period"].dt.day == 31)].copy()
    annual["biz_year"] = annual["report_period"].dt.year.astype("int64")
    return annual[["wind_code", "biz_year", "ann", "actual"]].sort_values("ann")


def _fy0_event_stream(ctx, rq_matrix: str, express_dep: MatrixDependency, express_field: str) -> pd.DataFrame:
    """FY0 实际值事件流 = wind 业绩快报 ∪ RQ 年报 PIT (merge_asof 取 ann<=t 最新 →
    快报先行, 年报披露后自动覆盖, 与旧表基准切换行为一致)。"""
    rq = _annual_actual_events(ctx, rq_matrix)
    express = _express_annual_events(ctx, express_dep, express_field)
    return pd.concat([rq, express], ignore_index=True).sort_values("ann")


def _attach_fy0(events: pd.DataFrame, annual: pd.DataFrame) -> pd.Series:
    """merge_asof 按 (symbol, FY1目标年-1) 取 ann<=est_dt 的最新年报实际值。"""
    left = events[["wind_code", "est_dt", "fy1_target_year"]].copy()
    left["fy0_year"] = left["fy1_target_year"].astype("int64") - 1
    left = left.sort_values("est_dt")
    right = annual.rename(columns={"biz_year": "fy0_year"}).sort_values("ann")
    merged = pd.merge_asof(
        left,
        right,
        left_on="est_dt",
        right_on="ann",
        by=["wind_code", "fy0_year"],
        direction="backward",
    )
    merged.index = left.index
    return merged["actual"]


def _to_daily_grid(events: pd.DataFrame, value_col: str) -> pd.DataFrame:
    """事件值 → 自然日 wide 网格 ffill(limit=FFILL_LIMIT_DAYS)。"""
    wide = events.pivot_table(index="est_dt", columns="wind_code", values=value_col, aggfunc="last")
    full_idx = pd.date_range(wide.index.min(), wide.index.max(), freq="D")
    return wide.reindex(full_idx).ffill(limit=FFILL_LIMIT_DAYS)


def _grid_to_matrix_frame(grid: pd.DataFrame, matrix_name: str) -> pd.DataFrame:
    """自然日 wide 网格 → 落盘形态 (复用旧 build_from_raw→convert 的 OTV 成形链)。

    原脚本 grid.stack() 成 OTV 长表交 ``MatrixBuilder.build_from_raw``; 本类改走
    ``build_factor_frame`` (预成形 frame), 故在此显式调用同一 ``OTVHandler.fit``
    (ann=biz=date 双 index, 丢全 NaN 行/列, sort, float32) + ``normalize_columns``
    (Wind 格式 symbol 标准化), 保证与旧路径落盘逐字节一致。
    """
    long = grid.stack().rename("value").reset_index()
    long.columns = ["date", "wind_code", "value"]
    fitted = OTVHandler().fit(
        long,
        {
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "wind_code",
            "field": "value",
        },
    )
    return normalize_columns(fitted, parse_asset_cat(matrix_name))


def _fy0_transform_desc(fy0_matrix: str | None, kind: str) -> str:
    """§1 transform_desc (逐产出), 原脚本 _md_meta 模板原样。"""
    fy0_part = (
        f"FY0 实际值 = wind 业绩快报 (raw cn_eq_stock_profitexpress) ∪ [[matrix/{fy0_matrix}|{fy0_matrix}]] 年报 PIT 事件流"
        " (merge_asof ann<=est_dt 取最新, 快报先行/年报覆盖, 按 FY1 目标年-1 对齐)"
        if fy0_matrix
        else "纯 consensus 表内 FY2/FY1, 无需年报实际值"
    )
    return (
        f"复刻已停更 AShareConsensusRollingData 的滚动同比: cycle=263003000(180d); {kind.upper()} 公式见类 docstring; "
        f"{fy0_part}; 事件 → 自然日 ffill(limit={FFILL_LIMIT_DAYS}); 值为百分数 (×100), 对齐旧表单位"
    )


def _known_limitations(legacy: str, downstream_owner: str) -> tuple[str, ...]:
    """§3 已知局限 (逐产出), 原脚本 _md_meta 原文 + 类级 owner_code 注记。"""
    return (
        "复刻口径与旧表逐项实证对齐 (公式含负基数约定 / 180d cycle / 归母净利润 / 营业总收入 / 业绩快报先行切换基准)",
        "重叠期残差主要来自旧表自身缺陷 (如年初基准错误回退到已被年报下修的快报值, 300130 2024-01 实证) 与年报修正时序细节",
        f"事件 → 自然日 ffill(limit={FFILL_LIMIT_DAYS}) 与 Wind 端逐日网格存在边界差异",
        f"旧表 [[matrix/{legacy}|{legacy}]] 数据截至 2025-01-24 (Wind AShareConsensusRollingData 停更)",
        f"多产出类统一维护 (owner_code 类级); 本产出下游 standard 因子: {downstream_owner}",
    )


class ConsensusRolling180dYoyMatrix(BaseMatrix):
    """滚动一致预期同比 180d 复刻 (4 产出: NP/REV x YOY/YOY2)。

    事件级同比 (consensus 万元 ×1e4 → 元, 与 RQ 实际值同单位):
        net_profit_yoy   = (np_fy1 × 1e4 − FY0_np) / |FY0_np| × 100
        net_profit_yoy2  = (np_fy2 − np_fy1) / |np_fy1| × 100
        oper_revenue_yoy = (rev_fy1 × 1e4 − FY0_rev) / |FY0_rev| × 100
        oper_revenue_yoy2= (rev_fy2 − rev_fy1) / |rev_fy1| × 100

    负基数约定与旧表对齐: 分母取 |基期| (688515 2024-02 实证: 旧表 YOY=-31741.4
    = (FY1-FY0)/|FY0|, 带符号分母会反号); 基期>0 时与 FY1/FY0-1 等价。
    FY0 实际值两套口径各为 快报 ∪ RQ 年报 PIT 事件流 (归母净利润 / 营业总收入)。
    """

    matrix_name = "wind_cn_eq_stock_consensus_net_profit_yoy_180d"
    matrix_class = "factor"
    source = "wind"
    author = "panyue"
    owner_code = "WIND_CONSENSUS_ROLLING_180D_REBUILD"
    rebuild_hint = ".venv/bin/python3 -m quant_core.matrix build wind_cn_eq_stock_consensus_net_profit_yoy_180d"
    matrix_source = (
        "wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — "
        "滚动一致预期净利润同比 (FY1@180d / 归母净利润年报 PIT − 1)"
    )
    derivation = (
        "FY1/FY2 = consensus(cycle=263003000, s_est_yeartype∈{FY1,FY2}) 180d 综合切片; "
        "YOY = (FY1_est×1e4 − FY0_actual)/|FY0_actual|×100; YOY2 = (FY2_est − FY1_est)/|FY1_est|×100; "
        "FY0_actual = merge_asof(ann<=est_dt, by=(symbol, FY1目标年−1)) on (业绩快报 ∪ RQ 年报 PIT 事件流); "
        f"事件 → 自然日 ffill(limit={FFILL_LIMIT_DAYS}) → OTV fit (ann=biz=date, float32)"
    )
    scope = "Wind A 股滚动一致预期 (AShareConsensusRollingData 停更后的存续替代)"
    adjusted = "不复权"
    frequency = "1d"
    dependencies = (
        MatrixDependency(ref=_RAW_CONSENSUS, ref_type="raw", fields=_CONSENSUS_COLS),
        MatrixDependency(
            ref=_RAW_PROFITEXPRESS,
            ref_type="raw",
            fields=("wind_code", "ann_dt", "report_period", "net_profit_excl_min_int_inc", "oper_rev"),
        ),
        MatrixDependency(ref=_RQ_FIN_NP, ref_type="matrix"),
        MatrixDependency(ref=_RQ_FIN_REV, ref_type="matrix"),
    )
    outputs = (
        MatrixOutput(
            matrix_name="wind_cn_eq_stock_consensus_net_profit_yoy_180d",
            md_overrides={
                "matrix_source": (
                    "wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — "
                    "滚动一致预期净利润同比 (FY1@180d / 归母净利润年报 PIT − 1)"
                ),
                "transform_desc": _fy0_transform_desc(_RQ_FIN_NP, "yoy"),
                "raw_path": _RAW_CONSENSUS,
                "extract_snippet": (
                    "raw wind/cn_eq_stock_consensus: filter cycle=180d & yeartype in (FY1,FY2) [net_profit_avg]; "
                    f"yoy ratio (负基数分母取绝对值); ffill(limit={FFILL_LIMIT_DAYS})"
                ),
                "known_limitations": list(
                    _known_limitations("wind_cn_eq_stock_consensus_rolling_net_profit_yoy", "FORECAST_NP_YOY_FY1_WIND")
                ),
                "same_type_diff_source": [
                    {
                        "path": "wind_cn_eq_stock_consensus_rolling_net_profit_yoy",
                        "diff_desc": "被替代的旧 AShareConsensusRollingData 直转 matrix (2004-09 ~ 2025-01-24 停更, 历史段仍可参照)",
                    },
                ],
            },
        ),
        MatrixOutput(
            matrix_name="wind_cn_eq_stock_consensus_net_profit_yoy2_180d",
            md_overrides={
                "matrix_source": (
                    "wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — "
                    "滚动一致预期净利润远期同比 (FY2@180d / FY1@180d − 1)"
                ),
                "transform_desc": _fy0_transform_desc(None, "yoy2"),
                "raw_path": _RAW_CONSENSUS,
                "extract_snippet": (
                    "raw wind/cn_eq_stock_consensus: filter cycle=180d & yeartype in (FY1,FY2) [net_profit_avg]; "
                    f"yoy2 ratio (负基数分母取绝对值); ffill(limit={FFILL_LIMIT_DAYS})"
                ),
                "known_limitations": list(
                    _known_limitations("wind_cn_eq_stock_consensus_rolling_net_profit_yoy2", "FORECAST_NP_YOY_FY2_WIND")
                ),
                "same_type_diff_source": [
                    {
                        "path": "wind_cn_eq_stock_consensus_rolling_net_profit_yoy2",
                        "diff_desc": "被替代的旧 AShareConsensusRollingData 直转 matrix (2004-09 ~ 2025-01-24 停更, 历史段仍可参照)",
                    },
                ],
            },
        ),
        MatrixOutput(
            matrix_name="wind_cn_eq_stock_consensus_oper_revenue_yoy_180d",
            md_overrides={
                "matrix_source": (
                    "wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — "
                    "滚动一致预期营收同比 (FY1@180d / 营业总收入年报 PIT − 1)"
                ),
                "transform_desc": _fy0_transform_desc(_RQ_FIN_REV, "yoy"),
                "raw_path": _RAW_CONSENSUS,
                "extract_snippet": (
                    "raw wind/cn_eq_stock_consensus: filter cycle=180d & yeartype in (FY1,FY2) [main_bus_inc_avg]; "
                    f"yoy ratio (负基数分母取绝对值); ffill(limit={FFILL_LIMIT_DAYS})"
                ),
                "known_limitations": list(
                    _known_limitations(
                        "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy", "FORECAST_OP_YOY_FY1_WIND"
                    )
                ),
                "same_type_diff_source": [
                    {
                        "path": "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy",
                        "diff_desc": "被替代的旧 AShareConsensusRollingData 直转 matrix (2004-09 ~ 2025-01-24 停更, 历史段仍可参照)",
                    },
                ],
            },
        ),
        MatrixOutput(
            matrix_name="wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d",
            md_overrides={
                "matrix_source": (
                    "wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — "
                    "滚动一致预期营收远期同比 (FY2@180d / FY1@180d − 1)"
                ),
                "transform_desc": _fy0_transform_desc(None, "yoy2"),
                "raw_path": _RAW_CONSENSUS,
                "extract_snippet": (
                    "raw wind/cn_eq_stock_consensus: filter cycle=180d & yeartype in (FY1,FY2) [main_bus_inc_avg]; "
                    f"yoy2 ratio (负基数分母取绝对值); ffill(limit={FFILL_LIMIT_DAYS})"
                ),
                "known_limitations": list(
                    _known_limitations(
                        "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2", "FORECAST_OP_YOY_FY2_WIND"
                    )
                ),
                "same_type_diff_source": [
                    {
                        "path": "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2",
                        "diff_desc": "被替代的旧 AShareConsensusRollingData 直转 matrix (2004-09 ~ 2025-01-24 停更, 历史段仍可参照)",
                    },
                ],
            },
        ),
    )

    def build(self, ctx):
        dep_consensus, dep_express, dep_rq_np, dep_rq_rev = self.dependencies
        events = _load_consensus_events(ctx, dep_consensus)

        # FY0 实际值 (两套口径, 各为 快报 ∪ RQ 年报 PIT 事件流)
        fy0_np = _attach_fy0(events, _fy0_event_stream(ctx, dep_rq_np.ref, dep_express, "net_profit_excl_min_int_inc"))
        fy0_rev = _attach_fy0(events, _fy0_event_stream(ctx, dep_rq_rev.ref, dep_express, "oper_rev"))

        # 事件级同比 (consensus 万元 ×1e4 → 元, 与 RQ 实际值同单位)。
        # 负基数约定与旧表对齐: 分母取 |基期| (688515 2024-02 实证: 旧表 YOY=-31741.4
        # = (FY1-FY0)/|FY0|, 带符号分母会反号); 基期>0 时与 FY1/FY0-1 等价。
        events = events.assign(
            net_profit_yoy=(events["np_fy1"] * 1e4 - fy0_np) / fy0_np.abs() * 100.0,
            net_profit_yoy2=(events["np_fy2"] - events["np_fy1"]) / events["np_fy1"].abs() * 100.0,
            oper_revenue_yoy=(events["rev_fy1"] * 1e4 - fy0_rev) / fy0_rev.abs() * 100.0,
            oper_revenue_yoy2=(events["rev_fy2"] - events["rev_fy1"]) / events["rev_fy1"].abs() * 100.0,
        )
        del fy0_np, fy0_rev

        frames: dict[str, pd.DataFrame] = {}
        for key, name in _OUTPUT_MATRIX.items():
            grid = _to_daily_grid(events, key)
            frames[name] = _grid_to_matrix_frame(grid, name)
            del grid
        del events
        return frames
