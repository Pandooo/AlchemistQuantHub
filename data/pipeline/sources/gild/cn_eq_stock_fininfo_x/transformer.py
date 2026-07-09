"""
gild_cn_eq_stock_fininfo_x Transformer — PIT (Point-in-Time) 版本

从聚源已落库的 MRQ (原始报表) 数据计算衍生频率，保留所有公告版本
（正式报告 + 修正公告 + 预报），确保 Point-in-Time 正确性。

  基础衍生:
    Q_from_MRQ    : MRQ 累计 → 单季度差分（仅 flow_ytd 列）
    TTM_from_MRQ  : 直接从 MRQ 计算 TTM（仅 flow_ytd 列）
    H_from_MRQ    : MRQ → 半年度（仅 flow_semi + balance_semi 列）

  同比衍生:
    YOY           : 通用同比 = (curr - prev) / |prev|

PIT 核心设计:
  - 不对 (secucode, enddate) 做去重，保留所有 infopubldate 版本
  - 每个衍生值通过 "event-list" 模式计算: 收集所有相关输入期的
    infopubldate 事件，在每个事件时点取各输入的最新可用版本
  - 仅在衍生值实际变化时 emit 新记录（避免冗余膨胀）
  - 级联自动处理: 修正公告的 pubdate 出现在事件列表中，自然触发
    相邻季度的 Q/TTM/H 重算和跨年的 YOY 重算

输出主键: (secucode, enddate, infopubldate)

下游使用:
  q_at_D = q[q['infopubldate'] <= D].sort_values('infopubldate') \\
           .drop_duplicates(subset=['secucode','enddate'], keep='last')

字段分流依据 field_types.yaml 中的累计类型标记:
  flow_ytd     → Q, TTM
  flow_semi    → H (差分)
  balance_semi → H (透传)
  balance      → 不做衍生（直接引用 MRQ）
  exclude      → 不参与任何衍生计算

无外部 API 调用，读写均在本地 .cache/ 目录。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd
import yaml

logger = logging.getLogger(__name__)

from data.pipeline.base.cache_path import GILD_CACHE

ROOT = Path(__file__).resolve().parents[4]
CACHE_ROOT = GILD_CACHE / "cn_eq_stock_fininfo"

# 元数据列（不参与数值计算）
_META_COLS = frozenset({
    "secucode", "secumarket", "id", "infopubldate", "infosource",
    "bulletintype", "companycode", "enddate", "ifadjusted", "ifmerged",
    "accountingstandards", "enterprisetype",
})

# 字段分类配置缓存
_field_types_cache: dict[str, dict[str, str]] | None = None


def _load_field_types() -> dict[str, dict[str, str]]:
    """加载 field_types.yaml，返回 {stmt: {col: type}}。"""
    global _field_types_cache
    if _field_types_cache is not None:
        return _field_types_cache
    ft_path = Path(__file__).parent / "field_types.yaml"
    with open(ft_path, encoding="utf-8") as f:
        _field_types_cache = yaml.safe_load(f)
    return _field_types_cache


def _split_cols(
    df: pd.DataFrame, stmt: str
) -> dict[str, list[str]]:
    """按 field_types.yaml 将 DataFrame 的数值列分流。"""
    field_types = _load_field_types()
    stmt_types = field_types.get(stmt, {})

    num_cols = [c for c in df.select_dtypes(include="number").columns if c not in _META_COLS]

    result: dict[str, list[str]] = {
        "flow_ytd": [], "flow_semi": [],
        "balance": [], "balance_semi": [], "exclude": [],
    }
    for col in num_cols:
        ftype = stmt_types.get(col)
        if ftype is None:
            logger.warning(f"字段 {stmt}.{col} 未在 field_types.yaml 中定义，当作 flow_ytd")
            ftype = "flow_ytd"
        result[ftype].append(col)

    return result


def _filter_periods(df: pd.DataFrame) -> pd.DataFrame:
    """过滤非标报告期（保留月=3/6/9/12），不做去重。"""
    return df[df["enddate"].dt.month.isin([3, 6, 9, 12])].copy()


def _meta_cols_in(df: pd.DataFrame) -> list[str]:
    """返回 df 中存在的元数据列。"""
    return [c for c in df.columns if c in _META_COLS or not pd.api.types.is_numeric_dtype(df[c])]


# ── PIT 公式工厂 ─────────────────────────────────────────────────────────

def _safe_float64(s: pd.Series) -> np.ndarray:
    """把 pandas Series 安全转为 np.ndarray(float64).

    原 `s.to_numpy(dtype="float64")` 遇到 pandas nullable dtype 的 pd.NA 时会抛
    `TypeError: float() argument must be a string or a real number, not 'NAType'`.
    pd.to_numeric(errors='coerce') 会把 pd.NA / 字符串等无法转数值的值变成 NaN.
    场景: merge 脚本为了兼容 STIB 合并曾把数值冲突列转 string, 在下游 transform 时
    这些列变成了 object + pd.NA 混合, 需这里兜底.
    """
    return pd.to_numeric(s, errors='coerce').to_numpy(dtype='float64')


def _formula_passthrough(cols: list[str]) -> Callable:
    """直接透传: Q1 = MRQ, TTM(1231) = MRQ, H1 = MRQ。"""
    def fn(latest: dict[str, pd.Series]) -> np.ndarray:
        return _safe_float64(latest["t"][cols])
    return fn


def _formula_diff(cols: list[str]) -> Callable:
    """差分: Q2=curr-base, H2=curr-base。"""
    def fn(latest: dict[str, pd.Series]) -> np.ndarray:
        return _safe_float64(latest["curr"][cols]) - _safe_float64(latest["base"][cols])
    return fn


def _formula_ttm(cols: list[str]) -> Callable:
    """TTM: curr + annual_prev - same_prev。"""
    def fn(latest: dict[str, pd.Series]) -> np.ndarray:
        c = _safe_float64(latest["curr"][cols])
        a = _safe_float64(latest["annual_prev"][cols])
        s = _safe_float64(latest["same_prev"][cols])
        return c + a - s
    return fn


def _formula_yoy(cols: list[str]) -> Callable:
    """YOY: (curr - prev) / |prev|, prev=0 → NaN。"""
    def fn(latest: dict[str, pd.Series]) -> np.ndarray:
        c = _safe_float64(latest["curr"][cols])
        p = _safe_float64(latest["prev"][cols])
        abs_p = np.abs(p)
        with np.errstate(divide="ignore", invalid="ignore"):
            yoy = (c - p) / abs_p
        yoy[abs_p == 0] = np.nan
        yoy[np.isnan(c) | np.isnan(p)] = np.nan
        return yoy
    return fn


# ── PIT 核心引擎 ─────────────────────────────────────────────────────────

def _compute_pit(
    inputs: dict[str, pd.DataFrame],
    formula: Callable[[dict[str, pd.Series]], np.ndarray | None],
    template_role: str,
    value_cols: list[str],
) -> list[dict]:
    """PIT 事件驱动计算引擎。

    对一组输入 DataFrame（各 role 的记录，需按 infopubldate 排序），
    收集所有 infopubldate 事件，在每个事件时点取各 role 的最新版本，
    调用 formula 计算衍生值，仅在值变化时输出记录。

    Args:
        inputs:        {role_name: DataFrame}，每个 DF 需含 infopubldate 列且已排序
        formula:       (dict[str, Series]) → ndarray(len(value_cols)) | None
        template_role: 输出行的元数据来源（secucode, enddate 等取自该 role 的最新记录）
        value_cols:    衍生值列名列表

    Returns:
        list[dict]，每个 dict 是一条 PIT 版本的输出记录
    """
    if any(df.empty for df in inputs.values()):
        return []

    # 收集所有事件时点（排序去重）
    all_pubs = sorted({
        pub for df in inputs.values()
        for pub in df["infopubldate"] if pd.notna(pub)
    })

    results: list[dict] = []
    prev_vals: np.ndarray | None = None

    for pub in all_pubs:
        # 取各 role 在此时点的最新可用记录
        latest: dict[str, pd.Series] = {}
        all_ok = True
        for role, df in inputs.items():
            mask = df["infopubldate"] <= pub
            if not mask.any():
                all_ok = False
                break
            latest[role] = df.loc[mask].iloc[-1]

        if not all_ok:
            continue

        # 计算衍生值
        vals = formula(latest)
        if vals is None:
            continue

        # 仅在值变化时 emit
        if prev_vals is not None and np.allclose(vals, prev_vals, equal_nan=True):
            continue
        prev_vals = vals.copy()

        # 构建输出行: 模板元数据 + 事件 pubdate + 计算值
        tmpl = latest[template_role]
        row = {col: tmpl[col] for col in tmpl.index if col not in value_cols}
        row["infopubldate"] = pub
        for i, col in enumerate(value_cols):
            row[col] = vals[i]

        results.append(row)

    return results


def _emit_nan_rows(
    target_df: pd.DataFrame, value_cols: list[str],
) -> list[dict]:
    """当无法计算时，为 target 的每个版本输出 NaN 行。"""
    rows = []
    for _, r in target_df.iterrows():
        d = {col: r[col] for col in r.index}
        for c in value_cols:
            d[c] = np.nan
        rows.append(d)
    return rows


# ── 核心计算函数 ──────────────────────────────────────────────────────────

def _compute_q_from_mrq(mrq: pd.DataFrame, stmt: str) -> pd.DataFrame:
    """PIT 单季度差分，仅处理 flow_ytd 列。

    Q1 (0331) = MRQ[Q1]
    Q2 (0630) = MRQ[Q2] - MRQ[Q1]
    Q3 (0930) = MRQ[Q3] - MRQ[Q2]
    Q4 (1231) = MRQ[Q4] - MRQ[Q3]

    保留所有公告版本，级联自动处理。
    """
    df = _filter_periods(mrq)
    if df.empty:
        return pd.DataFrame()

    col_groups = _split_cols(df, stmt)
    flow_cols = col_groups["flow_ytd"]
    if not flow_cols:
        return pd.DataFrame()

    meta = _meta_cols_in(df)
    keep_cols = list(dict.fromkeys(meta + flow_cols))
    df = df[[c for c in keep_cols if c in df.columns]].copy()
    df = df.sort_values(["secucode", "enddate", "infopubldate"])

    PREV_MONTH = {6: 3, 9: 6, 12: 9}
    f_pass = _formula_passthrough(flow_cols)
    f_diff = _formula_diff(flow_cols)

    all_results: list[dict] = []

    for sec, sec_df in df.groupby("secucode"):
        month_groups = {
            m: g.sort_values("infopubldate")
            for m, g in sec_df.groupby(sec_df["enddate"].dt.month)
        }

        for month in sorted(month_groups):
            target = month_groups[month]

            if month == 3:
                all_results.extend(
                    _compute_pit({"t": target}, f_pass, "t", flow_cols)
                )
            else:
                base = month_groups.get(PREV_MONTH[month])
                if base is None or base.empty:
                    all_results.extend(_emit_nan_rows(target, flow_cols))
                    continue
                all_results.extend(
                    _compute_pit({"curr": target, "base": base}, f_diff, "curr", flow_cols)
                )

    if not all_results:
        return pd.DataFrame()

    result = pd.DataFrame(all_results)
    result = result.drop_duplicates(
        subset=["secucode", "enddate", "infopubldate"], keep="last"
    )
    return result.reset_index(drop=True)


def _compute_ttm_from_mrq(
    mrq_curr: pd.DataFrame,
    mrq_prev: pd.DataFrame,
    year: int,
    stmt: str,
) -> pd.DataFrame:
    """PIT TTM 计算，仅处理 flow_ytd 列。

    TTM(12-31) = MRQ(12-31)_curr
    TTM(D)     = MRQ(D)_curr + MRQ(12-31)_prev - MRQ(D)_prev

    保留所有公告版本，跨年级联自动处理。
    """
    curr = _filter_periods(mrq_curr)
    prev = _filter_periods(mrq_prev) if not mrq_prev.empty else pd.DataFrame()

    if curr.empty:
        return pd.DataFrame()

    col_groups = _split_cols(curr, stmt)
    flow_cols_all = col_groups["flow_ytd"]
    if not flow_cols_all:
        return pd.DataFrame()

    # 取 curr ∩ prev 的交集, 防止跨年 schema 漂移导致 _compute_pit 里 prev[cols] KeyError
    # 典型场景: curr=2024 含科创板合并后新增的 finrepformat/incometax, prev=2023 无
    if not prev.empty:
        prev_num = set(prev.select_dtypes(include="number").columns)
        flow_cols = [c for c in flow_cols_all if c in prev_num]
        dropped = set(flow_cols_all) - set(flow_cols)
        if dropped:
            logger.warning(f"_compute_ttm_from_mrq year={year}: curr/prev schema 不一致, 跳过列 {sorted(dropped)[:5]}")
    else:
        flow_cols = flow_cols_all
    if not flow_cols:
        return pd.DataFrame()

    meta = _meta_cols_in(curr)
    keep_cols = list(dict.fromkeys(meta + flow_cols))
    curr = curr[[c for c in keep_cols if c in curr.columns]].copy()
    curr = curr.sort_values(["secucode", "enddate", "infopubldate"])

    if not prev.empty:
        prev = prev[[c for c in keep_cols if c in prev.columns]].copy()
        prev = prev.sort_values(["secucode", "enddate", "infopubldate"])

    year_str = str(year)
    f_pass = _formula_passthrough(flow_cols)
    f_ttm = _formula_ttm(flow_cols)

    all_results: list[dict] = []

    for sec, sec_curr in curr.groupby("secucode"):
        # 当年各季度
        year_data = sec_curr[sec_curr["enddate"].dt.year == year]
        if year_data.empty:
            continue

        # 前一年数据
        sec_prev = (
            prev[prev["secucode"] == sec] if not prev.empty else pd.DataFrame()
        )

        month_curr = {
            m: g.sort_values("infopubldate")
            for m, g in year_data.groupby(year_data["enddate"].dt.month)
        }

        # 前年按月分组
        month_prev: dict[int, pd.DataFrame] = {}
        if not sec_prev.empty:
            prev_year_data = sec_prev[sec_prev["enddate"].dt.year == year - 1]
            if not prev_year_data.empty:
                month_prev = {
                    m: g.sort_values("infopubldate")
                    for m, g in prev_year_data.groupby(prev_year_data["enddate"].dt.month)
                }

        for month in sorted(month_curr):
            target = month_curr[month]

            if month == 12:
                # TTM(12-31) = MRQ(12-31) 直接
                all_results.extend(
                    _compute_pit({"t": target}, f_pass, "t", flow_cols)
                )
            else:
                annual_prev = month_prev.get(12)
                same_prev = month_prev.get(month)

                if annual_prev is None or same_prev is None:
                    all_results.extend(_emit_nan_rows(target, flow_cols))
                    continue

                all_results.extend(
                    _compute_pit(
                        {"curr": target, "annual_prev": annual_prev, "same_prev": same_prev},
                        f_ttm, "curr", flow_cols,
                    )
                )

    if not all_results:
        return pd.DataFrame()

    result = pd.DataFrame(all_results)
    result = result.drop_duplicates(
        subset=["secucode", "enddate", "infopubldate"], keep="last"
    )
    return result.reset_index(drop=True)


def _compute_h_from_mrq(mrq: pd.DataFrame, stmt: str) -> pd.DataFrame:
    """PIT 半年度频率，仅处理 flow_semi + balance_semi 列。

    flow_semi:
      H1 (0630) = MRQ[0630] 原值
      H2 (1231) = MRQ[1231] - MRQ[0630]

    balance_semi:
      H1 = MRQ[0630] 透传
      H2 = MRQ[1231] 透传
    """
    df = _filter_periods(mrq)
    if df.empty:
        return pd.DataFrame()

    col_groups = _split_cols(df, stmt)
    semi_cols = col_groups["flow_semi"]
    bal_semi_cols = col_groups["balance_semi"]
    target_cols = semi_cols + bal_semi_cols

    if not target_cols:
        return pd.DataFrame()

    meta = _meta_cols_in(df)
    keep_cols = list(dict.fromkeys(meta + target_cols))
    df = df[[c for c in keep_cols if c in df.columns]].copy()

    # 仅保留 0630 和 1231
    df = df[df["enddate"].dt.month.isin([6, 12])].copy()
    if df.empty:
        return pd.DataFrame()
    df = df.sort_values(["secucode", "enddate", "infopubldate"])

    # H1 (0630): flow_semi 和 balance_semi 都直接透传
    # H2 (1231): flow_semi 差分, balance_semi 透传
    f_h1 = _formula_passthrough(target_cols)

    all_results: list[dict] = []

    for sec, sec_df in df.groupby("secucode"):
        # 按年分组处理 H2 (需要同年 0630 做差分)
        for yr, yr_df in sec_df.groupby(sec_df["enddate"].dt.year):
            h1_recs = yr_df[yr_df["enddate"].dt.month == 6].sort_values("infopubldate")
            h2_recs = yr_df[yr_df["enddate"].dt.month == 12].sort_values("infopubldate")

            # H1 直接透传
            if not h1_recs.empty:
                all_results.extend(
                    _compute_pit({"t": h1_recs}, f_h1, "t", target_cols)
                )

            # H2: flow_semi 差分, balance_semi 透传
            if not h2_recs.empty:
                if semi_cols and not h1_recs.empty:
                    # 混合公式: flow_semi 差分 + balance_semi 透传
                    def _make_h2_formula(sc, bsc):
                        def fn(latest):
                            vals = np.empty(len(sc) + len(bsc), dtype="float64")
                            if sc:
                                c = latest["curr"][sc].to_numpy(dtype="float64")
                                b = latest["base"][sc].to_numpy(dtype="float64")
                                vals[:len(sc)] = c - b
                            if bsc:
                                vals[len(sc):] = latest["curr"][bsc].to_numpy(dtype="float64")
                            return vals
                        return fn

                    all_results.extend(
                        _compute_pit(
                            {"curr": h2_recs, "base": h1_recs},
                            _make_h2_formula(semi_cols, bal_semi_cols),
                            "curr", target_cols,
                        )
                    )
                elif semi_cols:
                    # 有 flow_semi 但无 H1 数据 → NaN
                    all_results.extend(_emit_nan_rows(h2_recs, semi_cols))
                    # balance_semi 仍可透传
                    if bal_semi_cols:
                        f_bal = _formula_passthrough(bal_semi_cols)
                        all_results.extend(
                            _compute_pit({"t": h2_recs}, f_bal, "t", bal_semi_cols)
                        )
                else:
                    # 仅 balance_semi → 直接透传
                    f_bal = _formula_passthrough(target_cols)
                    all_results.extend(
                        _compute_pit({"t": h2_recs}, f_bal, "t", target_cols)
                    )

    if not all_results:
        return pd.DataFrame()

    result = pd.DataFrame(all_results)
    result = result.drop_duplicates(
        subset=["secucode", "enddate", "infopubldate"], keep="last"
    )
    return result.reset_index(drop=True)


def _compute_yoy(
    curr_df: pd.DataFrame,
    prev_df: pd.DataFrame,
    year: int,
) -> pd.DataFrame:
    """PIT 通用同比计算。

    YOY = (curr - prev) / |prev|
    prev = 0 → NaN

    按 (secucode, enddate 的月-日后缀) 匹配去年同期。
    级联自动处理: 前一年修正的 derived 记录在事件列表中自然触发重算。
    """
    if curr_df.empty or prev_df.empty:
        return pd.DataFrame()

    # 取 curr ∩ prev 的数值列交集, 避免跨版本 schema 漂移 (如新加字段) 导致 KeyError
    # 典型场景: curr 2024 含科创板合并后新增的 finrepformat/incometax, prev 2023 无
    curr_num = {c for c in curr_df.select_dtypes(include="number").columns if c not in _META_COLS}
    prev_num = {c for c in prev_df.select_dtypes(include="number").columns if c not in _META_COLS}
    num_cols = sorted(curr_num & prev_num)
    if not num_cols:
        return pd.DataFrame()
    dropped = (curr_num | prev_num) - (curr_num & prev_num)
    if dropped:
        logger.warning(f"_compute_yoy year={year}: curr/prev schema 不一致, 跳过列 {sorted(dropped)[:5]}")

    # 确保 enddate 是 datetime; 同时只保留 meta + 交集列, 避免后续索引错列
    for d in [curr_df, prev_df]:
        if not pd.api.types.is_datetime64_any_dtype(d["enddate"]):
            d["enddate"] = pd.to_datetime(d["enddate"])

    meta = _meta_cols_in(curr_df)
    keep_cols = list(dict.fromkeys(meta + num_cols))
    curr_df = curr_df[[c for c in keep_cols if c in curr_df.columns]].copy().sort_values(["secucode", "enddate", "infopubldate"])
    prev_df = prev_df[[c for c in keep_cols if c in prev_df.columns]].copy().sort_values(["secucode", "enddate", "infopubldate"])

    f_yoy = _formula_yoy(num_cols)

    all_results: list[dict] = []

    curr_year = curr_df[curr_df["enddate"].dt.year == year]
    prev_year = prev_df[prev_df["enddate"].dt.year == year - 1]

    for sec in curr_year["secucode"].unique():
        sec_curr = curr_year[curr_year["secucode"] == sec]
        sec_prev = prev_year[prev_year["secucode"] == sec]

        if sec_prev.empty:
            continue

        for suffix in ["03-31", "06-30", "09-30", "12-31"]:
            mm = int(suffix[:2])
            c_recs = sec_curr[sec_curr["enddate"].dt.month == mm].sort_values("infopubldate")
            p_recs = sec_prev[sec_prev["enddate"].dt.month == mm].sort_values("infopubldate")

            if c_recs.empty or p_recs.empty:
                continue

            all_results.extend(
                _compute_pit(
                    {"curr": c_recs, "prev": p_recs},
                    f_yoy, "curr", num_cols,
                )
            )

    if not all_results:
        return pd.DataFrame()

    result = pd.DataFrame(all_results)
    result = result.drop_duplicates(
        subset=["secucode", "enddate", "infopubldate"], keep="last"
    )
    return result.reset_index(drop=True)


def _make_record(
    dataset: str, frequency: str, year: int, data: pd.DataFrame
) -> dict[str, Any]:
    return {"dataset": dataset, "frequency": frequency, "year": year, "data": data}


# ── Transformer 类 ────────────────────────────────────────────────────────

class GildFininfoXTransformer:
    """聚源 IS/CF/BS 衍生数据计算器（PIT 版本）。"""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.datasets_cfg: dict[str, Any] = config.get("datasets", {})
        self.start_year: int = config.get("data_range", {}).get("start_year", 1991)
        self.end_year: int = config.get("data_range", {}).get("end_year", 2026)

    # ── 依赖检查 ─────────────────────────────────────────────────────────

    def check_upstream(self, dataset: str, year: int) -> bool:
        ds_cfg = self.datasets_cfg[dataset]
        transform = ds_cfg["transform"]

        path = self._upstream_path(dataset, year)
        if not path.exists() or path.stat().st_size == 0:
            return False

        if transform in ("TTM_from_MRQ", "YOY"):
            prev_path = self._upstream_path(dataset, year - 1)
            if not prev_path.exists():
                return False

        return True

    def check_all_upstream(self) -> None:
        for dep in self.config.get("dependencies", []):
            for cache_path_str in dep.get("cache_paths", []):
                cache_path = ROOT / cache_path_str
                parquets = list(cache_path.rglob("*.parquet")) if cache_path.exists() else []
                if not parquets:
                    raise RuntimeError(
                        f"上游依赖缺失: {dep['source']} {dep['datasets']} "
                        f"({cache_path})，请先运行 gild 数据导入"
                    )

    # ── 年份规划 ─────────────────────────────────────────────────────────

    def plan_years(
        self,
        dataset: str,
        force: bool = False,
        years_filter: list[int] | None = None,
    ) -> list[int]:
        ds_cfg = self.datasets_cfg[dataset]
        transform = ds_cfg["transform"]

        start = self.start_year
        if transform in ("TTM_from_MRQ", "YOY"):
            start = self.start_year + 1

        all_years = range(start, self.end_year + 1)

        if years_filter:
            return sorted(y for y in years_filter if start <= y <= self.end_year)
        if force:
            return list(all_years)

        to_process = []
        for year in all_years:
            output_path = self._output_path(dataset, year)
            if not output_path.exists():
                to_process.append(year)
            elif self._upstream_is_newer(dataset, year, output_path):
                to_process.append(year)
        return to_process

    # ── 变换执行 ─────────────────────────────────────────────────────────

    _TRANSFORM_MAP = {
        "Q_from_MRQ": "_run_q",
        "TTM_from_MRQ": "_run_ttm",
        "H_from_MRQ": "_run_h",
        "YOY": "_run_yoy",
    }

    def transform(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        transform_name = ds_cfg["transform"]

        method_name = self._TRANSFORM_MAP.get(transform_name)
        if method_name is None:
            raise ValueError(f"未知变换类型: {transform_name}")

        return getattr(self, method_name)(dataset, year)

    # ── Q_from_MRQ ───────────────────────────────────────────────────────

    def _run_q(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        mrq_path = self._upstream_path(dataset, year)

        if not mrq_path.exists():
            logger.warning(f"MRQ 文件不存在，跳过 {dataset}/{year}: {mrq_path}")
            return []

        mrq = pd.read_parquet(mrq_path)
        if mrq.empty:
            return []

        result = _compute_q_from_mrq(mrq, stmt)
        if result.empty:
            return []

        return [_make_record(dataset, ds_cfg["output_frequency"], year, result)]

    # ── TTM_from_MRQ ─────────────────────────────────────────────────────

    def _run_ttm(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        mrq_curr_path = self._upstream_path(dataset, year)
        mrq_prev_path = self._upstream_path(dataset, year - 1)

        if not mrq_curr_path.exists():
            logger.warning(f"MRQ 文件不存在，跳过 {dataset}/{year}: {mrq_curr_path}")
            return []

        mrq_curr = pd.read_parquet(mrq_curr_path)
        mrq_prev = pd.read_parquet(mrq_prev_path) if mrq_prev_path.exists() else pd.DataFrame()

        if mrq_curr.empty:
            return []

        result = _compute_ttm_from_mrq(mrq_curr, mrq_prev, year, stmt)
        if result.empty:
            return []

        return [_make_record(dataset, ds_cfg["output_frequency"], year, result)]

    # ── H_from_MRQ ───────────────────────────────────────────────────────

    def _run_h(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        mrq_path = self._upstream_path(dataset, year)

        if not mrq_path.exists():
            logger.warning(f"MRQ 文件不存在，跳过 {dataset}/{year}: {mrq_path}")
            return []

        mrq = pd.read_parquet(mrq_path)
        if mrq.empty:
            return []

        result = _compute_h_from_mrq(mrq, stmt)
        if result.empty:
            return []

        return [_make_record(dataset, ds_cfg["output_frequency"], year, result)]

    # ── YOY ──────────────────────────────────────────────────────────────

    def _run_yoy(self, dataset: str, year: int) -> list[dict[str, Any]]:
        ds_cfg = self.datasets_cfg[dataset]
        curr_path = self._upstream_path(dataset, year)
        prev_path = self._upstream_path(dataset, year - 1)

        if not curr_path.exists():
            logger.warning(f"输入文件不存在，跳过 {dataset}/{year}: {curr_path}")
            return []
        if not prev_path.exists():
            logger.warning(f"前一年文件不存在，跳过 {dataset}/{year}: {prev_path}")
            return []

        curr = pd.read_parquet(curr_path)
        prev = pd.read_parquet(prev_path)

        # MRQ_YOY 的输入是原始 MRQ 数据，需要过滤非标报告期
        if ds_cfg["input_frequency"] == "MRQ":
            curr = _filter_periods(curr)
            prev = _filter_periods(prev)

        if curr.empty:
            return []

        result = _compute_yoy(curr, prev, year)
        if result.empty:
            return []

        return [_make_record(dataset, ds_cfg["output_frequency"], year, result)]

    # ── 路径工具 ─────────────────────────────────────────────────────────

    def _upstream_path(self, dataset: str, year: int) -> Path:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        freq = ds_cfg["input_frequency"]
        return CACHE_ROOT / stmt / freq / f"{year}.parquet"

    def _output_path(self, dataset: str, year: int) -> Path:
        ds_cfg = self.datasets_cfg[dataset]
        stmt = ds_cfg["statement"]
        out_freq = ds_cfg["output_frequency"]
        return CACHE_ROOT / stmt / out_freq / f"{year}.parquet"

    def _upstream_is_newer(self, dataset: str, year: int, output_path: Path) -> bool:
        out_mtime = output_path.stat().st_mtime
        upstream = self._upstream_path(dataset, year)
        if upstream.exists() and upstream.stat().st_mtime > out_mtime:
            return True

        ds_cfg = self.datasets_cfg[dataset]
        transform = ds_cfg["transform"]
        if transform in ("TTM_from_MRQ", "YOY"):
            prev = self._upstream_path(dataset, year - 1)
            if prev.exists() and prev.stat().st_mtime > out_mtime:
                return True
        return False
