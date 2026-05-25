"""Research factor backtest contract.

Research-replication runs must not inherit generic backtest defaults. This
module captures the explicit contract used by FactorRunner / skill pipelines:
dates, horizons, entry lag, group count, and return price fields all need a
SPEC/user/research source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class BacktestContractIssue:
    field: str
    severity: str
    message: str


@dataclass(frozen=True)
class FactorBacktestContract:
    start: str | None = None
    end: str | None = None
    horizons: tuple[int, ...] = ()
    n_groups: int | None = None
    entry_lag: int | None = None
    close_field: str | None = None
    adj_factor_field: str | None = None
    universe: str | None = "all_market"
    sources: dict[str, str] = field(default_factory=dict)

    def validate(self, *, require_price_fields: bool = True) -> list[BacktestContractIssue]:
        issues: list[BacktestContractIssue] = []
        required = {
            "start": self.start,
            "end": self.end,
            "horizons": self.horizons,
            "n_groups": self.n_groups,
            "entry_lag": self.entry_lag,
        }
        if require_price_fields:
            required["close_field"] = self.close_field
        for field_name, value in required.items():
            if value in (None, "", ()):
                issues.append(
                    BacktestContractIssue(
                        field=field_name,
                        severity="ERROR",
                        message=f"{field_name} is required and must come from SPEC/report/user decision.",
                    )
                )
            elif field_name not in self.sources:
                issues.append(
                    BacktestContractIssue(
                        field=field_name,
                        severity="WARN",
                        message=f"{field_name} has a value but no explicit source label.",
                    )
                )
        for horizon in self.horizons:
            if int(horizon) <= 0:
                issues.append(BacktestContractIssue("horizons", "ERROR", "all horizons must be positive"))
        if self.n_groups is not None and self.n_groups <= 1:
            issues.append(BacktestContractIssue("n_groups", "ERROR", "n_groups must be > 1"))
        if self.entry_lag is not None and self.entry_lag < 0:
            issues.append(BacktestContractIssue("entry_lag", "ERROR", "entry_lag cannot be negative"))
        return issues

    def require_valid(self, *, require_price_fields: bool = True) -> None:
        errors = [x for x in self.validate(require_price_fields=require_price_fields) if x.severity == "ERROR"]
        if errors:
            detail = "; ".join(f"{x.field}: {x.message}" for x in errors)
            raise ValueError(f"Factor backtest contract is incomplete: {detail}")

    def to_runner_kwargs(self) -> dict[str, Any]:
        self.require_valid(require_price_fields=True)
        return {
            "start": self.start,
            "end": self.end,
            "horizons": self.horizons,
            "n_groups": self.n_groups,
            "entry_lag": self.entry_lag,
        }


def _find_date(text: str, keys: list[str]) -> tuple[str | None, str | None]:
    for key in keys:
        patterns = [
            rf"`{re.escape(key)}`[^\n]*?(\d{{4}}-\d{{2}}-\d{{2}})",
            rf"{re.escape(key)}\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
            rf"\*\*{re.escape(key)}\*\*\s*[:：]\s*(\d{{4}}-\d{{2}}-\d{{2}})",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                return match.group(1), f"SPEC:{key}"
    return None, None


def parse_factor_backtest_contract(spec_md: str | Path) -> FactorBacktestContract:
    """Parse an explicit backtest contract from SPEC.md.

    The parser intentionally covers only high-confidence patterns. Ambiguous
    or missing fields are left empty so callers fail fast instead of silently
    using generic defaults.
    """

    path = Path(spec_md)
    text = path.read_text(encoding="utf-8")
    compact = re.sub(r"\s+", "", text)
    sources: dict[str, str] = {}

    start, source = _find_date(text, ["start_date_repro", "backtest_start", "复现起始", "复现开始", "回测起始"])
    if source:
        sources["start"] = source
    end, source = _find_date(text, ["end_date_repro", "backtest_end", "复现截止", "复现结束", "回测截止"])
    if source:
        sources["end"] = source

    horizons: tuple[int, ...] = ()
    entry_lag: int | None = None
    if re.search(r"T\+1(?:->|→|~|～|至|到)T\+11", compact, flags=re.IGNORECASE):
        horizons = (10,)
        entry_lag = 1
        sources["horizons"] = "SPEC/report:T+1->T+11"
        sources["entry_lag"] = "SPEC/report:T+1 entry"

    match = re.search(r"(?:horizons?|回测horizons?|评估horizons?)\s*[:：]\s*([0-9,\s]+)", text, flags=re.IGNORECASE)
    if match:
        vals = tuple(int(x) for x in re.findall(r"\d+", match.group(1)))
        if vals:
            horizons = vals
            sources["horizons"] = "SPEC:horizons"

    match = re.search(r"(?:entry_lag|建仓延迟)\s*[:：]\s*(\d+)", text, flags=re.IGNORECASE)
    if match:
        entry_lag = int(match.group(1))
        sources["entry_lag"] = "SPEC:entry_lag"

    n_groups: int | None = None
    match = re.search(r"(?:n_groups|分组数|分层数)\s*[:：]\s*(\d+)", text, flags=re.IGNORECASE)
    if match:
        n_groups = int(match.group(1))
        sources["n_groups"] = "SPEC:n_groups"
    else:
        for match in re.finditer(r"(\d+)\s*组", text):
            val = int(match.group(1))
            if val in {5, 10, 20}:
                n_groups = val
                sources["n_groups"] = "SPEC:group_count_text"
                break

    close_field = None
    adj_factor_field = None
    close_match = re.search(r"`([^`]*quote_1d_close[^`]*)`", text)
    if close_match:
        close_field = close_match.group(1)
        sources["close_field"] = "SPEC:close_field"
    elif "ricequant_cn_eq_stock_quote_1d_close" in text:
        close_field = "ricequant_cn_eq_stock_quote_1d_close"
        sources["close_field"] = "SPEC:close_field"

    adj_match = re.search(r"`([^`]*adj_factor[^`]*)`", text)
    if adj_match:
        adj_factor_field = adj_match.group(1)
        sources["adj_factor_field"] = "SPEC:adj_factor_field"
    elif "ricequant_cn_eq_stock_quote_1d_adj_factor" in text:
        adj_factor_field = "ricequant_cn_eq_stock_quote_1d_adj_factor"
        sources["adj_factor_field"] = "SPEC:adj_factor_field"

    return FactorBacktestContract(
        start=start,
        end=end,
        horizons=horizons,
        n_groups=n_groups,
        entry_lag=entry_lag,
        close_field=close_field,
        adj_factor_field=adj_factor_field,
        sources=sources,
    )
