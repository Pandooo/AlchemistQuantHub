#!/usr/bin/env python3
"""派生数据随机样本溯源验证 (Sample Provenance Verification, SPV).

当前 dq 框架 (a-f) 检查日历/趋势/重复/静默等"数据形状", 但**无法发现派生管道
(fininfo_x Q/TTM/YOY, fininfo_wind, barra_cne6 等) 的计算 bug**: 若 transformer
代码有错 (如 schema 漂移、索引错位、除零), 产出的 derived parquet 在形状层面仍
合规, 只有数值层面才会暴露。

## 算法

1. 从目标 `derived` parquet 随机抽 N 个 (asset, date, column) 三元组
2. 根据 formula spec 查找上游 (`upstream_parquets`) 并独立重算
3. 对比 `derived_value` vs `recomputed_value`:
   - 数值列: |a - b| < abs_eps 或 |a-b|/|max(a,b)| < rel_eps
   - NaN/NaN 算匹配, NaN/num 算不匹配
4. 输出报告: 样本详情 + PASS/WARN/FAIL

## Formula Registry

用 Python 函数表达公式, 而非 YAML 字符串 — 更灵活, 支持多上游和 PIT 逻辑.
每个 formula 注册为 `(dataset_key → recompute_fn(asset, date, col, infopubldate) → value)`.

## 用法

```bash
.venv/bin/python3 agent/skills/data/dq/scripts/provenance_check.py \\
    --dataset gild_fininfo_is_ttm \\
    --year 2024 \\
    --n-samples 10

.venv/bin/python3 agent/skills/data/dq/scripts/provenance_check.py \\
    --all-fininfo-x  # 批量跑 fininfo_x 15 个口径
```
"""
from __future__ import annotations

import argparse
import random
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(PROJECT_ROOT))
from data.pipeline.base.cache_path import DQ_REPORTS_DIR, GILD_CACHE

FININFO = GILD_CACHE / "cn_eq_stock_fininfo"
REPORTS_DIR = DQ_REPORTS_DIR / "provenance"  # logs/dq_reports/provenance/ (不落 .data)


# =============================================================================
# Formula Registry — 每个 (派生 dataset) 对应一个 recompute 函数
# =============================================================================

@dataclass
class SampleResult:
    secu_code: str
    end_date: pd.Timestamp
    infopubldate: pd.Timestamp
    col: str
    derived_value: float
    recomputed_value: float | str   # 可能是 "UPSTREAM_MISSING" 等标记
    status: str                     # PASS / FAIL / SKIP
    note: str = ""


def _pick_latest_le(df: pd.DataFrame, pub: pd.Timestamp) -> pd.Series | None:
    """返回 df 中 infopubldate <= pub 的最后一行 (PIT 最新可见版本)."""
    if df.empty:
        return None
    df = df.sort_values("infopubldate")
    mask = df["infopubldate"] <= pub
    if not mask.any():
        return None
    return df[mask].iloc[-1]


def _load_mrq(stmt: str, year: int) -> pd.DataFrame:
    """加载 fininfo/{stmt}/MRQ/{year}.parquet. 空年返回空 DF."""
    pq = FININFO / stmt / "MRQ" / f"{year}.parquet"
    if not pq.exists():
        return pd.DataFrame()
    df = pd.read_parquet(pq)
    df["enddate"] = pd.to_datetime(df["enddate"])
    df["infopubldate"] = pd.to_datetime(df["infopubldate"])
    return df


def _load_derived(stmt: str, cal: str, year: int) -> pd.DataFrame:
    """加载 fininfo/{stmt}/{cal}/{year}.parquet."""
    pq = FININFO / stmt / cal / f"{year}.parquet"
    if not pq.exists():
        return pd.DataFrame()
    df = pd.read_parquet(pq)
    df["enddate"] = pd.to_datetime(df["enddate"])
    df["infopubldate"] = pd.to_datetime(df["infopubldate"])
    return df


