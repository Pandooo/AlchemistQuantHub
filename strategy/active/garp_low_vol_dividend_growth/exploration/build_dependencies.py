"""build_dependencies.py — v0.1.1 matrix-build 任务执行脚本

★ v0.1.1 修订 (2026-05-22): H2/H3 改为 gogoal/report 一致预期派生, 移除历史代理路径.

修订要点:
- 移除: ricequant_cn_eq_stock_fin_is_pit_net_profit_y (历史年度净利润, 仅用于历史支付率均值)
- 移除: ricequant_cn_eq_stock_consensus_net_profit_t (rq 一致预期, 改用 gogoal)
- 新增: gogoal_cn_eq_stock_forecast_{np,eps,dps}_fy1_med (gogoal/report 派生, FY1 滚动中位数)
- 保留: ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit (仅亏损分支判定)

★ 9 项 build 任务 (按简单到复杂):
1. basicinfo                 OV     ~0.5MB raw    极快
2. quote_total_turnover      OTV    ~415MB raw    1-3 min
3. quote_high                OTV    同上          1-3 min
4. quote_low                 OTV    同上          1-3 min
5. dividend_y_sum            OTV    1MB raw       极快
6. fin_is_ttm_np             OTV PIT 221MB raw   1-3 min
7. fin_bs_sewithoutmi        OTV PIT 191MB raw   1-3 min
8. fin_bs_undistributed      OTV PIT 191MB raw   1-3 min
9. index_csi_dividend        OTV    filter 000922 ~30s

★ 3 项 gogoal 派生 build (最复杂, 1.7GB raw, 滚动中位数聚合):
10. gogoal_forecast_np_fy1_med    OTV 派生  5-10 min
11. gogoal_forecast_eps_fy1_med   OTV 派生  5-10 min
12. gogoal_forecast_dps_fy1_med   OTV 派生  5-10 min

用法:
    cd /Users/panyue/Projects/AlchemistQuantHub
    .venv/bin/python3 strategy/research/panyue/active/garp_low_vol_dividend_growth/exploration/build_dependencies.py \
        [--only basicinfo|quote|dividend|fin|index|gogoal|all]
"""

from __future__ import annotations

import warnings

warnings.warn(
    "AQH matrix治理警告: 本 research 文件仍使用旧 matrix 入口或直接 matrix parquet 路径。"
    " 单独维护、调整或跑通前必须迁移到 quant_core.data.matrix.MatrixAdapter/MatrixBuilder "
    "或 /auto-data:matrix CLI。",
    RuntimeWarning,
    stacklevel=2,
)
# TODO(matrix-governance): 旧入口仅作历史 research 兼容；维护时必须迁移到 quant_core.data.matrix。

import argparse
import glob
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from quant_core.data.adapter import raw_to_matrix


def _load_concat(pattern: str) -> pd.DataFrame:
    """加载年度分区 parquet 全量 concat (★ 全量铁律, 不切年份)."""
    files = sorted(glob.glob(pattern))
    if not files:
        raise FileNotFoundError(f"无匹配文件: {pattern}")
    dfs = [pd.read_parquet(f) for f in files]
    df = pd.concat(dfs, ignore_index=True)
    print(f"  loaded {len(files)} files, shape={df.shape}")
    return df


# ============== 任务 1: basicinfo (OV) ==============
def build_basicinfo_listed_date() -> None:
    print("\n=== [1] ricequant_cn_cs_basicinfo_listed_date (OV) ===")
    df = pd.read_parquet(".data/raw/ricequant/cn_cs_instrument/snapshot.parquet")
    df = df[["secu_code", "listed_date", "de_listed_date", "status", "board_type", "special_type"]].copy()
    df = df.drop_duplicates(subset=["secu_code"], keep="last")
    raw_to_matrix(
        raw_df=df,
        matrix_name="ricequant_cn_cs_basicinfo_listed_date",
        form="OV",
        fields_spec={"symbol_col": "secu_code"},
        md_meta={
            "matrix_source": "ricequant.cn_cs_instrument (RQData all_instruments type=CS)",
            "transform_desc": "OV 静态快照, drop_duplicates(secu_code) keep last",
            "raw_path": ".data/raw/ricequant/cn_cs_instrument/",
            "raw_fields": ["secu_code", "listed_date", "de_listed_date", "status", "board_type", "special_type"],
            "extract_snippet": "df[basic_cols].drop_duplicates('secu_code')",
            "scope": "A 股全市场 (不含北交所)",
            "frequency": "static",
            "known_limitations": [
                "de_listed_date='0000-00-00' 表在市需特殊处理",
                "不含北交所",
                "industry_code 不可回溯历史",
            ],
        },
        user="panyue",
        version="v1",
    )


