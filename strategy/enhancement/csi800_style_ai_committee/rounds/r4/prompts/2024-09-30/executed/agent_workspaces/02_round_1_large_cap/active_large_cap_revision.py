from __future__ import annotations

import json
import os
from pathlib import Path


ASOF_DATE = "2024-09-27"
FEATURE_PACK = Path(
    "strategy/research/panyue/enhancement/csi800_style_ai_committee/rounds/r4/"
    "feature_packs/2024-09-30.json"
)
OUTPUT = Path(__file__).with_name("active_large_cap_revision.json")

INITIAL_LARGE_CAP = [
    "RECON_PB_ROE",
    "RECON_QUART_EP",
    "RECON_QUART_ROE",
    "RECON_EPTTM_ZSCORE",
    "RECON_QUART_NP_YOY",
]
CHECK_CODES = INITIAL_LARGE_CAP + [
    "VOL_1Y_STD",
    "REVERSE_1M_NONLIMIT",
    "REVERSE_1M",
    "ROE_RANK_STB_3Y",
    "TAKEUP",
    "QFII_MKTCAP",
    "MKT_CAP",
    "SM_MKT_CAP",
    "EP_TTM",
    "BP_MRQ",
]


def active_status(source_path: str) -> dict:
    src = Path(source_path)
    base = src.parent if src.name.startswith("v") else src
    latest = base / "latest"
    latest_target = os.readlink(latest) if latest.is_symlink() else None
    withdrawn_md = base / "WITHDRAWN.md"
    return {
        "base_path": str(base),
        "latest_target": latest_target,
        "withdrawn_md": str(withdrawn_md) if withdrawn_md.exists() else None,
        "active": latest_target != "withdrawn" and not withdrawn_md.exists(),
    }


def row(code: str, summary: dict) -> dict:
    status = active_status(summary.get("source_path", ""))
    ic_windows = summary.get("analysis", {}).get("ic_series", {}).get("windows", {})
    drawdown_windows = summary.get("analysis", {}).get("drawdown", {}).get("windows", {})
    style = summary.get("style_exposure") or {}
    return {
        "factor": code,
        "active": status["active"],
        "standard_path": summary.get("source_path"),
        "latest_target": status["latest_target"],
        "withdrawn_md": status["withdrawn_md"],
        "score_path": summary.get("score_path"),
        "last_observed_date": summary.get("last_observed_date"),
        "latest_non_null": summary.get("latest_non_null"),
        "coverage_20": (summary.get("windows", {}).get("20") or {}).get("coverage"),
        "cne5_exposure": {
            "size": style.get("size"),
            "beta": style.get("beta"),
            "earnings_yield": style.get("earnings_yield"),
            "value_btop": style.get("value_btop"),
            "growth": style.get("growth"),
        },
        "ic_mean": {
            "20": (ic_windows.get("20") or {}).get("mean"),
            "60": (ic_windows.get("60") or {}).get("mean"),
            "120": (ic_windows.get("120") or {}).get("mean"),
        },
        "latest_ic": summary.get("analysis", {}).get("ic_series", {}).get("latest"),
        "drawdown": {
            "top_20": (drawdown_windows.get("20") or {}).get("group_top_relative_drawdown"),
            "top_60": (drawdown_windows.get("60") or {}).get("group_top_relative_drawdown"),
            "long_short_60": (drawdown_windows.get("60") or {}).get("long_short_drawdown"),
        },
    }


def main() -> None:
    feature_pack = json.loads(FEATURE_PACK.read_text())
    summaries = feature_pack["factor_summaries"]
    checked = [row(code, summaries[code]) for code in CHECK_CODES if code in summaries]
    active_large_candidates = []
    for code, summary in summaries.items():
        candidate = row(code, summary)
        exposure = candidate["cne5_exposure"]["size"]
        ic = candidate["ic_mean"]
        if (
            candidate["active"]
            and exposure is not None
            and exposure > 0.15
            and (candidate["latest_non_null"] or 0) >= 700
            and any((ic.get(k) or 0) > 0 for k in ("20", "60", "120"))
        ):
            vals = [ic[k] for k in ("20", "60", "120") if ic.get(k) is not None]
            candidate["ic_avg_20_60_120"] = sum(vals) / len(vals) if vals else None
            active_large_candidates.append(candidate)
    active_large_candidates.sort(
        key=lambda x: (
            x["ic_avg_20_60_120"] if x["ic_avg_20_60_120"] is not None else -9,
            x["cne5_exposure"]["size"] or -9,
        ),
        reverse=True,
    )
    OUTPUT.write_text(
        json.dumps(
            {
                "asof_date": ASOF_DATE,
                "checked_factors": checked,
                "active_large_candidates_top20": active_large_candidates[:20],
                "withdrawn_checked": [x for x in checked if not x["active"]],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