# ── fininfo_x Q: Q1 = MRQ(3); Q2-Q4 = MRQ(D) - MRQ(D-1Q) ─────────────────────

def recompute_q(stmt: str, secu_code: str, end_date: pd.Timestamp,
                col: str, infopubldate: pd.Timestamp) -> float | str:
    """重算 Q(D,y)[col]. D=3 直接取 MRQ(3), D=6/9/12 则 MRQ(D) - MRQ(D-3)."""
    year = end_date.year
    month = end_date.month
    mrq = _load_mrq(stmt, year)
    if mrq.empty:
        return "UPSTREAM_MISSING"
    curr = mrq[(mrq["secucode"] == secu_code) &
               (mrq["enddate"] == end_date)]
    curr_row = _pick_latest_le(curr, infopubldate)
    if curr_row is None or col not in curr_row.index:
        return "UPSTREAM_MISSING"

    if month == 3:
        return float(curr_row[col]) if pd.notna(curr_row[col]) else np.nan

    # Q2/Q3/Q4: 差分
    PREV_MONTH = {6: 3, 9: 6, 12: 9}
    prev_month = PREV_MONTH[month]
    prev_enddate = pd.Timestamp(year, prev_month,
                                30 if prev_month == 6 else (30 if prev_month == 9 else 31))
    prev = mrq[(mrq["secucode"] == secu_code) &
               (mrq["enddate"] == prev_enddate)]
    prev_row = _pick_latest_le(prev, infopubldate)
    if prev_row is None:
        return "PREV_MRQ_MISSING"
    c = float(curr_row[col]) if pd.notna(curr_row[col]) else np.nan
    p = float(prev_row[col]) if pd.notna(prev_row[col]) else np.nan
    return c - p


# ── fininfo_x TTM: TTM(D) = MRQ(D,y) + MRQ(12,y-1) - MRQ(D,y-1); TTM(12)=MRQ(12) ──

def recompute_ttm(stmt: str, secu_code: str, end_date: pd.Timestamp,
                  col: str, infopubldate: pd.Timestamp) -> float | str:
    year = end_date.year
    month = end_date.month
    mrq_curr_year = _load_mrq(stmt, year)
    if mrq_curr_year.empty:
        return "UPSTREAM_MISSING"
    curr = mrq_curr_year[(mrq_curr_year["secucode"] == secu_code) &
                          (mrq_curr_year["enddate"] == end_date)]
    curr_row = _pick_latest_le(curr, infopubldate)
    if curr_row is None or col not in curr_row.index:
        return "UPSTREAM_MISSING"
    c = float(curr_row[col]) if pd.notna(curr_row[col]) else np.nan

    if month == 12:
        return c  # TTM(12) = MRQ(12)

    # TTM(D<12) = MRQ(D,y) + MRQ(12,y-1) - MRQ(D,y-1)
    mrq_prev_year = _load_mrq(stmt, year - 1)
    if mrq_prev_year.empty:
        return "PREV_YEAR_MISSING"
    annual_prev_enddate = pd.Timestamp(year - 1, 12, 31)
    same_prev_enddate = end_date.replace(year=year - 1)

    annual_prev = mrq_prev_year[(mrq_prev_year["secucode"] == secu_code) &
                                 (mrq_prev_year["enddate"] == annual_prev_enddate)]
    same_prev = mrq_prev_year[(mrq_prev_year["secucode"] == secu_code) &
                               (mrq_prev_year["enddate"] == same_prev_enddate)]
    ap_row = _pick_latest_le(annual_prev, infopubldate)
    sp_row = _pick_latest_le(same_prev, infopubldate)
    if ap_row is None or sp_row is None:
        return "PREV_MRQ_MISSING"
    a = float(ap_row[col]) if pd.notna(ap_row[col]) else np.nan
    s = float(sp_row[col]) if pd.notna(sp_row[col]) else np.nan
    return c + a - s


# ── fininfo_x MRQ_YOY: YOY = (MRQ(D,y) - MRQ(D,y-1)) / |MRQ(D,y-1)| ──────────

