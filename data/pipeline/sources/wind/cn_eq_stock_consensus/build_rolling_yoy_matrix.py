"""用存续更新的 AShareConsensusData 复刻已停更 AShareConsensusRollingData 的滚动同比口径。

背景 (2026-06-12): Wind 落地库 `AShareConsensusRollingData` (raw
cn_eq_stock_consensus_rolling) 已停止更新, 数据截至 2025-01-24; 其 YOY/YOY2
滚动同比字段是 4 个 standard 因子 (FORECAST_{NP,OP}_YOY_{FY1,FY2}_WIND) 的上游。
`AShareConsensusData` (raw cn_eq_stock_consensus) 存续更新, 本脚本用它 + RQ 年报
实际值复刻同口径, 落 4 个替代 matrix。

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

输出 (MatrixBuilder.build_from_raw 标准管线, matrix_class=factor 多源合并):
    wind_cn_eq_stock_consensus_net_profit_yoy_180d
    wind_cn_eq_stock_consensus_net_profit_yoy2_180d
    wind_cn_eq_stock_consensus_oper_revenue_yoy_180d
    wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d
    — 自然日网格 ffill(limit=180, 与 180d 综合窗口语义一致), ann=biz=日期,
      值为百分数, 与旧 matrix 形态/单位对齐, 下游可直接换依赖名。

用法 (主仓库 cwd):
    .venv/bin/python3 -m data.pipeline.sources.wind.cn_eq_stock_consensus.build_rolling_yoy_matrix
    可选: --verify (与旧 rolling matrix 重叠期对齐验证) / --dry-run
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from quant_core.data.matrix import MatrixBuilder
from quant_core.runtime.paths import data_root

CYCLE_180D = "263003000"
FFILL_LIMIT_DAYS = 180  # 与 Wind 180 天综合窗口语义一致, 防退市/停更僵尸值

# (matrix 名, consensus 预测列, FY0 实际值 matrix, 旧 rolling matrix [验证用])
OUTPUTS = {
    "net_profit_yoy": {
        "matrix": "wind_cn_eq_stock_consensus_net_profit_yoy_180d",
        "est_field": "net_profit_avg",
        "fy0_matrix": "ricequant_cn_eq_stock_fin_is_all_net_profit_parent_company",
        "legacy": "wind_cn_eq_stock_consensus_rolling_net_profit_yoy",
        "owner": "FORECAST_NP_YOY_FY1_WIND",
        "kind": "yoy",
        "desc": "滚动一致预期净利润同比 (FY1@180d / 归母净利润年报 PIT − 1)",
    },
    "net_profit_yoy2": {
        "matrix": "wind_cn_eq_stock_consensus_net_profit_yoy2_180d",
        "est_field": "net_profit_avg",
        "fy0_matrix": None,
        "legacy": "wind_cn_eq_stock_consensus_rolling_net_profit_yoy2",
        "owner": "FORECAST_NP_YOY_FY2_WIND",
        "kind": "yoy2",
        "desc": "滚动一致预期净利润远期同比 (FY2@180d / FY1@180d − 1)",
    },
    "oper_revenue_yoy": {
        "matrix": "wind_cn_eq_stock_consensus_oper_revenue_yoy_180d",
        "est_field": "main_bus_inc_avg",
        "fy0_matrix": "ricequant_cn_eq_stock_fin_is_all_revenue",
        "legacy": "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy",
        "owner": "FORECAST_OP_YOY_FY1_WIND",
        "kind": "yoy",
        "desc": "滚动一致预期营收同比 (FY1@180d / 营业总收入年报 PIT − 1)",
    },
    "oper_revenue_yoy2": {
        "matrix": "wind_cn_eq_stock_consensus_oper_revenue_yoy2_180d",
        "est_field": "main_bus_inc_avg",
        "fy0_matrix": None,
        "legacy": "wind_cn_eq_stock_consensus_rolling_est_oper_revenue_yoy2",
        "owner": "FORECAST_OP_YOY_FY2_WIND",
        "kind": "yoy2",
        "desc": "滚动一致预期营收远期同比 (FY2@180d / FY1@180d − 1)",
    },
}

RAW_DATASET = "wind/cn_eq_stock_consensus"


def _raw_dir() -> Path:
    return data_root() / "raw" / "wind" / "cn_eq_stock_consensus"


def _matrix_root() -> Path:
    return data_root() / "matrix"


def _load_consensus_events() -> pd.DataFrame:
    """读 180d 综合 FY1/FY2 事件: (wind_code, est_dt) x {fy1_np, fy2_np, fy1_rev, fy2_rev, fy1_target_year}。"""
    cols = ["wind_code", "est_dt", "est_report_dt", "consen_data_cycle_typ", "s_est_yeartype",
            "net_profit_avg", "main_bus_inc_avg"]
    frames: list[pd.DataFrame] = []
    for path in sorted(_raw_dir().glob("*.parquet")):
        if not path.stem.isdigit():
            continue
        part = pd.read_parquet(path, columns=cols)
        part = part[(part["consen_data_cycle_typ"] == CYCLE_180D) & (part["s_est_yeartype"].isin(["FY1", "FY2"]))]
        if not part.empty:
            frames.append(part)
    if not frames:
        raise FileNotFoundError(f"no consensus rows under {_raw_dir()}")
    df = pd.concat(frames, ignore_index=True)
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


def _annual_actual_events(matrix_name: str) -> pd.DataFrame:
    """RQ PIT matrix → 年报实际值事件长表: (wind_code, biz_year, ann, actual), 同 (sym,year) 多版本保留。"""
    df = pd.read_parquet(_matrix_root() / f"{matrix_name}.parquet")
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


def _express_annual_events(field: str) -> pd.DataFrame:
    """wind 业绩快报 (AShareProfitExpress) 年度事件: 旧表基准在年报披露前由快报先行切换。

    688515 实证: 旧表 2024-02 快报日 (ann=02-24) 即把 FY0 切到 2023 快报值,
    早于 4 月年报 — FY0 事件流必须含快报, 否则 1-4 月偏差集中。
    快报净利润字段 net_profit_excl_min_int_inc 即归母口径, 单位元。
    """
    raw_dir = data_root() / "raw" / "wind" / "cn_eq_stock_profitexpress"
    cols = ["wind_code", "ann_dt", "report_period", field]
    frames: list[pd.DataFrame] = []
    for path in sorted(raw_dir.glob("*.parquet")):
        if not path.stem.isdigit():
            continue
        part = pd.read_parquet(path, columns=cols)
        if not part.empty:
            frames.append(part)
    if not frames:
        return pd.DataFrame(columns=["wind_code", "biz_year", "ann", "actual"])
    df = pd.concat(frames, ignore_index=True)
    df["wind_code"] = df["wind_code"].astype(str).str.upper()
    df["ann"] = pd.to_datetime(df["ann_dt"], errors="coerce").dt.normalize()
    df["report_period"] = pd.to_datetime(df["report_period"], errors="coerce")
    df["actual"] = pd.to_numeric(df[field], errors="coerce")
    df = df.dropna(subset=["wind_code", "ann", "report_period", "actual"])
    annual = df[(df["report_period"].dt.month == 12) & (df["report_period"].dt.day == 31)].copy()
    annual["biz_year"] = annual["report_period"].dt.year.astype("int64")
    return annual[["wind_code", "biz_year", "ann", "actual"]].sort_values("ann")


def _fy0_event_stream(rq_matrix: str, express_field: str) -> pd.DataFrame:
    """FY0 实际值事件流 = wind 业绩快报 ∪ RQ 年报 PIT (merge_asof 取 ann<=t 最新 →
    快报先行, 年报披露后自动覆盖, 与旧表基准切换行为一致)。"""
    rq = _annual_actual_events(rq_matrix)
    express = _express_annual_events(express_field)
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


def _md_meta(spec: dict, today: str) -> dict:
    fy0_part = (
        f"FY0 实际值 = wind 业绩快报 (raw cn_eq_stock_profitexpress) ∪ [[matrix/{spec['fy0_matrix']}|{spec['fy0_matrix']}]] 年报 PIT 事件流"
        " (merge_asof ann<=est_dt 取最新, 快报先行/年报覆盖, 按 FY1 目标年-1 对齐)"
        if spec["fy0_matrix"]
        else "纯 consensus 表内 FY2/FY1, 无需年报实际值"
    )
    return {
        "matrix_class": "factor",
        "owner_code": spec["owner"],
        "matrix_source": f"wind.cn_eq_stock_consensus 180d FY1/FY2 + RQ 年报实际值 — {spec['desc']}",
        "transform_desc": (
            f"复刻已停更 AShareConsensusRollingData 的滚动同比: cycle=263003000(180d); {spec['kind'].upper()} 公式见脚本 docstring; "
            f"{fy0_part}; 事件 → 自然日 ffill(limit={FFILL_LIMIT_DAYS}); 值为百分数 (×100), 对齐旧表单位"
        ),
        "raw_path": f".data/raw/{RAW_DATASET}",
        # factor 类约定: raw_fields = 上游 matrix 名 (导航行 [[matrix/...]] 链接);
        # raw 数据集上游 (consensus/profitexpress) 在 raw_path 与 transform_desc 中声明
        "raw_fields": [m for m in (spec["fy0_matrix"], spec["legacy"]) if m],
        "extract_snippet": (
            f"raw {RAW_DATASET}: filter cycle=180d & yeartype in (FY1,FY2) [{spec['est_field']}]; "
            f"{spec['kind']} ratio (负基数分母取绝对值); ffill(limit={FFILL_LIMIT_DAYS})"
        ),
        "scope": "Wind A 股滚动一致预期 (AShareConsensusRollingData 停更后的存续替代)",
        "frequency": "1d",
        "adjusted": "不复权",
        "known_limitations": [
            "复刻口径与旧表逐项实证对齐 (公式含负基数约定 / 180d cycle / 归母净利润 / 营业总收入 / 业绩快报先行切换基准)",
            "重叠期残差主要来自旧表自身缺陷 (如年初基准错误回退到已被年报下修的快报值, 300130 2024-01 实证) 与年报修正时序细节",
            f"事件 → 自然日 ffill(limit={FFILL_LIMIT_DAYS}) 与 Wind 端逐日网格存在边界差异",
            f"旧表 [[matrix/{spec['legacy']}|{spec['legacy']}]] 数据截至 2025-01-24 (Wind AShareConsensusRollingData 停更)",
        ],
        "same_type_diff_source": [
            {
                "path": spec["legacy"],
                "diff_desc": "被替代的旧 AShareConsensusRollingData 直转 matrix (2004-09 ~ 2025-01-24 停更, 历史段仍可参照)",
            },
        ],
        "update_time": today,
    }


def build(dry_run: bool = False) -> dict:
    today = datetime.now(UTC).date().isoformat()
    events = _load_consensus_events()
    summary: dict = {"events": len(events), "matrices": {}}

    # FY0 实际值 (两套口径, 各为 快报 ∪ RQ 年报 PIT 事件流)
    fy0_np = _attach_fy0(events, _fy0_event_stream(OUTPUTS["net_profit_yoy"]["fy0_matrix"], "net_profit_excl_min_int_inc"))
    fy0_rev = _attach_fy0(events, _fy0_event_stream(OUTPUTS["oper_revenue_yoy"]["fy0_matrix"], "oper_rev"))

    # 事件级同比 (consensus 万元 ×1e4 → 元, 与 RQ 实际值同单位)。
    # 负基数约定与旧表对齐: 分母取 |基期| (688515 2024-02 实证: 旧表 YOY=-31741.4
    # = (FY1-FY0)/|FY0|, 带符号分母会反号); 基期>0 时与 FY1/FY0-1 等价。
    events = events.assign(
        net_profit_yoy=(events["np_fy1"] * 1e4 - fy0_np) / fy0_np.abs() * 100.0,
        net_profit_yoy2=(events["np_fy2"] - events["np_fy1"]) / events["np_fy1"].abs() * 100.0,
        oper_revenue_yoy=(events["rev_fy1"] * 1e4 - fy0_rev) / fy0_rev.abs() * 100.0,
        oper_revenue_yoy2=(events["rev_fy2"] - events["rev_fy1"]) / events["rev_fy1"].abs() * 100.0,
    )

    builder = MatrixBuilder(_matrix_root())
    for key, spec in OUTPUTS.items():
        grid = _to_daily_grid(events, key)
        long = grid.stack().rename("value").reset_index()
        long.columns = ["date", "wind_code", "value"]
        summary["matrices"][spec["matrix"]] = {
            "rows": len(long),
            "dates": f"{grid.index.min().date()}..{grid.index.max().date()}",
            "symbols": grid.shape[1],
        }
        if dry_run:
            continue
        builder.build_from_raw(
            raw_df=long,
            matrix_name=spec["matrix"],
            form="OTV",
            fields_spec={
                "date_col": "date",
                "ann_date_col": "date",
                "biz_date_col": "date",
                "symbol_col": "wind_code",
                "field": "value",
            },
            md_meta=_md_meta(spec, today),
            user="agent",
            version="v1",
        )
    return summary


def verify(start: str = "2010-01-01", end: str = "2025-01-24") -> dict:
    """与旧 rolling matrix 重叠期对齐验证 (corr / 中位相对差 / 5% 大偏差占比)。"""
    out: dict = {}
    for spec in OUTPUTS.values():
        new_path = _matrix_root() / f"{spec['matrix']}.parquet"
        old_path = _matrix_root() / f"{spec['legacy']}.parquet"
        if not (new_path.exists() and old_path.exists()):
            out[spec["matrix"]] = "missing"
            continue
        new = pd.read_parquet(new_path)
        old = pd.read_parquet(old_path)
        for frame in (new, old):
            if isinstance(frame.index, pd.MultiIndex):
                frame.index = pd.to_datetime(frame.index.get_level_values(0))
        new = new.loc[(new.index >= start) & (new.index <= end)]
        old = old.loc[(old.index >= start) & (old.index <= end)]
        cols = new.columns.intersection(old.columns)
        idx = new.index.intersection(old.index)
        a = new.loc[idx, cols]
        b = old.loc[idx, cols]
        mask = a.notna() & b.notna()
        av = a.where(mask).stack()
        bv = b.where(mask).stack()
        diff = (av - bv).abs()
        denom = bv.abs().clip(lower=1.0)
        out[spec["matrix"]] = {
            "points": int(len(av)),
            "corr": round(float(av.corr(bv)), 6),
            "median_abs_diff": round(float(diff.median()), 4),
            "p99_abs_diff": round(float(diff.quantile(0.99)), 4),
            "share_rel_gt_5pct": round(float((diff / denom > 0.05).mean()), 6),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true", help="构建后与旧 rolling matrix 重叠期对齐验证")
    args = parser.parse_args()

    summary = build(dry_run=args.dry_run)
    print("[build]", summary)
    if args.verify and not args.dry_run:
        report = verify()
        print("[verify]")
        for name, stats in report.items():
            print(" ", name, stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
