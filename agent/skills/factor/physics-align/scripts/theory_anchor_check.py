#!/usr/bin/env python3
"""theory_anchor_check.py — 理论锚点对照 (物理因子 vs 回测实际)

读取 THEORY.md 中的物理预测 (信号方向 / IC 衰减 / 截面特征),
与共享 backtest 标准产物对比, 输出理论锚点对照表.

理论锚点 (physics-align 专属, 区别于金融研报的回测锚点):
  1. 信号方向: 论文预测正/负 vs 实际 IC 符号
  2. 衰减特征: 论文预测衰减模式 vs IC Decay Profile 半衰期
  3. 截面特征: 论文预测单调性 vs 分组单调性
  4. 频率敏感性: FDP 预期 vs 不同频率 IC (如可用)

用法:
    .venv/bin/python3 agent/skills/factor/physics-align/scripts/theory_anchor_check.py \\
        factor/research/{user}/{name} \\
        --round r1

退出码: 0=全部一致 / 1=路径错 / 2=产物缺失 / 3=有不一致
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))


def parse_theory_predictions(theory_path: Path) -> dict:
    """从 THEORY.md 提取物理预测."""
    if not theory_path.exists():
        return {"error": "THEORY.md 不存在"}

    content = theory_path.read_text(encoding="utf-8")
    predictions: dict = {}

    # 信号方向
    dir_patterns = [
        (r"预期\s*(?:信号\s*)?方向\s*[:：]\s*(正|负|positive|negative)", "direction"),
        (r"(?:正|负)\s*(?:相关|信号|预测)", "direction_context"),
    ]
    for pat, key in dir_patterns:
        m = re.search(pat, content, re.IGNORECASE)
        if m:
            raw = m.group(0)
            predictions["expected_direction"] = "positive" if "正" in raw or "positive" in raw.lower() else "negative"
            break

    # 特征时间尺度
    ts_pat = re.search(r"特征时间[尺度]*\s*[:：]?\s*[~≈约]?\s*(\d+)\s*(天|日|day|周|week|月|month)", content, re.IGNORECASE)
    if ts_pat:
        val = int(ts_pat.group(1))
        unit = ts_pat.group(2)
        if "周" in unit or "week" in unit.lower():
            val *= 5
        elif "月" in unit or "month" in unit.lower():
            val *= 21
        predictions["characteristic_time_days"] = val

    # 衰减预期
    decay_pat = re.search(r"半衰期\s*[:：]?\s*[~≈约]?\s*(\d+)\s*(天|日|day)", content, re.IGNORECASE)
    if decay_pat:
        predictions["expected_half_life_days"] = int(decay_pat.group(1))

    # 单调性预期
    mono_pat = re.search(r"单调[性]?\s*[:：>]?\s*(强|弱|高|低|\d+\.?\d*)", content, re.IGNORECASE)
    if mono_pat:
        raw = mono_pat.group(1)
        if raw in ("强", "高"):
            predictions["expected_monotonicity"] = "high"
        elif raw in ("弱", "低"):
            predictions["expected_monotonicity"] = "low"
        else:
            try:
                predictions["expected_monotonicity_value"] = float(raw)
            except ValueError:
                pass

    # FDP 结论
    fdp_pat = re.search(r"FDP\s*(?:结论|判定)\s*[:：]\s*(PASS|WARN|FAIL)", content, re.IGNORECASE)
    if fdp_pat:
        predictions["fdp_verdict"] = fdp_pat.group(1).upper()

    return predictions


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


def load_backtest_artifacts(round_dir: Path, factor_code: str) -> dict | None:
    """加载共享 backtest 标准产物."""
    factor_dir = round_dir / "factors" / factor_code
    if not factor_dir.exists():
        return None
    summary = _load_parquet(factor_dir / "summary.parquet")
    return {
        "qc": _load_json(factor_dir / "factor_quick_check.json") or {},
        "summary_row": summary.iloc[0].to_dict() if summary is not None and not summary.empty else {},
        "group_summary": _load_parquet(factor_dir / "group_summary.parquet"),
        "ic_series": _load_parquet(factor_dir / "ic_series.parquet"),
        "autocorrelation": _load_parquet(factor_dir / "autocorrelation.parquet"),
    }


def _safe_float(value) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed else None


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
    qc_summary = (artifacts.get("qc") or {}).get("summary") or {}
    if key in qc_summary:
        return _first_numeric(qc_summary.get(key))
    return None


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


def _monotonicity(artifacts: dict) -> float | None:
    qc_stats = (artifacts.get("qc") or {}).get("statistics") or {}
    direct = _first_numeric(qc_stats.get("monotonicity"))
    if direct is not None:
        return direct
    group_summary = artifacts.get("group_summary")
    if group_summary is None or group_summary.empty or "annualized_return" not in group_summary:
        return None
    values = group_summary["annualized_return"].astype(float).reset_index(drop=True)
    order = pd.Series(range(1, len(values) + 1), dtype=float)
    corr = order.corr(values, method="spearman")
    return abs(float(corr)) if corr == corr else None


def check_direction(predictions: dict, artifacts: dict) -> dict:
    """锚点 1: 信号方向一致性."""
    expected = predictions.get("expected_direction")
    if not expected:
        return {"anchor": "信号方向", "status": "N/A", "reason": "THEORY.md 未声明预期方向"}

    ic_mean = _summary_value(artifacts, "ic") or _summary_value(artifacts, "avg_window_ic")
    if ic_mean is None:
        return {"anchor": "信号方向", "status": "N/A", "reason": "回测无 IC 均值"}

    actual = "positive" if float(ic_mean) > 0 else "negative"
    consistent = (expected == actual)
    return {
        "anchor": "信号方向",
        "expected": expected,
        "actual": actual,
        "ic_mean": round(float(ic_mean), 6),
        "status": "PASS" if consistent else "FAIL",
        "reason": "" if consistent else f"论文预测 {expected} 但实际 IC 符号为 {actual}",
    }


def check_decay(predictions: dict, artifacts: dict) -> dict:
    """锚点 2: IC 衰减特征."""
    expected_hl = predictions.get("expected_half_life_days")
    if expected_hl is None:
        return {"anchor": "衰减特征", "status": "N/A", "reason": "THEORY.md 未声明半衰期"}

    ic_autocorr = _ic_autocorr(artifacts)
    if ic_autocorr is not None:
        import math
        try:
            ac = float(ic_autocorr)
            if 0 < ac < 1:
                actual_hl = -1 / math.log(ac)
                ratio = actual_hl / expected_hl if expected_hl > 0 else float("inf")
                consistent = 0.3 < ratio < 3.0
                return {
                    "anchor": "衰减特征",
                    "expected_half_life": expected_hl,
                    "actual_half_life_est": round(actual_hl, 1),
                    "ratio": round(ratio, 2),
                    "status": "PASS" if consistent else "WARN",
                    "reason": "" if consistent else f"衰减半衰期偏差 {ratio:.1f}x (允许 0.3~3.0x)",
                }
        except (ValueError, ZeroDivisionError):
            pass

    return {"anchor": "衰减特征", "status": "N/A", "reason": "无法计算实际半衰期 (IC 自相关不可用)"}


def check_monotonicity(predictions: dict, artifacts: dict) -> dict:
    """锚点 3: 截面单调性."""
    mono = _monotonicity(artifacts)
    if mono is None:
        return {"anchor": "截面单调性", "status": "N/A", "reason": "回测无单调性指标"}

    mono_val = float(mono)
    threshold = 0.6

    expected = predictions.get("expected_monotonicity")
    if expected == "high":
        threshold = 0.7
    elif expected == "low":
        threshold = 0.4
    elif "expected_monotonicity_value" in predictions:
        threshold = predictions["expected_monotonicity_value"] * 0.8

    consistent = mono_val > threshold
    return {
        "anchor": "截面单调性",
        "actual": round(mono_val, 4),
        "threshold": threshold,
        "status": "PASS" if consistent else "FAIL",
        "reason": "" if consistent else f"单调性 {mono_val:.3f} < 门槛 {threshold}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="理论锚点对照")
    parser.add_argument("factor_dir", type=Path)
    parser.add_argument("--round", required=True)
    args = parser.parse_args()

    factor_dir = (ROOT / args.factor_dir) if not args.factor_dir.is_absolute() else args.factor_dir
    theory_path = factor_dir / "THEORY.md"
    round_dir = factor_dir / "rounds" / args.round

    if not round_dir.exists():
        print(f"❌ round 目录不存在: {round_dir}", file=sys.stderr)
        return 1

    predictions = parse_theory_predictions(theory_path)
    if "error" in predictions:
        print(f"⚠️  {predictions['error']}")
        predictions = {}

    print(f"理论预测: {json.dumps(predictions, ensure_ascii=False)}")

    factors_dir = round_dir / "factors"
    if not factors_dir.exists():
        print(f"❌ factors 目录不存在", file=sys.stderr)
        return 2

    factor_codes = [d.name for d in factors_dir.iterdir() if d.is_dir()]
    all_results: dict = {}
    has_fail = False

    for code in sorted(factor_codes):
        print(f"\n── {code} ──")
        artifacts = load_backtest_artifacts(round_dir, code)
        if not artifacts:
            print("  ⚠️  标准 backtest 产物不存在")
            all_results[code] = {"error": "产物缺失"}
            continue

        anchors = [
            check_direction(predictions, artifacts),
            check_decay(predictions, artifacts),
            check_monotonicity(predictions, artifacts),
        ]

        for a in anchors:
            icon = {"PASS": "✅", "FAIL": "❌", "WARN": "⚠️", "N/A": "·"}.get(a["status"], "?")
            print(f"  {icon} {a['anchor']}: {a['status']}")
            if a.get("reason"):
                print(f"      {a['reason']}")

        n_fail = sum(1 for a in anchors if a["status"] == "FAIL")
        if n_fail > 0:
            has_fail = True

        all_results[code] = {
            "anchors": anchors,
            "n_pass": sum(1 for a in anchors if a["status"] == "PASS"),
            "n_fail": n_fail,
            "n_warn": sum(1 for a in anchors if a["status"] == "WARN"),
            "n_na": sum(1 for a in anchors if a["status"] == "N/A"),
        }

    out_path = round_dir / "theory_anchor_check.json"
    out_path.write_text(
        json.dumps(all_results, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"\n结果写入: {out_path.relative_to(ROOT)}")

    if has_fail:
        print("\n❌ 理论锚点有不一致")
        return 3
    print("\n✅ 理论锚点全部一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