def recompute_mrq_yoy(stmt: str, secu_code: str, end_date: pd.Timestamp,
                      col: str, infopubldate: pd.Timestamp) -> float | str:
    year = end_date.year
    mrq_curr = _load_mrq(stmt, year)
    mrq_prev = _load_mrq(stmt, year - 1)
    if mrq_curr.empty or mrq_prev.empty:
        return "UPSTREAM_MISSING"

    curr = mrq_curr[(mrq_curr["secucode"] == secu_code) &
                    (mrq_curr["enddate"] == end_date)]
    prev_enddate = end_date.replace(year=year - 1)
    prev = mrq_prev[(mrq_prev["secucode"] == secu_code) &
                    (mrq_prev["enddate"] == prev_enddate)]

    c_row = _pick_latest_le(curr, infopubldate)
    p_row = _pick_latest_le(prev, infopubldate)
    if c_row is None or p_row is None:
        return "UPSTREAM_MISSING"

    c = float(c_row[col]) if pd.notna(c_row[col]) else np.nan
    p = float(p_row[col]) if pd.notna(p_row[col]) else np.nan
    if np.isnan(c) or np.isnan(p) or p == 0:
        return np.nan
    return (c - p) / abs(p)


# ── fininfo_x Q_YOY: (Q(D,y) - Q(D,y-1)) / |Q(D,y-1)| ────────────────────────
# 需要递归调用 recompute_q (Q 本身也是派生的)

def recompute_q_yoy(stmt: str, secu_code: str, end_date: pd.Timestamp,
                    col: str, infopubldate: pd.Timestamp) -> float | str:
    prev_enddate = end_date.replace(year=end_date.year - 1)
    q_curr = recompute_q(stmt, secu_code, end_date, col, infopubldate)
    q_prev = recompute_q(stmt, secu_code, prev_enddate, col, infopubldate)
    if isinstance(q_curr, str) or isinstance(q_prev, str):
        return f"Q_PARENT_FAIL ({q_curr}|{q_prev})"
    if np.isnan(q_curr) or np.isnan(q_prev) or q_prev == 0:
        return np.nan
    return (q_curr - q_prev) / abs(q_prev)


def recompute_ttm_yoy(stmt: str, secu_code: str, end_date: pd.Timestamp,
                      col: str, infopubldate: pd.Timestamp) -> float | str:
    prev_enddate = end_date.replace(year=end_date.year - 1)
    t_curr = recompute_ttm(stmt, secu_code, end_date, col, infopubldate)
    t_prev = recompute_ttm(stmt, secu_code, prev_enddate, col, infopubldate)
    if isinstance(t_curr, str) or isinstance(t_prev, str):
        return f"TTM_PARENT_FAIL ({t_curr}|{t_prev})"
    if np.isnan(t_curr) or np.isnan(t_prev) or t_prev == 0:
        return np.nan
    return (t_curr - t_prev) / abs(t_prev)


# Registry — 派生 dataset → (stmt, cal, recompute_fn)
FORMULA_REGISTRY = {
    "gild_fininfo_is_q":        ("is", "Q",        recompute_q),
    "gild_fininfo_is_ttm":      ("is", "TTM",      recompute_ttm),
    "gild_fininfo_is_mrq_yoy":  ("is", "MRQ_YOY",  recompute_mrq_yoy),
    "gild_fininfo_is_q_yoy":    ("is", "Q_YOY",    recompute_q_yoy),
    "gild_fininfo_is_ttm_yoy":  ("is", "TTM_YOY",  recompute_ttm_yoy),
    "gild_fininfo_cf_q":        ("cf", "Q",        recompute_q),
    "gild_fininfo_cf_ttm":      ("cf", "TTM",      recompute_ttm),
    "gild_fininfo_cf_mrq_yoy":  ("cf", "MRQ_YOY",  recompute_mrq_yoy),
    "gild_fininfo_cf_q_yoy":    ("cf", "Q_YOY",    recompute_q_yoy),
    "gild_fininfo_cf_ttm_yoy":  ("cf", "TTM_YOY",  recompute_ttm_yoy),
    "gild_fininfo_bs_mrq_yoy":  ("bs", "MRQ_YOY",  recompute_mrq_yoy),
    # H/H_YOY 逻辑类似 Q, 这里暂先不实现 (用户可按需扩展)
}