# ============== 任务 2-4: quote_1d OTV ==============
def build_quote_1d_otv(field: str) -> None:
    """target field 只 build 单字段 OTV (用户指令: 不要将全表转为多个 matrix)"""
    print(f"\n=== ricequant_cn_eq_stock_quote_1d_{field} (OTV 单字段) ===")
    df = _load_concat(".data/raw/ricequant/cn_cs_quote_1d/*.parquet")
    raw_to_matrix(
        raw_df=df[["secu_code", "date", field]],
        matrix_name=f"ricequant_cn_eq_stock_quote_1d_{field}",
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "secu_code", "field": field},
        md_meta={
            "matrix_source": f"ricequant.cn_cs_quote_1d — {field}",
            "transform_desc": f"OTV: pivot (date × secu_code → {field})",
            "raw_path": ".data/raw/ricequant/cn_cs_quote_1d/",
            "raw_fields": ["secu_code", "date", field],
            "extract_snippet": f"pivot(date, secu_code, {field})",
            "scope": "A 股全市场",
            "frequency": "1d",
            "known_limitations": ["不复权 (复权请用 _adj_factor matrix 派生)"],
        },
        user="panyue",
        version="v1",
    )


# ============== 任务 5: dividend_y_sum (OTV 年度聚合) ==============
def build_dividend_y_sum() -> None:
    print("\n=== [5] ricequant_cn_eq_stock_dividend_y_sum (OTV 年度聚合) ===")
    df = _load_concat(".data/raw/ricequant/cn_cs_dividend/*.parquet")
    df["ex_year"] = pd.to_datetime(df["ex_dividend_date"]).dt.year
    df = df.dropna(subset=["ex_year"])
    df["ex_year"] = df["ex_year"].astype(int)
    agg = df.groupby(["secu_code", "ex_year"])["dividend_cash_before_tax"].sum().reset_index()
    agg["biz_date"] = pd.to_datetime(agg["ex_year"].astype(str) + "-12-31")
    agg["ann_date"] = agg["biz_date"]
    raw_to_matrix(
        raw_df=agg[["secu_code", "ann_date", "biz_date", "dividend_cash_before_tax"]],
        matrix_name="ricequant_cn_eq_stock_dividend_y_sum",
        form="OTV",
        fields_spec={
            "date_col": "biz_date",
            "ann_date_col": "ann_date",
            "biz_date_col": "biz_date",
            "symbol_col": "secu_code",
            "field": "dividend_cash_before_tax",
        },
        md_meta={
            "matrix_source": "ricequant.cn_cs_dividend - 按 ex_year 聚合现金分红",
            "transform_desc": "事件流 → 年度 sum (ex_dividend_date 所在自然年). 双 index ann==biz=YYYY-12-31",
            "raw_path": ".data/raw/ricequant/cn_cs_dividend/",
            "raw_fields": ["secu_code", "ex_dividend_date", "dividend_cash_before_tax"],
            "extract_snippet": "groupby(secu_code, year(ex_dividend_date))['dividend_cash_before_tax'].sum()",
            "scope": "A 股全市场",
            "frequency": "1y",
            "known_limitations": [
                "按 ex_dividend_date (除息日) 计入对应年度, 非公告日",
                "未含特别分红 special_dividend 标记",
                "ann_date = biz_date 简化版 (PIT 等价于次年初); 严格 PIT 需用方案公告日",
            ],
        },
        user="panyue",
        version="v1",
    )


