"""DQReport + check (matrix 数据质量检查)。

检查项:
1. 形状 (shape)
2. 覆盖率 = 1 - 缺失率
3. 索引单调性 (date index 必须升序)
4. 索引唯一性 (无重复 date / 无重复 (date, datetime) 等)
5. 数值异常: NaN / Inf / 全零列 / 全 NaN 行 / 异常大数 (z-score > 6)
6. 可用日期范围 (first / last)
7. dtype 一致性 (OTV 应为 float32/float64)
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

# Python 3.10 兼容: datetime.UTC 是 3.11+ 别名, 远端 GPU Pod 仍是 3.10。
UTC = timezone.utc
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

CheckMode = Literal["full", "incremental"]


@dataclass
class DQIssue:
    severity: str  # 'info' / 'warning' / 'error'
    code: str  # 短码 (e.g., 'shape_empty', 'index_not_monotonic')
    message: str


@dataclass
class DQReport:
    matrix_name: str
    mode: CheckMode = "full"
    shape: tuple[int, int] = (0, 0)
    coverage: float = 0.0
    nan_count: int = 0
    inf_count: int = 0
    zero_columns: list[str] = field(default_factory=list)
    all_nan_rows: int = 0
    duplicate_index_rows: int = 0
    first_index: str | None = None
    last_index: str | None = None
    index_monotonic: bool = False
    is_multiindex: bool = False
    dtype_unique: bool = False
    dtypes_summary: dict[str, int] = field(default_factory=dict)  # dtype name → 列数
    abnormal_value_columns: list[str] = field(default_factory=list)
    issues: list[DQIssue] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat() + "Z")
    passed: bool = True  # 无 error 级 issue 即通过

    def to_dict(self) -> dict:
        d = asdict(self)
        d["shape"] = list(self.shape)
        d["issues"] = [asdict(i) for i in self.issues]
        return d


def _load_matrix(matrix_root: str | Path, matrix_name: str) -> pd.DataFrame:
    """目录式单日存储优先, 迁移窗口旧单文件 fallback。"""
    from quant_core.matrix import store

    matrix_dir = store.matrix_dir(matrix_root, matrix_name)
    if store.exists(matrix_dir):
        return store.read_all(matrix_dir)
    legacy = Path(matrix_root) / f"{matrix_name}.parquet"
    if legacy.exists():
        return pd.read_parquet(legacy)
    raise FileNotFoundError(f"matrix 不存在: {matrix_dir}")


def _add_issue(report: DQReport, severity: str, code: str, message: str) -> None:
    report.issues.append(DQIssue(severity=severity, code=code, message=message))
    if severity == "error":
        report.passed = False


def full_check(matrix_name: str, matrix_root: str | Path = ".data/matrix") -> DQReport:
    """完整 dq 扫描 (全量 matrix)。"""
    report = DQReport(matrix_name=matrix_name, mode="full")
    try:
        df = _load_matrix(matrix_root, matrix_name)
    except FileNotFoundError as exc:
        _add_issue(report, "error", "missing", str(exc))
        return report
    except Exception as exc:  # noqa: BLE001
        _add_issue(report, "error", "read_failed", f"matrix 读取失败: {exc}")
        return report

    report.shape = tuple(df.shape)
    report.is_multiindex = isinstance(df.index, pd.MultiIndex) or isinstance(df.columns, pd.MultiIndex)

    if df.shape == (0, 0):
        _add_issue(report, "error", "shape_empty", "matrix 为空")
        return report

    # 覆盖率 / NaN / Inf — 仅对数值列做
    numeric_df = df.select_dtypes(include=[np.number])
    total = numeric_df.size if numeric_df.size else df.size
    if total > 0:
        nan_count = int(df.isna().sum().sum())
        report.nan_count = nan_count
        report.coverage = float(1.0 - nan_count / max(total, 1))
        if numeric_df.size:
            # pandas nullable Int*/UInt*/Float* 混排时 to_numpy() 会返回
            # object，np.isfinite 无法处理。显式投影到 float64，并只用
            # isinf 统计，NaN/NA 继续由 coverage 单独负责。
            numeric_values = numeric_df.to_numpy(
                dtype=np.float64,
                na_value=np.nan,
            )
            report.inf_count = int(np.isinf(numeric_values).sum())
        if report.coverage < 0.5:
            _add_issue(report, "warning", "low_coverage", f"覆盖率 {report.coverage:.2%} < 50%")
        if report.inf_count > 0:
            _add_issue(report, "error", "inf_present", f"含 {report.inf_count} 个 inf")

    # 全零列 / 全 NaN 行
    if numeric_df.size:
        zero_cols = numeric_df.columns[(numeric_df == 0).all(axis=0)].tolist()
        report.zero_columns = [str(c) for c in zero_cols][:20]
        if zero_cols:
            _add_issue(report, "warning", "zero_columns", f"全零列 {len(zero_cols)} 个")
    all_nan_rows = int(df.isna().all(axis=1).sum())
    report.all_nan_rows = all_nan_rows
    if all_nan_rows > 0:
        _add_issue(report, "warning", "all_nan_rows", f"全 NaN 行 {all_nan_rows} 行")

    # 索引
    if df.shape[0] > 0:
        first_idx = df.index[0]
        last_idx = df.index[-1]
        report.first_index = str(first_idx)
        report.last_index = str(last_idx)
        try:
            report.index_monotonic = bool(df.index.is_monotonic_increasing)
            if not report.index_monotonic:
                _add_issue(report, "warning", "index_not_monotonic", "index 非单调递增")
        except TypeError:
            report.index_monotonic = False

    # 重复索引
    duplicate_count = int(df.index.duplicated().sum())
    report.duplicate_index_rows = duplicate_count
    if duplicate_count > 0:
        _add_issue(report, "error", "duplicate_index", f"重复 index 行 {duplicate_count}")

    # dtype 统计
    dtype_counts: dict[str, int] = {}
    for d in df.dtypes:
        dtype_counts[str(d)] = dtype_counts.get(str(d), 0) + 1
    report.dtypes_summary = dtype_counts
    report.dtype_unique = len(dtype_counts) == 1
    if not report.dtype_unique and len(dtype_counts) > 3:
        _add_issue(report, "warning", "mixed_dtypes", f"列 dtype 混杂: {dtype_counts}")

    # 异常值: 数值列均值 ± 6σ
    if numeric_df.size:
        finite_numeric = numeric_df.astype("float64").replace(
            [np.inf, -np.inf],
            np.nan,
        )
        means = finite_numeric.mean(skipna=True)
        stds = finite_numeric.std(ddof=1, skipna=True).replace(0, np.nan)
        z_scores = (finite_numeric.sub(means, axis=1)).div(stds, axis=1)
        outlier_cols = []
        for col in numeric_df.columns:
            col_z = z_scores[col].abs()
            if (col_z > 6).any():
                outlier_cols.append(str(col))
            if len(outlier_cols) >= 20:
                break
        report.abnormal_value_columns = outlier_cols
        if outlier_cols:
            _add_issue(
                report,
                "info",
                "extreme_outliers",
                f"{len(outlier_cols)} 列含 |z| > 6 异常 (前 20: {outlier_cols[:5]}...)",
            )

    return report


def incremental_check(
    matrix_name: str,
    matrix_root: str | Path = ".data/matrix",
    *,
    last_report_path: str | Path | None = None,
) -> DQReport:
    """增量 dq: 仅检查新增日期范围 (last_report.last_index 之后)。

    M1.5a 简化: 若有 last_report, 取 last_report.last_index 之后的 slice 跑 full_check;
    否则等价 full_check。完整增量逻辑 M2 接入实际增量元数据后细化。
    """
    if last_report_path is None or not Path(last_report_path).exists():
        report = full_check(matrix_name, matrix_root)
        report.mode = "incremental"
        return report
    try:
        prev = json.loads(Path(last_report_path).read_text(encoding="utf-8"))
        prev_last = prev.get("last_index")
    except Exception:
        prev_last = None
    report = DQReport(matrix_name=matrix_name, mode="incremental")
    try:
        df = _load_matrix(matrix_root, matrix_name)
    except FileNotFoundError as exc:
        _add_issue(report, "error", "missing", str(exc))
        return report
    if prev_last is not None and df.shape[0] > 0:
        try:
            df = df.loc[df.index > prev_last]
        except TypeError:
            pass
    if df.shape[0] == 0:
        _add_issue(report, "info", "no_new_data", "无新增数据")
        report.shape = tuple(df.shape)
        return report
    # 用全量逻辑跑 slice (临时落 parquet 也太重, 直接复制 full_check 逻辑核心)
    # 简化: 临时改 matrix_root 不可行; 这里直接对 slice 计算关键指标
    report.shape = tuple(df.shape)
    report.coverage = float(1.0 - df.isna().sum().sum() / max(df.size, 1))
    report.first_index = str(df.index[0])
    report.last_index = str(df.index[-1])
    report.index_monotonic = bool(df.index.is_monotonic_increasing)
    report.duplicate_index_rows = int(df.index.duplicated().sum())
    if report.duplicate_index_rows:
        _add_issue(report, "error", "duplicate_index", f"增量段重复 index {report.duplicate_index_rows}")
    if report.coverage < 0.5:
        _add_issue(report, "warning", "low_coverage", f"增量段覆盖率 {report.coverage:.2%}")
    return report


def check(
    matrix_name: str,
    mode: CheckMode = "full",
    matrix_root: str | Path = ".data/matrix",
    **kwargs,
) -> DQReport:
    if mode == "full":
        return full_check(matrix_name, matrix_root)
    if mode == "incremental":
        return incremental_check(matrix_name, matrix_root, **kwargs)
    raise ValueError(f"未知 mode: {mode!r}")


def write_report(report: DQReport, root: str | Path = "logs/dq_reports/dq") -> Path:
    """落地 DQReport 到 logs/dq_reports/dq/<matrix>__<yyyy-mm-dd>.json (不落 .data, 避免污染数据源)"""
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    date_part = report.timestamp[:10]
    out = root_path / f"{report.matrix_name}__{date_part}.json"
    out.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return out
