#!/usr/bin/env python3
"""bottleneck_diagnosis.py — 物理因子标准 backtest 产物瓶颈诊断

读取共享 backtest 标准产物 (summary.parquet / group_summary.parquet /
ic_series.parquet / coverage.parquet / factor_quick_check.json 等), 对照 8 维
指标诊断矩阵, 输出结构化瓶颈分析 + 理论驱动的改进方向建议.

8 维指标:
  1. RankIC 均值   (健康 > 0.03, 瓶颈 < 0.02)
  2. ICIR          (健康 > 0.5,  瓶颈 < 0.3)
  3. 单调性        (健康 > 0.6,  瓶颈 < 0.4)
  4. 多空年化      (健康 > 5%,   瓶颈 < 2%)
  5. Alpha 纯度    (健康 > 2.0,  瓶颈 < 1.5) — 需 alpha_purity.py 额外产出
  6. IC 自相关     (健康 > 0.3,  瓶颈 < 0.1)
  7. 覆盖度        (健康 > 70%,  瓶颈 < 50%)
  8. Barra 暴露    (健康 < 0.3,  瓶颈 > 0.5)

用法:
    .venv/bin/python3 agent/skills/factor/physics-improve/scripts/bottleneck_diagnosis.py \\
        factor/research/{user}/{name} \\
        --round r1

退出码: 0=无瓶颈 / 1=路径错 / 2=产物缺失 / 3=有瓶颈
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


@dataclass
class MetricSpec:
    name: str
    key: str  # factor_quick_check.json 中的 key
    healthy_op: str  # ">" or "<"
    healthy_val: float
    bottleneck_op: str
    bottleneck_val: float
    unit: str
    physical_causes: list[str]
    improvement_dims: list[str]


METRICS = [
    MetricSpec(
        name="RankIC 均值", key="avg_window_ic", healthy_op=">", healthy_val=0.03,
        bottleneck_op="<", bottleneck_val=0.02, unit="",
        physical_causes=["信号被噪声淹没", "物理量→金融映射不当", "参数窗口过短"],
        improvement_dims=["参数调优", "变换改进", "数据增强"],
    ),
    MetricSpec(
        name="ICIR", key="annualized_icir", healthy_op=">", healthy_val=0.5,
        bottleneck_op="<", bottleneck_val=0.3, unit="",
        physical_causes=["信号不稳定", "参数过拟合", "模型假设在某些市场状态失效"],
        improvement_dims=["参数调优", "频率调整", "组合改进"],
    ),
    MetricSpec(
        name="单调性", key="monotonicity", healthy_op=">", healthy_val=0.6,
        bottleneck_op="<", bottleneck_val=0.4, unit="",
        physical_causes=["非线性关系", "因子分布偏斜", "极端值主导"],
        improvement_dims=["变换改进", "后处理优化"],
    ),
    MetricSpec(
        name="多空年化", key="long_short_ann_pct", healthy_op=">", healthy_val=5.0,
        bottleneck_op="<", bottleneck_val=2.0, unit="%",
        physical_causes=["信号强度不足", "衰减过快", "交易成本高于信号利润"],
        improvement_dims=["模型升级", "组合改进", "频率调整"],
    ),
    MetricSpec(
        name="Alpha 纯度 (t-stat)", key="alpha_t_stat", healthy_op=">", healthy_val=2.0,
        bottleneck_op="<", bottleneck_val=1.5, unit="",
        physical_causes=["与已知风险因子共线", "信号本质是 Barra 因子变装"],
        improvement_dims=["正交化", "模型升级"],
    ),
    MetricSpec(
        name="IC 自相关", key="ic_autocorr", healthy_op=">", healthy_val=0.3,
        bottleneck_op="<", bottleneck_val=0.1, unit="",
        physical_causes=["信号衰减过快", "特征时间尺度 << 调仓频率"],
        improvement_dims=["频率调整", "组合改进"],
    ),
    MetricSpec(
        name="覆盖度", key="coverage_mean", healthy_op=">", healthy_val=0.70,
        bottleneck_op="<", bottleneck_val=0.50, unit="%",
        physical_causes=["计算条件限制", "数据缺失", "mask 过严"],
        improvement_dims=["数据增强", "后处理优化"],
    ),
    MetricSpec(
        name="最大 Barra 暴露", key="max_barra_exposure", healthy_op="<", healthy_val=0.3,
        bottleneck_op=">", bottleneck_val=0.5, unit="",
        physical_causes=["可能是已知因子变装", "风险溢价而非 Alpha"],
        improvement_dims=["正交化"],
    ),
]

IMPROVEMENT_DIM_DETAIL = {
    "参数调优": "窗口期 / 衰减系数 / 嵌入维度调整",
    "变换改进": "对数 / 排序 / 分位 / Box-Cox 变换",
    "频率调整": "改变调仓频率 / 改用滚动窗口",
    "正交化": "截面 OLS 去 Barra / 去行业",
    "组合改进": "多时间尺度融合 / 信号叠加",
    "模型升级": "从 GBM→Heston / 加跳跃项 / 升级物理模型",
    "数据增强": "加入 OHLCV 更多字段 / 高频特征",
    "后处理优化": "调整 winsorize/neutralize/standardize 管道",
}


def load_quick_check(round_dir: Path, factor_code: str) -> dict | None:
    """加载 factor_quick_check.json."""
    qc = round_dir / "factors" / factor_code / "factor_quick_check.json"
    if not qc.exists():
        return None
    return json.loads(qc.read_text(encoding="utf-8"))


def _load_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _load_parquet(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except Exception:
        return None


def load_standard_artifacts(round_dir: Path, factor_code: str) -> dict:
    """加载共享 backtest 的标准产物."""
    factor_dir = round_dir / "factors" / factor_code
    summary = _load_parquet(factor_dir / "summary.parquet")
    return {
        "factor_dir": factor_dir,
        "qc": load_quick_check(round_dir, factor_code),
        "summary_row": summary.iloc[0].to_dict() if summary is not None and not summary.empty else {},
        "group_summary": _load_parquet(factor_dir / "group_summary.parquet"),
        "ic_series": _load_parquet(factor_dir / "ic_series.parquet"),
        "coverage": _load_parquet(factor_dir / "coverage.parquet"),
        "autocorrelation": _load_parquet(factor_dir / "autocorrelation.parquet"),
        "long_short_returns": _load_parquet(factor_dir / "long_short_returns.parquet"),
        "leakage": _load_json(factor_dir / "leakage_audit.json"),
        "lineage": _load_json(factor_dir / "preprocess_lineage.json"),
    }


def load_alpha_purity(round_dir: Path, factor_code: str) -> dict | None:
    """加载 alpha_purity_report.json (由 physics-align 产出)."""
    ap = round_dir / "factors" / factor_code / "alpha_purity_report.json"
    if not ap.exists():
        return None
    return json.loads(ap.read_text(encoding="utf-8"))


def _safe_float(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def _first_numeric(value) -> float | None:
    if isinstance(value, dict):
        for item in value.values():
            parsed = _first_numeric(item)
            if parsed is not None:
                return parsed
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            parsed = _first_numeric(item)
            if parsed is not None:
                return parsed
        return None
    return _safe_float(value)


def _summary_value(artifacts: dict, key: str) -> float | None:
    summary = artifacts.get("summary_row") or {}
    if key in summary:
        return _safe_float(summary.get(key))
    qc = artifacts.get("qc") or {}
    qc_summary = qc.get("summary") or {}
    if key in qc_summary:
        return _first_numeric(qc_summary.get(key))
    return _safe_float(qc.get(key))


def _long_short_annualized(artifacts: dict) -> float | None:
    direct = _summary_value(artifacts, "long_short_annualized_return")
    if direct is not None:
        return direct * 100 if abs(direct) < 2 else direct
    returns = artifacts.get("long_short_returns")
    if returns is None or returns.empty:
        return None
    col = "long_short_return" if "long_short_return" in returns else returns.columns[0]
    series = returns[col].dropna().astype(float)
    if series.empty:
        return None
    total = float((1.0 + series).prod())
    if total <= 0:
        return None
    ann = total ** (252.0 / len(series)) - 1.0
    return ann * 100.0


def _coverage_mean(artifacts: dict) -> float | None:
    direct = _summary_value(artifacts, "coverage")
    if direct is not None:
        return direct
    coverage = artifacts.get("coverage")
    if coverage is None or coverage.empty:
        return None
    col = "target_coverage" if "target_coverage" in coverage else coverage.columns[0]
    return _safe_float(coverage[col].mean())


def _monotonicity(artifacts: dict) -> float | None:
    qc = artifacts.get("qc") or {}
    direct = _first_numeric((qc.get("statistics") or {}).get("monotonicity"))
    if direct is not None:
        return direct
    group_summary = artifacts.get("group_summary")
    if group_summary is None or group_summary.empty or "annualized_return" not in group_summary:
        return None
    values = group_summary["annualized_return"].astype(float).reset_index(drop=True)
    order = pd.Series(range(1, len(values) + 1), dtype=float)
    corr = order.corr(values, method="spearman")
    return abs(float(corr)) if corr == corr else None


def _ic_autocorr(artifacts: dict) -> float | None:
    autocorr = artifacts.get("autocorrelation")
    if autocorr is not None and not autocorr.empty:
        for col in autocorr.columns:
            val = _first_numeric(autocorr[col].dropna().tolist())
            if val is not None:
                return val
    ic_series = artifacts.get("ic_series")
    if ic_series is None or ic_series.empty:
        return None
    series = ic_series.iloc[:, 0].dropna().astype(float)
    return _safe_float(series.autocorr(lag=1)) if len(series) > 1 else None


def extract_metric(artifacts: dict, alpha: dict | None, spec: MetricSpec) -> float | None:
    """从标准 backtest 产物或 alpha_purity 提取指标值."""
    if spec.key == "alpha_t_stat":
        return alpha.get("alpha_t_stat") if alpha else None
    if spec.key == "max_barra_exposure":
        return alpha.get("max_barra_abs") if alpha else None
    if spec.key == "ic_autocorr":
        return _ic_autocorr(artifacts)
    if spec.key == "long_short_ann_pct":
        return _long_short_annualized(artifacts)
    if spec.key == "coverage_mean":
        return _coverage_mean(artifacts)
    if spec.key == "monotonicity":
        return _monotonicity(artifacts)
    if spec.key == "avg_window_ic":
        return _summary_value(artifacts, "ic") or _summary_value(artifacts, "avg_window_ic")
    if spec.key == "annualized_icir":
        return _summary_value(artifacts, "icir") or _summary_value(artifacts, "annualized_icir")
    return _summary_value(artifacts, spec.key)


def _compare(value: float, op: str, threshold: float) -> bool:
    if op == ">":
        return value > threshold
    return value < threshold


def diagnose_factor(artifacts: dict, alpha: dict | None) -> dict:
    """对单个因子执行 8 维诊断."""
    execution_blocks: list[str] = []
    leakage = artifacts.get("leakage") or {}
    lineage = artifacts.get("lineage") or {}
    if leakage.get("status") == "FAIL":
        execution_blocks.append("leakage_audit.json.status = FAIL")
    duplicate_check = lineage.get("duplicate_check")
    if duplicate_check and duplicate_check != "PASS":
        execution_blocks.append(f"preprocess_lineage.duplicate_check = {duplicate_check}")
    if execution_blocks:
        return {
            "diagnosis": [],
            "bottlenecks": [],
            "n_bottlenecks": 0,
            "suggestions": [],
            "execution_blocks": execution_blocks,
            "blocked": True,
        }

    diagnosis: list[dict] = []
    bottlenecks: list[str] = []
    improvement_bag: dict[str, int] = {}

    for spec in METRICS:
        value = extract_metric(artifacts, alpha, spec)
        status = "N/A"
        if value is not None:
            if _compare(value, spec.healthy_op, spec.healthy_val):
                status = "HEALTHY"
            elif _compare(value, spec.bottleneck_op, spec.bottleneck_val):
                status = "BOTTLENECK"
                bottlenecks.append(spec.name)
                for dim in spec.improvement_dims:
                    improvement_bag[dim] = improvement_bag.get(dim, 0) + 1
            else:
                status = "MARGINAL"

        diagnosis.append({
            "metric": spec.name,
            "value": round(value, 4) if value is not None else None,
            "healthy_threshold": f"{spec.healthy_op} {spec.healthy_val}{spec.unit}",
            "bottleneck_threshold": f"{spec.bottleneck_op} {spec.bottleneck_val}{spec.unit}",
            "status": status,
            "physical_causes": spec.physical_causes if status == "BOTTLENECK" else [],
        })

    ranked_improvements = sorted(improvement_bag.items(), key=lambda x: -x[1])
    suggestions = [
        {
            "rank": i + 1,
            "dimension": dim,
            "detail": IMPROVEMENT_DIM_DETAIL.get(dim, ""),
            "addresses_n_bottlenecks": count,
        }
        for i, (dim, count) in enumerate(ranked_improvements[:8])
    ]

    return {
        "diagnosis": diagnosis,
        "bottlenecks": bottlenecks,
        "n_bottlenecks": len(bottlenecks),
        "suggestions": suggestions,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="物理因子瓶颈诊断")
    parser.add_argument("factor_dir", type=Path)
    parser.add_argument("--round", required=True, help="round 名 (如 r1)")
    args = parser.parse_args()

    factor_dir = (ROOT / args.factor_dir) if not args.factor_dir.is_absolute() else args.factor_dir
    round_dir = factor_dir / "rounds" / args.round

    if not round_dir.exists():
        print(f"❌ round 目录不存在: {round_dir}", file=sys.stderr)
        return 1

    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        print(f"❌ factors 目录不存在: {factors_dir}", file=sys.stderr)
        return 2

    factor_codes = [d.name for d in factors_dir.iterdir() if d.is_dir()]
    if not factor_codes:
        print("❌ 无因子目录", file=sys.stderr)
        return 2

    all_results: dict = {}
    has_bottleneck = False

    for code in sorted(factor_codes):
        print(f"\n── {code} ──")
        artifacts = load_standard_artifacts(round_dir, code)
        if not artifacts.get("qc") and not artifacts.get("summary_row"):
            print(f"  ⚠️  标准 backtest 产物不存在, 跳过")
            all_results[code] = {"error": "标准 backtest 产物不存在"}
            continue

        alpha = load_alpha_purity(round_dir, code)
        result = diagnose_factor(artifacts, alpha)
        all_results[code] = result

        if result.get("blocked"):
            has_bottleneck = True
            print("  ❌ 执行审计未通过, 暂停改进建议:")
            for block in result.get("execution_blocks", []):
                print(f"      - {block}")
            continue

        for d in result["diagnosis"]:
            icon = {"HEALTHY": "✅", "MARGINAL": "⚠️", "BOTTLENECK": "❌", "N/A": "·"}
            print(f"  {icon.get(d['status'], '?')} {d['metric']}: {d['value']} ({d['status']})")
            if d["status"] == "BOTTLENECK":
                for cause in d["physical_causes"]:
                    print(f"      可能原因: {cause}")

        if result["n_bottlenecks"] > 0:
            has_bottleneck = True
            print(f"\n  瓶颈数: {result['n_bottlenecks']}")
            print("  改进建议:")
            for s in result["suggestions"]:
                print(f"    {s['rank']}. {s['dimension']} — {s['detail']} (解决 {s['addresses_n_bottlenecks']} 个瓶颈)")

    # ── 保存 ──
    out_path = round_dir / "bottleneck_diagnosis.json"
    out_path.write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\n结果写入: {out_path.relative_to(ROOT)}")

    if has_bottleneck:
        print("\n❌ 发现瓶颈, 建议执行 physics-improve 改进流程")
        return 3
    print("\n✅ 无瓶颈, 因子健康")
    return 0


if __name__ == "__main__":
    sys.exit(main())