# ============== 任务 6-8: 财务 PIT (OTV 双 index) ==============
def build_fin_pit(table: str, field: str, matrix_name: str) -> None:
    """财务 PIT matrix build (双 index from cn_cs_fin/{bs,is}/ALL).

    只 build 目标字段, 不一次性 build 整表 (用户指令).
    """
    print(f"\n=== {matrix_name} (OTV PIT, table={table}, field={field}) ===")
    df = _load_concat(f".data/raw/ricequant/cn_cs_fin/{table}/ALL/*.parquet")
    print(f"  available cols (first 20): {df.columns.tolist()[:20]}")
    ann_col_candidates = ["info_date", "announce_date", "ann_date", "publish_date"]
    biz_col_candidates = ["end_date", "fiscal_period_end", "report_date", "biz_date", "quarter"]
    ann_col = next((c for c in ann_col_candidates if c in df.columns), None)
    biz_col = next((c for c in biz_col_candidates if c in df.columns), None)
    if not ann_col or not biz_col:
        raise RuntimeError(f"无法找到 ann/biz 列. cols 前 30: {df.columns.tolist()[:30]}")
    if field not in df.columns:
        candidates = [c for c in df.columns if any(k in c.lower() for k in [field[:6].lower(), "profit", "equity"])][:10]
        raise RuntimeError(f"field={field} 不在 raw 列. 候选: {candidates}")
    sub = df[["secu_code", ann_col, biz_col, field]].copy()
    sub = sub.dropna(subset=[ann_col, biz_col, field])
    # quarter 格式 (e.g. "2024q1") → 转换为季末日期
    if biz_col == "quarter":
        q_map = {"q1": "-03-31", "q2": "-06-30", "q3": "-09-30", "q4": "-12-31"}
        sub["biz_date"] = pd.to_datetime(
            sub["quarter"].astype(str).str[:4] + sub["quarter"].astype(str).str[4:].str.lower().map(q_map)
        )
        biz_col = "biz_date"
    raw_to_matrix(
        raw_df=sub[["secu_code", ann_col, biz_col, field]],
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={
            "ann_date_col": ann_col,
            "biz_date_col": biz_col,
            "date_col": ann_col,
            "symbol_col": "secu_code",
            "field": field,
        },
        md_meta={
            "matrix_source": f"ricequant.cn_cs_fin/{table}/ALL — {field} (PIT 全版本)",
            "transform_desc": f"OTV 双 index PIT: ann={ann_col}, biz={biz_col}, value={field}",
            "raw_path": f".data/raw/ricequant/cn_cs_fin/{table}/ALL/",
            "raw_fields": ["secu_code", ann_col, biz_col, field],
            "extract_snippet": f"OTV pivot with dual index (ann={ann_col}, biz={biz_col})",
            "scope": "A 股全市场",
            "frequency": "1q",
            "known_limitations": [
                "PIT 全版本含修正前数据, 防未来用 MatrixAdapter.get_matrix(T=) 自动 ann<=T 切",
                "consume 端必须用 MatrixAdapter, 禁手写 groupby+resample",
            ],
        },
        user="panyue",
        version="v1",
    )


# ============== 任务 9: index csi_dividend (filter 000922) ==============
def build_index_csi_dividend() -> None:
    print("\n=== [9] ricequant_cn_eq_index_quote_1d_close_csi_dividend (filter 000922) ===")
    df = _load_concat(".data/raw/ricequant/cn_indx_quote_1d/*.parquet")
    sample = df["secu_code"].unique()[:30] if "secu_code" in df.columns else None
    print(f"  secu_code samples: {sample[:10] if sample is not None else 'no secu_code col'}")
    target_codes = ["000922.SH", "000922.XSHG", "000922"]
    df_dvd = df[df["secu_code"].isin(target_codes)]
    if df_dvd.empty:
        # 试找 contains "000922"
        df_dvd = df[df["secu_code"].astype(str).str.contains("000922", na=False)]
    if df_dvd.empty:
        raise RuntimeError(f"未找到 000922 行情. 唯一值前 30: {sample}")
    raw_to_matrix(
        raw_df=df_dvd[["secu_code", "date", "close"]],
        matrix_name="ricequant_cn_eq_index_quote_1d_close_csi_dividend",
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "secu_code", "field": "close"},
        md_meta={
            "matrix_source": "ricequant.cn_indx_quote_1d - 中证红利 000922 close",
            "transform_desc": "OTV: filter secu_code=000922 + pivot close",
            "raw_path": ".data/raw/ricequant/cn_indx_quote_1d/",
            "raw_fields": ["secu_code", "date", "close"],
            "extract_snippet": "df[df.secu_code=='000922.XSHG'][['date','close']]",
            "scope": "中证红利指数 000922",
            "frequency": "1d",
            "known_limitations": [
                "本 matrix 是价格指数 (不含分红再投), 全收益版应为 H30269",
                "用于 benchmark 计算时收益已含价格变动, 不含成分股分红",
            ],
        },
        user="panyue",
        version="v1",
    )


