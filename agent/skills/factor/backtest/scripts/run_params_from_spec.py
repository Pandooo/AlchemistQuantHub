"""Build explicit FactorRunner parameters from a research SPEC.md.

This module is intentionally scoped to the factor backtest skill.  The runner
itself accepts only normalized execution parameters; this script is the bridge
from SPEC/report wording to those parameters.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from backtest_contract import parse_factor_backtest_contract
from spec_data_env import (
    assert_factor_no_self_loop,
    cache_refs_from_spec_items,
    parse_factor_spec_data_env,
)


@dataclass(frozen=True)
class FactorRunParams:
    start: str | None = None
    end: str | None = None
    horizons: tuple[int, ...] = ()
    n_groups: int | None = None
    entry_lag: int | None = None
    close_field: str | None = None
    adj_factor_field: str | None = None
    universe: str | None = "all_market"
    sources: dict[str, str] = field(default_factory=dict)

    def validate(self) -> list[str]:
        missing = []
        for name in ("start", "end", "horizons", "n_groups", "entry_lag", "close_field"):
            value = getattr(self, name)
            if value in (None, "", ()):
                missing.append(name)
        errors = [f"{name} is required" for name in missing]
        if self.n_groups is not None and int(self.n_groups) <= 1:
            errors.append("n_groups must be > 1")
        if self.entry_lag is not None and int(self.entry_lag) < 0:
            errors.append("entry_lag cannot be negative")
        for horizon in self.horizons:
            if int(horizon) <= 0:
                errors.append("all horizons must be positive")
        return errors

    def require_valid(self) -> None:
        errors = self.validate()
        if errors:
            raise ValueError("; ".join(errors))

    def to_runner_kwargs(self) -> dict[str, Any]:
        self.require_valid()
        return {
            "start": self.start,
            "end": self.end,
            "horizons": self.horizons,
            "n_groups": self.n_groups,
            "entry_lag": self.entry_lag,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "horizons": list(self.horizons),
            "n_groups": self.n_groups,
            "entry_lag": self.entry_lag,
            "close_field": self.close_field,
            "adj_factor_field": self.adj_factor_field,
            "universe": self.universe,
            "sources": dict(self.sources),
        }


def parse_spec_dates(spec_md_path: str | Path) -> tuple[str | None, str | None]:
    """Parse start_date_repro/end_date_repro style dates from SPEC.md."""
    try:
        text = Path(spec_md_path).read_text(encoding="utf-8")
    except Exception:
        return None, None

    def _find(keys: list[str]) -> str | None:
        for key in keys:
            patterns = [
                rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})",
                rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
                rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
            ]
            for pattern in patterns:
                match = re.search(pattern, text)
                if match:
                    return match.group(1)
        return None

    start = _find(["start_date_repro", "backtest_start", "复现起始", "复现开始", "回测起始"])
    end = _find(["end_date_repro", "backtest_end", "复现截止", "复现结束", "回测截止"])
    return start, end


def _parse_horizons(value: str | Iterable[int] | None) -> tuple[int, ...] | None:
    if value is None:
        return None
    if isinstance(value, str):
        if not value.strip():
            return None
        vals = tuple(int(x) for x in re.findall(r"\d+", value))
        return vals or None
    vals = tuple(int(x) for x in value)
    return vals or None


def build_factor_run_params_from_spec(
    spec_md: str | Path,
    *,
    start: str | None = None,
    end: str | None = None,
    horizons: str | Iterable[int] | None = None,
    n_groups: int | None = None,
    entry_lag: int | None = None,
    close_field: str | None = None,
    adj_factor_field: str | None = None,
    disable_adj_factor: bool = False,
    universe: str | None = None,
) -> FactorRunParams:
    """Merge SPEC-derived values with explicit CLI/runtime overrides."""
    contract = parse_factor_backtest_contract(spec_md)
    spec_start, spec_end = parse_spec_dates(spec_md)
    sources = dict(contract.sources)

    resolved_start = start or contract.start or spec_start
    resolved_end = end or contract.end or spec_end
    if start:
        sources["start"] = "CLI:--start"
    elif contract.start or spec_start:
        sources.setdefault("start", "SPEC:date")
    if end:
        sources["end"] = "CLI:--end"
    elif contract.end or spec_end:
        sources.setdefault("end", "SPEC:date")

    parsed_horizons = _parse_horizons(horizons)
    resolved_horizons = parsed_horizons or contract.horizons
    if parsed_horizons:
        sources["horizons"] = "CLI:--horizons"

    resolved_n_groups = n_groups if n_groups is not None and int(n_groups) > 0 else contract.n_groups
    if n_groups is not None and int(n_groups) > 0:
        sources["n_groups"] = "CLI:--n-groups"

    resolved_entry_lag = entry_lag if entry_lag is not None and int(entry_lag) >= 0 else contract.entry_lag
    if entry_lag is not None and int(entry_lag) >= 0:
        sources["entry_lag"] = "CLI:--entry-lag"

    resolved_close = close_field or contract.close_field
    if close_field:
        sources["close_field"] = "CLI:--close-field"

    if disable_adj_factor:
        resolved_adj = None
        sources["adj_factor_field"] = "CLI:--adj-factor-field=-"
    else:
        resolved_adj = adj_factor_field if adj_factor_field else contract.adj_factor_field
        if adj_factor_field:
            sources["adj_factor_field"] = "CLI:--adj-factor-field"

    resolved_universe = universe or contract.universe or "all_market"
    if universe:
        sources["universe"] = "CLI:--universe"
    elif contract.universe:
        sources.setdefault("universe", "SPEC/default")

    return FactorRunParams(
        start=resolved_start,
        end=resolved_end,
        horizons=tuple(int(h) for h in (resolved_horizons or ())),
        n_groups=int(resolved_n_groups) if resolved_n_groups is not None else None,
        entry_lag=int(resolved_entry_lag) if resolved_entry_lag is not None else None,
        close_field=resolved_close,
        adj_factor_field=resolved_adj,
        universe=resolved_universe,
        sources=sources,
    )


def validate_spec_cache_self_loop(
    spec_md: str | Path,
    *,
    user: str,
    factor_name: str,
) -> dict[str, Any]:
    """Run SPEC cache self-loop preflight at the skill boundary."""
    data_env = parse_factor_spec_data_env(str(spec_md))
    inputs = cache_refs_from_spec_items(data_env.get("cache_inputs") or [], default_user=user)
    outputs = cache_refs_from_spec_items(data_env.get("cache_outputs") or [], default_user=user)
    if not inputs and not outputs:
        return {"status": "skipped", "reason": "no cache_inputs/cache_outputs in SPEC data_env"}
    assert_factor_no_self_loop(
        user=user,
        factor_name=factor_name,
        cache_inputs=inputs,
        cache_outputs=outputs,
    )
    return {
        "status": "pass",
        "cache_inputs": [ref.to_path() for ref in inputs],
        "cache_outputs": [ref.to_path() for ref in outputs],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse SPEC.md into explicit FactorRunner params")
    parser.add_argument("spec_md")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--horizons", default=None)
    parser.add_argument("--entry-lag", type=int, default=None)
    parser.add_argument("--n-groups", type=int, default=None)
    parser.add_argument("--close-field", default=None)
    parser.add_argument("--adj-factor-field", default=None)
    parser.add_argument("--universe", default=None)
    parser.add_argument("--require-valid", action="store_true")
    args = parser.parse_args()

    params = build_factor_run_params_from_spec(
        args.spec_md,
        start=args.start,
        end=args.end,
        horizons=args.horizons,
        n_groups=args.n_groups,
        entry_lag=args.entry_lag,
        close_field=args.close_field,
        adj_factor_field=args.adj_factor_field,
        disable_adj_factor=args.adj_factor_field == "-",
        universe=args.universe,
    )
    if args.require_valid:
        params.require_valid()
    print(json.dumps(params.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
