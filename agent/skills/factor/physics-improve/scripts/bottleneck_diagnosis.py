#!/usr/bin/env python3
"""bottleneck_diagnosis.py — 物理因子回测结果瓶颈诊断

读取 backtest Phase A 产物 (factor_quick_check.json), 对照 8 维指标诊断矩阵,
输出结构化瓶颈分析 + 理论驱动的改进方向建议.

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
import sys
from dataclasses import dataclass
from pathlib import Path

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


def load_alpha_purity(round_dir: Path, factor_code: str) -> dict | None:
    """加载 alpha_purity_report.json (由 physics-align 产出)."""
    ap = round_dir / "factors" / factor_code / "alpha_purity_report.json"
    if not ap.exists():
        return None
    return json.loads(ap.read_text(encoding="utf-8"))


def extract_metric(qc: dict, alpha: dict | None, spec: MetricSpec) -> float | None:
    """从 quick_check 或 alpha_purity 提取指标值."""
    if spec.key == "alpha_t_stat":
        return alpha.get("alpha_t_stat") if alpha else None
    if spec.key == "max_barra_exposure":
        return alpha.get("max_barra_abs") if alpha else None
    if spec.key == "ic_autocorr":
        ic_series = qc.get("ic_series")
        if ic_series and len(ic_series) > 1:
            import pandas as pd
            s = pd.Series(ic_series)
            return float(s.autocorr(lag=1)) if len(s) > 1 else None
        return None
    if spec.key == "long_short_ann_pct":
        ls = qc.get("long_short_ann_pct") or qc.get("ls_annual_return")
        return float(ls) if ls is not None else None
    if spec.key == "coverage_mean":
        cov = qc.get("coverage_mean") or qc.get("coverage")
        return float(cov) if cov is not None else None
    if spec.key == "monotonicity":
        mono = qc.get("monotonicity")
        return float(mono) if mono is not None else None
    val = qc.get(spec.key)
    return float(val) if val is not None else None


def _compare(value: float, op: str, threshold: float) -> bool:
    if op == ">":
        return value > threshold
    return value < threshold


def diagnose_factor(qc: dict, alpha: dict | None) -> dict:
    """对单个因子执行 8 维诊断."""
    diagnosis: list[dict] = []
    bottlenecks: list[str] = []
    improvement_bag: dict[str, int] = {}

    for spec in METRICS:
        value = extract_metric(qc, alpha, spec)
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
        qc = load_quick_check(round_dir, code)
        if not qc:
            print(f"  ⚠️  factor_quick_check.json 不存在, 跳过")
            all_results[code] = {"error": "factor_quick_check.json 不存在"}
            continue

        alpha = load_alpha_purity(round_dir, code)
        result = diagnose_factor(qc, alpha)
        all_results[code] = result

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