# ============== 任务 10-12: gogoal/report 派生 (FY1 滚动中位数) ==============
def build_gogoal_forecast_fy1_med(field: str) -> None:
    """从 gogoal/report 派生 FY1 (本年度) 滚动 180 天中位数 matrix.

    实现:
    1. 加载 gogoal/report 全量 (1.7GB, 21 年)
    2. filter: report_year == year(create_date) (即 FY1, 当年预测)
    3. 按 (stock_code, create_date) 按日聚合: 取所有 organ 当日发布的研报的 forecast_field 中位数
    4. 按 stock_code reindex 到交易日历 + rolling(180D).median() 得到滚动中位数面板
    5. raw_to_matrix OTV 落盘

    Args:
        field: forecast_np / forecast_eps / forecast_dps
    """
    matrix_name = f"gogoal_cn_eq_stock_forecast_{field.replace('forecast_', '')}_fy1_med"
    print(f"\n=== {matrix_name} (gogoal/report 派生, FY1 滚动 180d 中位数) ===")
    df = _load_concat(".data/raw/gogoal/report/*.parquet")
    print(f"  raw cols: stock_code, create_date, report_year, {field}")

    # 1. filter FY1: report_year = year(create_date)
    df["create_date"] = pd.to_datetime(df["create_date"])
    df = df.dropna(subset=["create_date", "report_year", field, "stock_code"])
    df = df[df["report_year"].astype(int) == df["create_date"].dt.year]
    print(f"  after FY1 filter: {df.shape}")

    # 2. 按 (stock_code, create_date) 按日聚合: 取所有 organ 当日发布的研报的 forecast_field 中位数
    daily = (
        df.groupby(["stock_code", df["create_date"].dt.normalize()])[field]
        .median()
        .reset_index()
        .rename(columns={"create_date": "date"})
    )
    print(f"  after daily median: {daily.shape}")

    # 3. 按 stock_code reindex 到交易日历 + rolling 180D 中位数
    # 简化: 用每只股票自己的 date range, reindex to all dates, ffill 然后 rolling
    # 实际工程: 用交易日历更严谨, 但月频策略对此不敏感
    result_dfs = []
    for stock_code, grp in daily.groupby("stock_code"):
        grp = grp.set_index("date").sort_index()
        # ffill 到每日 + rolling 180D
        full_idx = pd.date_range(grp.index.min(), grp.index.max(), freq="D")
        s = grp[field].reindex(full_idx).ffill(limit=365)  # 限制 ffill 长度防止远期信息泄漏
        # rolling 180D 中位数
        s = s.rolling(window=180, min_periods=30).median()
        s.name = field
        s.index.name = "date"
        result = s.reset_index()
        result["stock_code"] = stock_code
        result_dfs.append(result)

    out = pd.concat(result_dfs, ignore_index=True)
    out = out.dropna(subset=[field])
    print(f"  after rolling: {out.shape}")

    # rename stock_code → secu_code (统一资产代码格式)
    out = out.rename(columns={"stock_code": "secu_code"})
    # gogoal stock_code 格式可能不一致, 简单标准化 (e.g. '000001' → '000001.SZ')
    # 实际 gogoal stock_code 通常含 .SZ/.SH 后缀, 若无则需补
    def _normalize(code):
        s = str(code).strip()
        if "." in s:
            return s
        if s.startswith(("600", "601", "603", "605", "688", "900")):
            return f"{s}.SH"
        elif s.startswith(("000", "002", "003", "300", "301", "200")):
            return f"{s}.SZ"
        return s
    out["secu_code"] = out["secu_code"].apply(_normalize)

    raw_to_matrix(
        raw_df=out[["secu_code", "date", field]],
        matrix_name=matrix_name,
        form="OTV",
        fields_spec={"date_col": "date", "symbol_col": "secu_code", "field": field},
        md_meta={
            "matrix_source": f"gogoal/report.{field} (单条研报) → 派生 FY1 滚动 180 天中位数",
            "transform_desc": (
                f"派生路径: filter report_year=year(create_date) → daily groupby median → "
                f"reindex daily + ffill(limit=365) + rolling(180D).median()"
            ),
            "raw_path": ".data/raw/gogoal/report/",
            "raw_fields": ["stock_code", "create_date", "report_year", field],
            "extract_snippet": (
                f"df_fy1 = df[df.report_year==df.create_date.dt.year]; "
                f"daily = df_fy1.groupby(['stock_code', date])[{field!r}].median(); "
                f"out = daily.reindex(daily_calendar).ffill(limit=365).rolling('180D').median()"
            ),
            "scope": "A 股 (gogoal 覆盖范围, 中小盘可能缺)",
            "frequency": "1d (派生面板)",
            "known_limitations": [
                "仅 FY1 (本年) 一致预期, T+1/T+2 暂未派生",
                "rolling 180 天窗口窗内 ffill 限制 365 天 (防远期信息泄漏)",
                "stock_code → secu_code 标准化: 600/601/603/605/688/900 → .SH; 000/002/003/300/301/200 → .SZ",
                "min_periods=30 (至少 30 个交易日有数据才输出中位数)",
                "本 matrix 是派生 matrix, 用于报告 p10 预期支付率 E_payout = E_DPS / E_EPS 实现"
                if field in ("forecast_dps", "forecast_eps")
                else "本 matrix 用于报告 p10 预期股息 E_DVD = E_NP × E_payout 实现",
            ],
        },
        user="panyue",
        version="v1",
    )