# =============================================================================
# 核心: 样本抽取 + 比对
# =============================================================================

def _compare(derived: float, recomputed: float | str,
             abs_eps: float = 1e-4, rel_eps: float = 1e-4) -> tuple[str, str]:
    """比较 derived vs recomputed, 返回 (status, note)."""
    if isinstance(recomputed, str):
        return ("SKIP", recomputed)
    # 双 NaN 算一致
    if np.isnan(derived) and np.isnan(recomputed):
        return ("PASS", "both NaN")
    # 一边 NaN 另一边不是
    if np.isnan(derived) != np.isnan(recomputed):
        return ("FAIL", f"derived={derived}, recomputed={recomputed}")
    # 数值对比 (绝对 + 相对)
    diff = abs(derived - recomputed)
    denom = max(abs(derived), abs(recomputed), 1.0)
    if diff < abs_eps or diff / denom < rel_eps:
        return ("PASS", f"diff={diff:.2e}")
    return ("FAIL", f"diff={diff:.4g} (rel={diff/denom:.2%})")


def verify_dataset(dataset_key: str, year: int,
                   n_samples: int = 10, seed: int = 42,
                   value_col_prefer: list[str] | None = None) -> list[SampleResult]:
    """抽 N 个样本独立重算 + 比对, 返回结果列表."""
    if dataset_key not in FORMULA_REGISTRY:
        raise ValueError(f"未注册: {dataset_key}. 可选: {list(FORMULA_REGISTRY.keys())}")
    stmt, cal, recompute_fn = FORMULA_REGISTRY[dataset_key]

    derived = _load_derived(stmt, cal, year)
    if derived.empty:
        return []

    # 数值列候选 (排除元数据 + code 字段)
    # code 字段: 聚源里的枚举类型 (如 enterprisetype=99=一般), transformer 会 passthrough
    # 不参与 Q/TTM/YOY 运算, 对其做 recompute 会 false-positive FAIL
    META = {"id", "companycode", "secucode", "secumarket", "enddate", "infopubldate",
            "infosource", "infosourcecode", "bulletintype", "ifmerged", "ifadjusted",
            "accountingstandards", "ifcomplete", "xgrq", "jsid", "inserttime", "updatetime",
            "exchange",
            # code 枚举字段 (不做衍生计算)
            "enterprisetype", "finrepformat", "periodmark", "ifforecast", "currencycode",
            "currencyunit", "reportperiod", "infosrc", "accountingfirm", "auditopinion",
            "standard"}
    numeric_cols = [c for c in derived.columns
                    if c not in META and pd.api.types.is_numeric_dtype(derived[c])]
    if value_col_prefer:
        numeric_cols = [c for c in value_col_prefer if c in numeric_cols] or numeric_cols

    # 只在有效 (非全 NaN) 的列中抽样, 避免 SKIP 主导
    valid_cols = [c for c in numeric_cols if derived[c].notna().any()]
    if not valid_cols:
        return []

    rng = random.Random(seed)
    results: list[SampleResult] = []
    attempts = 0
    # 随机抽样直到达 n_samples 或尝试 3*n 次
    while len(results) < n_samples and attempts < 3 * n_samples:
        attempts += 1
        row = derived.sample(1, random_state=rng.randrange(1 << 30)).iloc[0]
        col = rng.choice(valid_cols)
        derived_val = row[col]
        if pd.isna(derived_val):
            continue  # 跳过 NaN 样本 (NaN vs NaN 的 PASS 不增加信心)
        recomputed = recompute_fn(stmt, row["secucode"], row["enddate"], col, row["infopubldate"])
        status, note = _compare(float(derived_val), recomputed)
        results.append(SampleResult(
            secu_code=row["secucode"], end_date=row["enddate"],
            infopubldate=row["infopubldate"], col=col,
            derived_value=float(derived_val),
            recomputed_value=recomputed, status=status, note=note,
        ))
    return results


