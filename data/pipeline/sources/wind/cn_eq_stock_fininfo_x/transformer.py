"""
wind_cn_eq_stock_fininfo_x Transformer — 向量化版本

从 Wind 已落库的 MRQ (statement_type=408001000, 合并本期) 数据计算衍生频率。
Wind 数据每个 (wind_code, report_period) 仅一条记录，无需 PIT 事件驱动引擎，
使用 pandas 向量化操作直接计算。

  基础衍生:
    Q_from_MRQ    : MRQ 累计 → 单季度差分（仅 flow_ytd 列）
    TTM_from_MRQ  : 直接从 MRQ 计算 TTM（仅 flow_ytd 列）
    H_from_MRQ    : MRQ → 半年度（仅 flow_semi + balance_semi 列）

  同比衍生:
    YOY           : 通用同比 = (curr - prev) / |prev|

输出主键: (wind_code, report_period)

字段分流依据 field_types.yaml 中的累计类型标记:
  flow_ytd     → Q, TTM
  flow_semi    → H (差分)
  balance_semi → H (透传)
  balance      → 不做衍生（直接引用 MRQ）
  exclude      → 不参与任何衍生计算
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

logger = logging.getLogger(__name__)

from common.cache_path import WIND_CACHE

ROOT = Path(__file__).resolve().parents[4]
CACHE_ROOT = WIND_CACHE / "cn_eq_stock_fininfo"

# 元数据列（不参与数值计算）
_META_COLS = frozenset({
    "wind_code", "ann_dt", "report_period", "statement_type", "crncy_code",
    "actual_ann_dt", "comp_type_code", "s_info_compcode", "is_calculation", "memo",
})

# 字段分类配置缓存
_field_types_cache: dict[str, dict[str, str]] | None = None


def _load_field_types() -> dict[str, dict[str, str]]:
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


def _prepare_mrq(df: pd.DataFrame, stmt_type_filter: str = "408001000") -> pd.DataFrame:
    """过滤 statement_type，解析日期，保留标准报告期。"""
    df = df.copy()

    # 过滤报表类型
    if "statement_type" in df.columns:
        df = df[df["statement_type"].astype(str) == stmt_type_filter]

    # 解析日期
    if not pd.api.types.is_datetime64_any_dtype(df["report_period"]):
        df["report_period"] = pd.to_datetime(df["report_period"], format="%Y%m%d")

    # 过滤非标报告期
    df = df[df["report_period"].dt.month.isin([3, 6, 9, 12])]

    # 去重: 同一 (wind_code, report_period) 保留最后一条
    df = df.drop_duplicates(subset=["wind_code", "report_period"], keep="last")

    return df.sort_values(["wind_code", "report_period"]).reset_index(drop=True)


def _meta_cols_in(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if c in _META_COLS or not pd.api.types.is_numeric_dtype(df[c])]


# ── 核心计算函数 ──────────────────────────────────────────────────────────

def _compute_q_from_mrq(mrq: pd.DataFrame, stmt: str) -> pd.DataFrame:
    """向量化单季度差分，仅处理 flow_ytd 列。

    Q1 (0331) = MRQ[Q1]
    Q2 (0630) = MRQ[Q2] - MRQ[Q1]
    Q3 (0930) = MRQ[Q3] - MRQ[Q2]
    Q4 (1231) = MRQ[Q4] - MRQ[Q3]
    """
    df = _prepare_mrq(mrq)
    if df.empty:
        return pd.DataFrame()

    col_groups = _split_cols(df, stmt)
    flow_cols = col_groups["flow_ytd"]
    if not flow_cols:
        return pd.DataFrame()

    meta = _meta_cols_in(df)
    keep_cols = list(dict.fromkeys(meta + flow_cols))
    df = df[[c for c in keep_cols if c in df.columns]].copy()

    df["_year"] = df["report_period"].dt.year
    df["_month"] = df["report_period"].dt.month

    PREV_MONTH = {6: 3, 9: 6, 12: 9}
    parts = []

    # Q1: 直接透传
    parts.append(df[df["_month"] == 3].copy())

    # Q2, Q3, Q4: 差分
    for month, prev_month in PREV_MONTH.items():
        curr = df[df["_month"] == month].copy()
        prev = df[df["_month"] == prev_month][["wind_code", "_year"] + flow_cols].copy()
        prev = prev.rename(columns={c: f"_prev_{c}" for c in flow_cols})

        merged = curr.merge(prev, on=["wind_code", "_year"], how="left")
        for col in flow_cols:
            merged[col] = merged[col] - merged[f"_prev_{col}"]
        merged = merged.drop(columns=[f"_prev_{c}" for c in flow_cols])
        parts.append(merged)

    result = pd.concat(parts, ignore_index=True)
    result = result.drop(columns=["_year", "_month"])
    return result.sort_values(["wind_code", "report_period"]).reset_index(drop=True)


def _compute_ttm_from_mrq(
    mrq_curr: pd.DataFrame,
    mrq_prev: pd.DataFrame,
    year: int,
    stmt: str,
) -> pd.DataFrame:
    """向量化 TTM 计算，仅处理 flow_ytd 列。

    TTM(12-31) = MRQ(12-31)_curr
    TTM(D)     = MRQ(D)_curr + MRQ(12-31)_prev - MRQ(D)_prev
    """
    curr = _prepare_mrq(mrq_curr)
    prev = _prepare_mrq(mrq_prev) if not mrq_prev.empty else pd.DataFrame()

    if curr.empty:
        return pd.DataFrame()

    col_groups = _split_cols(curr, stmt)
    flow_cols = col_groups["flow_ytd"]
    if not flow_cols:
        return pd.DataFrame()

    meta = _meta_cols_in(curr)
    keep_cols = list(dict.fromkeys(meta + flow_cols))
    curr = curr[[c for c in keep_cols if c in curr.columns]].copy()

    # 当年数据
    curr_year = curr[curr["report_period"].dt.year == year].copy()
    if curr_year.empty:
        return pd.DataFrame()

    parts = []

    # 12月: 直接透传
    m12 = curr_year[curr_year["report_period"].dt.month == 12]
    if not m12.empty:
        parts.append(m12.copy())

    # 其他月: TTM = curr + annual_prev - same_prev
    if not prev.empty:
        prev = prev[[c for c in keep_cols if c in prev.columns]].copy()
        prev_year_data = prev[prev["report_period"].dt.year == year - 1]

        annual_prev = prev_year_data[prev_year_data["report_period"].dt.month == 12]
        ap_cols = annual_prev[["wind_code"] + flow_cols].copy()
        ap_cols = ap_cols.rename(columns={c: f"_ap_{c}" for c in flow_cols})

        for month in [3, 6, 9]:
            m_curr = curr_year[curr_year["report_period"].dt.month == month].copy()
            if m_curr.empty:
                continue

            same_prev = prev_year_data[prev_year_data["report_period"].dt.month == month]
            sp_cols = same_prev[["wind_code"] + flow_cols].copy()
            sp_cols = sp_cols.rename(columns={c: f"_sp_{c}" for c in flow_cols})

            if ap_cols.empty or sp_cols.empty:
                # 前年数据不全 → NaN
                for col in flow_cols:
                    m_curr[col] = np.nan
                parts.append(m_curr)
                continue

            merged = m_curr.merge(ap_cols, on="wind_code", how="left")
            merged = merged.merge(sp_cols, on="wind_code", how="left")
            for col in flow_cols:
                merged[col] = merged[col] + merged[f"_ap_{col}"] - merged[f"_sp_{col}"]
            merged = merged.drop(
                columns=[f"_ap_{c}" for c in flow_cols] + [f"_sp_{c}" for c in flow_cols]
            )
            parts.append(merged)
    else:
        # 无前年数据，非12月输出 NaN
        for month in [3, 6, 9]:
            m_curr = curr_year[curr_year["report_period"].dt.month == month].copy()
            if not m_curr.empty:
                for col in flow_cols:
                    m_curr[col] = np.nan
                parts.append(m_curr)

    if not parts:
        return pd.DataFrame()

    result = pd.concat(parts, ignore_index=True)
    return result.sort_values(["wind_code", "report_period"]).reset_index(drop=True)


def _compute_h_from_mrq(mrq: pd.DataFrame, stmt: str) -> pd.DataFrame:
    """向量化半年度频率，处理 flow_semi + balance_semi 列。

    flow_semi:
      H1 (0630) = MRQ[0630] 原值
      H2 (1231) = MRQ[1231] - MRQ[0630]

    balance_semi:
      H1 = MRQ[0630] 透传
      H2 = MRQ[1231] 透传
    """
    df = _prepare_mrq(mrq)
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
    df = df[df["report_period"].dt.month.isin([6, 12])].copy()
    if df.empty:
        return pd.DataFrame()

    df["_year"] = df["report_period"].dt.year

    # H1 (6月): 所有目标列直接透传
    h1 = df[df["report_period"].dt.month == 6].copy()

    # H2 (12月): flow_semi 差分, balance_semi 透传
    h2 = df[df["report_period"].dt.month == 12].copy()

    if not h2.empty and semi_cols:
        h1_for_diff = h1[["wind_code", "_year"] + semi_cols].copy()
        h1_for_diff = h1_for_diff.rename(columns={c: f"_h1_{c}" for c in semi_cols})

        h2 = h2.merge(h1_for_diff, on=["wind_code", "_year"], how="left")
        for col in semi_cols:
            h2[col] = h2[col] - h2[f"_h1_{col}"]
        h2 = h2.drop(columns=[f"_h1_{c}" for c in semi_cols])

    parts = [h1, h2]
    result = pd.concat([p for p in parts if not p.empty], ignore_index=True)
    result = result.drop(columns=["_year"], errors="ignore")
    return result.sort_values(["wind_code", "report_period"]).reset_index(drop=True)


def _compute_yoy(
    curr_df: pd.DataFrame,
    prev_df: pd.DataFrame,
    year: int,
) -> pd.DataFrame:
    """向量化通用同比计算。

    YOY = (curr - prev) / |prev|
    prev = 0 → NaN
    """
    if curr_df.empty or prev_df.empty:
        return pd.DataFrame()

    num_cols = [c for c in curr_df.select_dtypes(include="number").columns if c not in _META_COLS]
    if not num_cols:
        return pd.DataFrame()

    # 确保日期格式
    for d in [curr_df, prev_df]:
        if not pd.api.types.is_datetime64_any_dtype(d["report_period"]):
            d["report_period"] = pd.to_datetime(d["report_period"], format="%Y%m%d")

    curr_year = curr_df[curr_df["report_period"].dt.year == year].copy()
    prev_year = prev_df[prev_df["report_period"].dt.year == year - 1].copy()

    if curr_year.empty or prev_year.empty:
        return pd.DataFrame()

    curr_year["_month"] = curr_year["report_period"].dt.month
    prev_year["_month"] = prev_year["report_period"].dt.month

    # 按月份匹配
    prev_for_merge = prev_year[["wind_code", "_month"] + num_cols].copy()
    prev_for_merge = prev_for_merge.rename(columns={c: f"_prev_{c}" for c in num_cols})

    merged = curr_year.merge(prev_for_merge, on=["wind_code", "_month"], how="inner")

    # 计算 YOY
    for col in num_cols:
        c = merged[col].to_numpy(dtype="float64")
        p = merged[f"_prev_{col}"].to_numpy(dtype="float64")
        abs_p = np.abs(p)
        with np.errstate(divide="ignore", invalid="ignore"):
            yoy = (c - p) / abs_p
        yoy[abs_p == 0] = np.nan
        yoy[np.isnan(c) | np.isnan(p)] = np.nan
        merged[col] = yoy

    merged = merged.drop(columns=[f"_prev_{c}" for c in num_cols] + ["_month"])
    return merged.sort_values(["wind_code", "report_period"]).reset_index(drop=True)


def _make_record(
    dataset: str, frequency: str, year: int, data: pd.DataFrame
) -> dict[str, Any]:
    return {"dataset": dataset, "frequency": frequency, "year": year, "data": data}


# ── Transformer 类 ────────────────────────────────────────────────────────

class WindFininfoXTransformer:
    """Wind IS/CF/BS 衍生数据计算器（向量化版本）。"""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.datasets_cfg: dict[str, Any] = config.get("datasets", {})
        self.start_year: int = config.get("data_range", {}).get("start_year", 1990)
        self.end_year: int = config.get("data_range", {}).get("end_year", 2026)
        self.stmt_type_filter: str = config.get("statement_type_filter", "408001000")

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
                        f"({cache_path})，请先运行 Wind 数据导入"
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

        # MRQ_YOY 输入是原始 MRQ，需要过滤 statement_type 和非标报告期
        if ds_cfg["input_frequency"] == "MRQ":
            curr = _prepare_mrq(curr, self.stmt_type_filter)
            prev = _prepare_mrq(prev, self.stmt_type_filter)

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