# ---- 主流程 ----
TASKS = [
    ("basicinfo", build_basicinfo_listed_date),
    ("quote_total_turnover", lambda: build_quote_1d_otv("total_turnover")),
    ("quote_high", lambda: build_quote_1d_otv("high")),
    ("quote_low", lambda: build_quote_1d_otv("low")),
    ("dividend_y_sum", build_dividend_y_sum),
    ("fin_is_ttm_np", lambda: build_fin_pit("is", "net_profitTTM", "ricequant_cn_eq_stock_fin_is_pit_net_profit_ttm")),
    ("fin_bs_se", lambda: build_fin_pit("bs", "equity_parent_company", "ricequant_cn_eq_stock_fin_bs_pit_sewithoutmi")),
    ("fin_bs_undistr", lambda: build_fin_pit("bs", "undistributed_profit", "ricequant_cn_eq_stock_fin_bs_pit_undistributed_profit")),
    ("index_csi_dividend", build_index_csi_dividend),
    # v0.1.1: gogoal/report 派生 (替代原 rq consensus)
    ("gogoal_fy1_np", lambda: build_gogoal_forecast_fy1_med("forecast_np")),
    ("gogoal_fy1_eps", lambda: build_gogoal_forecast_fy1_med("forecast_eps")),
    ("gogoal_fy1_dps", lambda: build_gogoal_forecast_fy1_med("forecast_dps")),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", default="all", help="all / 任务名 (逗号分隔)")
    args = parser.parse_args()

    if args.only == "all":
        selected = TASKS
    else:
        wanted = set(args.only.split(","))
        selected = [(name, fn) for name, fn in TASKS if name in wanted]

    print(f"将执行 {len(selected)} 项 matrix-build:")
    for name, _ in selected:
        print(f"  - {name}")

    for name, fn in selected:
        t0 = time.time()
        try:
            fn()
            print(f"✅ {name} 完成 ({time.time() - t0:.1f}s)")
        except Exception as e:
            print(f"❌ {name} 失败: {e}")
            import traceback
            traceback.print_exc()
            print("继续下一项...")


if __name__ == "__main__":
    main()