def print_report(dataset_key: str, year: int, results: list[SampleResult]):
    pass_n = sum(1 for r in results if r.status == "PASS")
    fail_n = sum(1 for r in results if r.status == "FAIL")
    skip_n = sum(1 for r in results if r.status == "SKIP")
    print(f"\n### {dataset_key} / year={year}")
    print(f"**结果**: ✅ PASS={pass_n} / ❌ FAIL={fail_n} / ⚪ SKIP={skip_n} (共 {len(results)})")
    print()
    print("| secu_code | end_date | col | derived | recomputed | status | note |")
    print("|-----------|----------|-----|---------|------------|--------|------|")
    for r in results:
        icon = {"PASS": "✅", "FAIL": "❌", "SKIP": "⚪"}.get(r.status, "?")
        rc = r.recomputed_value
        rc_str = f"{rc:.4g}" if isinstance(rc, (int, float)) and not (isinstance(rc, float) and np.isnan(rc)) else str(rc)
        print(f"| {r.secu_code} | {r.end_date.strftime('%Y-%m-%d')} | {r.col} | "
              f"{r.derived_value:.4g} | {rc_str} | {icon} {r.status} | {r.note} |")


def main():
    ap = argparse.ArgumentParser(description="派生数据随机样本溯源验证")
    ap.add_argument("--dataset", choices=list(FORMULA_REGISTRY.keys()),
                    help="指定单个 dataset 验证")
    ap.add_argument("--year", type=int, default=2024)
    ap.add_argument("--n-samples", "-n", type=int, default=10)
    ap.add_argument("--all-fininfo-x", action="store_true", help="批量跑 fininfo_x 全部 11 个已注册口径")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save-report", action="store_true", help="落盘到 logs/dq_reports/provenance/")
    args = ap.parse_args()

    targets = [args.dataset] if args.dataset else (
        list(FORMULA_REGISTRY.keys()) if args.all_fininfo_x else [])
    if not targets:
        ap.error("需指定 --dataset 或 --all-fininfo-x")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_lines = [f"# 派生数据溯源验证报告\n\n生成: {datetime.now().isoformat()}\n"]
    report_lines.append(f"配置: year={args.year}, n_samples={args.n_samples}, seed={args.seed}\n")

    total_pass = total_fail = total_skip = 0
    for ds in targets:
        results = verify_dataset(ds, args.year, args.n_samples, args.seed)
        if not results:
            print(f"\n### {ds} / year={args.year}\n无可抽样的数据 (目录可能空或全 NaN)")
            continue
        # capture
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_report(ds, args.year, results)
        report_lines.append(buf.getvalue())
        print(buf.getvalue())
        total_pass += sum(1 for r in results if r.status == "PASS")
        total_fail += sum(1 for r in results if r.status == "FAIL")
        total_skip += sum(1 for r in results if r.status == "SKIP")

    summary = (f"\n## 总览\n\n✅ PASS={total_pass} / ❌ FAIL={total_fail} / ⚪ SKIP={total_skip}\n"
               f"\n{'✅ 全部通过' if total_fail == 0 else f'⚠️ 存在 {total_fail} 项计算差异, 需排查 transformer 代码'}\n")
    print(summary)
    report_lines.append(summary)

    if args.save_report:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        name = args.dataset if args.dataset else "fininfo_x_all"
        report_path = REPORTS_DIR / f"provenance_{name}_{args.year}_{ts}.md"
        report_path.write_text("\n".join(report_lines))
        print(f"报告: {report_path}")


if __name__ == "__main__":
    main()
