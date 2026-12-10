#!/usr/bin/env python3
"""Audit and verify the repaired FMP historical market-cap matrix.

The provider matrix remains immutable.  This command recomputes the exact
repair contract from matrix inputs, verifies the built repaired matrix, and
writes JSON/CSV/HTML evidence under ``logs/dq_reports/fmp``.
"""

from __future__ import annotations

import argparse
import html
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from data.matrix.fmp.us_acs_mkt_cap import build_repaired_market_cap_view
from quant_core.matrix import MatrixAdapter


ROOT = Path(__file__).resolve().parents[5]
DEFAULT_REPORT_ROOT = ROOT / "logs" / "dq_reports" / "fmp"
MASTER_PATH = ROOT / ".data" / "raw" / "fmp" / "us_security_master_snapshot" / "snapshot.parquet"
SYMBOL_CHANGE_PATH = ROOT / ".data" / "raw" / "fmp" / "global_symbol_change_event" / "snapshot.parquet"
PROVIDER_CAP = "fmp_us_acs_mkt_cap_1d_market_cap"
REPAIRED_CAP = "fmp_us_acs_mkt_cap_1d_market_cap_repaired"
FULL_CLOSE = "fmp_us_acs_eod_1d_close"
NOMINAL_CLOSE = "fmp_us_acs_eod_nominal_1d_close"
ACTUAL_VOLUME = "fmp_us_acs_eod_nominal_1d_volume"


def _atomic_write(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_bytes(payload)
    os.replace(temporary, path)


def _write_csv(path: Path, frame: pd.DataFrame) -> None:
    _atomic_write(path, frame.to_csv(index=False).encode("utf-8"))


def _records_frame(records: tuple[dict[str, Any], ...]) -> pd.DataFrame:
    frame = pd.DataFrame(records)
    for column in ("start", "end"):
        if column in frame:
            frame[column] = pd.to_datetime(frame[column]).dt.strftime("%Y-%m-%d")
    return frame


def _same_float_frame(left: pd.DataFrame, right: pd.DataFrame) -> bool:
    if not left.index.equals(right.index) or not left.columns.equals(right.columns):
        return False
    return bool(
        np.array_equal(
            left.to_numpy(dtype="float32", na_value=np.nan),
            right.to_numpy(dtype="float32", na_value=np.nan),
            equal_nan=True,
        )
    )


def _identity_findings(master: pd.DataFrame, cap_symbols: pd.Index) -> pd.DataFrame:
    required = {
        "symbol",
        "companyName",
        "common_stock_filter_reason",
        "isCommonStockCandidate",
        "isAdr",
        "isEtf",
        "isFund",
        "cik",
    }
    missing = sorted(required.difference(master.columns))
    if missing:
        raise RuntimeError(f"security master missing columns: {missing}")
    current = master.copy()
    current["symbol"] = current["symbol"].astype("string").str.strip().str.upper()
    current = current[current["symbol"].isin(cap_symbols.astype(str))]
    finding = current[current["isCommonStockCandidate"].eq(False)].copy()
    columns = [
        "symbol",
        "companyName",
        "common_stock_filter_reason",
        "isAdr",
        "isEtf",
        "isFund",
        "cik",
    ]
    return finding[columns].sort_values(
        ["common_stock_filter_reason", "symbol"]
    ).reset_index(drop=True)


def _legacy_v2_to_v3_delta(master: pd.DataFrame) -> pd.DataFrame:
    """冻结重放 2026-07-14.v2 规则，审计 v3 新增排除。"""

    symbol = master["symbol"].astype("string").str.upper()
    name = master["companyName"].astype("string").fillna("").str.upper()
    exchange = master["exchangeShortName"].astype("string").fillna("").str.upper()
    normalized_name = name.str.replace(r"[^A-Z0-9]+", "", regex=True)
    legacy_reason = pd.Series("", index=master.index, dtype=object)

    def mark(mask: pd.Series, label: str) -> None:
        legacy_reason.loc[mask.fillna(False) & legacy_reason.eq("")] = label

    mark(master["isEtf"].fillna(False), "isEtf")
    mark(master["isFund"].fillna(False), "isFund")
    mark(
        symbol.str.contains(
            r"-(?:P[A-Z0-9]*|PR[A-Z0-9]*|UN|U|WT|WS|W|RT|R)$",
            regex=True,
        ),
        "symbol_suffix_non_common",
    )
    mark(
        exchange.eq("NASDAQ") & symbol.str.fullmatch(r"[A-Z]{4}W"),
        "nasdaq_fifth_letter_warrant",
    )
    mark(
        name.str.contains(
            r"^(?:IEX|NASDAQ|NYSE|AMEX|SUPERMONTAGE)\s+TEST\b",
            regex=True,
        ),
        "exchange_test_security",
    )
    mark(
        name.str.contains(
            r"\bWARRANTS?\b|\bWTS?\b|\bRIGHTS?\b|\bUNITS?\b",
            regex=True,
        ),
        "name_unit_warrant_right",
    )
    mark(
        name.str.contains(
            r"\bPREFERRED\s+(?:STOCK|SHARES?|SECURIT(?:Y|IES))\b"
            r"|\bPREFERENCE\s+SHARES?\b"
            r"|\bDEPOSITARY\s+SHARES?\b.*\b(?:PREFERRED|PREFERENCE|PERPETUAL|SERIES)\b"
            r"|\b(?:PREFERRED|PREFERENCE|PERPETUAL|SERIES)\b.*\bDEPOSITARY\s+SHARES?\b",
            regex=True,
        ),
        "name_preferred_security",
    )
    mark(
        name.str.contains(r"\bETNS?\b|EXCHANGE[- ]TRADED NOTES?", regex=True),
        "name_exchange_traded_note",
    )
    mark(
        name.str.contains(
            r"\b(?:SENIOR|SUBORDINATED)?\s*NOTES?\b|\bDEBENTURES?\b|\bBONDS?\b"
            r"|\b(?:SR|SUB|JR)\s+(?:NT|NTS|DB|DEB)\b|\b(?:NT|NTS)\s+(?:DUE|DE)\b",
            regex=True,
        ),
        "name_debt",
    )
    mark(
        name.str.contains(r"\bFUND\b|\bETF\b|EXCHANGE TRADED FUND", regex=True),
        "name_fund",
    )
    mark(
        name.str.contains(
            r"^(?:DIREXION|PROSHARES|ISHARES|IPATH|ETRACS|VELOCITYSHARES|MICROSECTORS|ELEMENTS)\b",
            regex=True,
        ),
        "name_fund_brand",
    )
    mark(
        symbol.str.endswith(("U", "W", "R"))
        & name.str.contains(
            r"\b(?:ACQUISITION|ACQUIR|SPAC|BLANK CHECK)\b",
            regex=True,
        ),
        "spac_suffix_unit_warrant_right",
    )
    name_by_symbol = dict(zip(symbol, normalized_name, strict=False))
    root_name = symbol.str[:-1].map(name_by_symbol)
    mark(
        symbol.str.endswith(("U", "W", "R"))
        & root_name.notna()
        & normalized_name.eq(root_name),
        "same_name_suffix_non_common",
    )
    delta = master[
        master["isCommonStockCandidate"].eq(False) & legacy_reason.eq("")
    ].copy()
    return delta[
        ["symbol", "companyName", "common_stock_filter_reason", "isAdr", "cik"]
    ].sort_values(["common_stock_filter_reason", "symbol"]).reset_index(drop=True)


def _ticker_reuse_findings(events: pd.DataFrame) -> pd.DataFrame:
    required = {"date", "companyName", "oldSymbol", "newSymbol"}
    missing = sorted(required.difference(events.columns))
    if missing:
        raise RuntimeError(f"symbol-change snapshot missing columns: {missing}")
    parts = []
    for role in ("oldSymbol", "newSymbol"):
        part = events[["date", "companyName", role]].rename(columns={role: "symbol"})
        part["role"] = role
        parts.append(part)
    long = pd.concat(parts, ignore_index=True)
    long["symbol"] = long["symbol"].astype("string").str.strip().str.upper()
    long["date"] = pd.to_datetime(long["date"], errors="coerce")
    summary = (
        long.dropna(subset=["symbol", "date"])
        .groupby("symbol", sort=True)
        .agg(
            event_rows=("date", "size"),
            first_event=("date", "min"),
            last_event=("date", "max"),
            distinct_names=("companyName", "nunique"),
        )
        .reset_index()
    )
    reused = summary[(summary["event_rows"] > 1) & (summary["distinct_names"] > 1)].copy()
    reused["first_event"] = reused["first_event"].dt.strftime("%Y-%m-%d")
    reused["last_event"] = reused["last_event"].dt.strftime("%Y-%m-%d")
    return reused.sort_values(
        ["distinct_names", "event_rows", "symbol"], ascending=[False, False, True]
    ).reset_index(drop=True)


def _table(frame: pd.DataFrame, *, limit: int = 100) -> str:
    if frame.empty:
        return "<p class='muted'>无</p>"
    view = frame.head(limit)
    headings = "".join(f"<th>{html.escape(str(column))}</th>" for column in view.columns)
    rows = []
    for values in view.itertuples(index=False, name=None):
        cells = "".join(
            f"<td>{html.escape('' if pd.isna(value) else str(value))}</td>" for value in values
        )
        rows.append(f"<tr>{cells}</tr>")
    suffix = (
        f"<p class='muted'>表内显示前 {limit} 行；完整清单见同名 CSV。</p>"
        if len(frame) > limit
        else ""
    )
    return f"<div class='table-wrap'><table><thead><tr>{headings}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>{suffix}"


def _render_html(
    payload: dict[str, Any],
    repairs: pd.DataFrame,
    quarantines: pd.DataFrame,
    identity: pd.DataFrame,
    identity_delta: pd.DataFrame,
    ticker_reuse: pd.DataFrame,
) -> str:
    summary = payload["summary"]
    reason_counts = (
        identity["common_stock_filter_reason"].value_counts().rename_axis("reason").reset_index(name="symbols")
        if not identity.empty
        else pd.DataFrame(columns=["reason", "symbols"])
    )
    repair_top = (
        repairs.groupby("symbol", as_index=False)
        .agg(repaired_rows=("rows", "sum"), repair_segments=("rows", "size"))
        .sort_values(["repaired_rows", "symbol"], ascending=[False, True])
        if not repairs.empty
        else repairs
    )
    quarantine_top = (
        quarantines.groupby("symbol", as_index=False)
        .agg(
            quarantined_rows=("rows", "sum"),
            first=("start", "min"),
            last=("end", "max"),
            max_raw_market_cap=("max_raw_market_cap", "max"),
        )
        .sort_values(["max_raw_market_cap", "symbol"], ascending=[False, True])
        if not quarantines.empty
        else quarantines
    )
    cards = [
        ("构建复核", "通过" if summary["built_matrix_exact_match"] else "失败"),
        ("十进制修复", f"{summary['repair_rows']:,} 行 / {summary['repair_symbols']:,} 只"),
        ("隔离异常", f"{summary['quarantine_rows']:,} 行 / {summary['quarantine_symbols']:,} 只"),
        ("本轮身份纠正", f"{summary['legacy_v2_to_v3_cap_symbols']:,} 只进入市值矩阵"),
        ("当前特殊证券", f"{summary['explicit_non_common_cap_symbols']:,} 只"),
        ("ticker 复用候选", f"{summary['ticker_reuse_candidates']:,} 个代码"),
    ]
    card_html = "".join(
        f"<div class='card'><span>{html.escape(label)}</span><strong>{html.escape(value)}</strong></div>"
        for label, value in cards
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>FMP 历史市值与证券身份审计</title>
<style>
:root{{--bg:#f4f6fb;--panel:#fff;--ink:#18212f;--muted:#64748b;--line:#dbe3ef;--blue:#2356d8;--red:#b42318;--green:#067647}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;line-height:1.55}}
main{{max-width:1320px;margin:0 auto;padding:32px}}h1{{margin:0 0 6px}}h2{{margin-top:34px;border-bottom:1px solid var(--line);padding-bottom:8px}}h3{{margin-top:24px}}
.lead,.muted{{color:var(--muted)}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:22px 0}}.card{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}}.card span{{display:block;color:var(--muted);font-size:13px}}.card strong{{display:block;font-size:22px;margin-top:5px}}
.callout{{background:#eef4ff;border-left:4px solid var(--blue);padding:14px 18px;border-radius:8px}}.danger{{background:#fff1f0;border-left-color:var(--red)}}
.table-wrap{{overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:10px}}table{{border-collapse:collapse;width:100%;font-size:13px}}th,td{{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}}th{{position:sticky;top:0;background:#eef2f7}}code{{background:#edf1f7;padding:2px 5px;border-radius:4px}}li{{margin:6px 0}}
</style></head><body><main>
<h1>FMP 历史市值与证券身份审计</h1><p class="lead">生成时间：{html.escape(payload['generated_at'])}</p>
<div class="cards">{card_html}</div>
<div class="callout"><strong>结论：</strong>异常不是本地复权乘错，而是 FMP 在部分历史区间把 shares outstanding 写成错误数量级；另有 ADR/ADS 单位、非普通股和同一发行人多 share class 重复计权问题。原始 provider matrix 保留不动，新 matrix 只做有双侧证据的十进制修复，其余极端区间置空。</div>
<h2>1. 修复规则</h2><ol>
<li>用 <code>marketCap / full close</code> 反推同一 FMP 价格尺度下的股本。</li>
<li>只有前后股本锚点相差不超过 1.5 倍、中间 1—3 个区间接近整数 <code>10^k</code> 错位时才修复；超过 10 天缺口的两侧不能互作锚点。</li>
<li>无法证明缩放倍数时不猜值。若市值超过当日截面 95 分位的 128 倍，或超过 16 倍且名义成交额/市值低于 1e-5，则命中隔离门；同一稳定股本分段至少 25% 命中时整段置空。</li>
<li>不做 winsorize、不插值，不把当前身份回填历史。</li></ol>
<h3>修复量最大的证券</h3>{_table(repair_top, limit=100)}
<h3>隔离量最大的异常区间</h3>{_table(quarantine_top, limit=100)}
<h2>2. 当前证券身份问题</h2>
<p>FMP 市值矩阵仍按 ticker 存储。当前主表能识别的非普通股/ADR 需要在消费端明确排除；该快照是 NON_PIT，不能替代历史永久证券 ID。</p>
<h3>本轮从 v2 普通股候选中纠正、且实际进入历史市值矩阵的证券</h3>
{_table(identity_delta[identity_delta["in_market_cap"]].drop(columns=["in_market_cap"]), limit=1000)}
{_table(reason_counts, limit=100)}
<details><summary>展开当前市值矩阵中的全部明确特殊证券</summary>{_table(identity, limit=2000)}</details>
<h2>3. ticker 改名与复用</h2>
<p><code>symbol-change</code> 全量参考快照覆盖 5,462 条事件。同一个 ticker 对应多个名称时，只能标为复用候选；不能自动拼接历史。</p>
{_table(ticker_reuse, limit=200)}
<h2>4. 产物与门控</h2><ul>
<li>原始值：<code>{PROVIDER_CAP}</code></li><li>修复值：<code>{REPAIRED_CAP}</code></li>
<li>训练状态：暂停。先完成中美市值加权收益分布对比；正式历史训练仍要求 PIT 永久身份桥。</li>
</ul></main></body></html>"""


def run_audit(report_root: Path) -> dict[str, Any]:
    adapter = MatrixAdapter()
    provider = adapter.get_matrix(PROVIDER_CAP, keep_ann=True, warn_stale=False)
    full_close = adapter.get_matrix(FULL_CLOSE, keep_ann=True, warn_stale=False)
    nominal_close = adapter.get_matrix(NOMINAL_CLOSE, keep_ann=True, warn_stale=False)
    actual_volume = adapter.get_matrix(ACTUAL_VOLUME, keep_ann=True, warn_stale=False)
    built = adapter.get_matrix(REPAIRED_CAP, keep_ann=True, warn_stale=False)
    result = build_repaired_market_cap_view(provider, full_close, nominal_close, actual_volume)
    exact_match = _same_float_frame(result.frame, built)
    if not exact_match:
        raise RuntimeError("built repaired market-cap matrix differs from deterministic recomputation")

    master = pd.read_parquet(MASTER_PATH)
    events = pd.read_parquet(SYMBOL_CHANGE_PATH)
    repairs = _records_frame(result.repairs)
    quarantines = _records_frame(result.quarantines)
    identity = _identity_findings(master, provider.columns)
    identity_delta = _legacy_v2_to_v3_delta(master)
    identity_delta["in_market_cap"] = identity_delta["symbol"].isin(
        provider.columns.astype(str)
    )
    ticker_reuse = _ticker_reuse_findings(events)
    generated_at = datetime.now().astimezone().isoformat()
    stamp = pd.Timestamp(generated_at).strftime("%Y%m%d_%H%M%S")
    stem = f"fmp_mkt_cap_integrity_{stamp}"
    paths = {
        "json": report_root / f"{stem}.json",
        "html": report_root / f"{stem}.html",
        "repairs_csv": report_root / f"{stem}_repairs.csv",
        "quarantines_csv": report_root / f"{stem}_quarantines.csv",
        "identity_csv": report_root / f"{stem}_identity.csv",
        "identity_delta_csv": report_root / f"{stem}_identity_v2_to_v3.csv",
        "ticker_reuse_csv": report_root / f"{stem}_ticker_reuse.csv",
    }
    payload = {
        "schema": "aqh.fmp.market_cap_integrity.v1",
        "generated_at": generated_at,
        "status": "PASS",
        "method": "conservative decimal repair + unsupported extreme segment quarantine",
        "summary": {
            "built_matrix_exact_match": exact_match,
            "provider_non_null_rows": int(provider.notna().sum().sum()),
            "repaired_non_null_rows": int(built.notna().sum().sum()),
            "invalid_input_rows": result.invalid_input_rows,
            "repair_segments": int(len(repairs)),
            "repair_rows": int(repairs.get("rows", pd.Series(dtype=int)).sum()),
            "repair_symbols": int(repairs.get("symbol", pd.Series(dtype=str)).nunique()),
            "direct_quarantine_rows": result.direct_quarantine_rows,
            "quarantine_rows": result.final_quarantine_rows,
            "quarantine_segments": int(len(quarantines)),
            "quarantine_symbols": int(quarantines.get("symbol", pd.Series(dtype=str)).nunique()),
            "legacy_v2_to_v3_symbols": int(len(identity_delta)),
            "legacy_v2_to_v3_cap_symbols": int(identity_delta["in_market_cap"].sum()),
            "legacy_v2_to_v3_reason_counts": {
                str(key): int(value)
                for key, value in identity_delta["common_stock_filter_reason"].value_counts().items()
            },
            "explicit_non_common_cap_symbols": int(len(identity)),
            "identity_reason_counts": {
                str(key): int(value)
                for key, value in identity["common_stock_filter_reason"].value_counts().items()
            },
            "ticker_reuse_candidates": int(len(ticker_reuse)),
        },
        "artifacts": {key: str(path) for key, path in paths.items()},
    }
    _write_csv(paths["repairs_csv"], repairs)
    _write_csv(paths["quarantines_csv"], quarantines)
    _write_csv(paths["identity_csv"], identity)
    _write_csv(paths["identity_delta_csv"], identity_delta)
    _write_csv(paths["ticker_reuse_csv"], ticker_reuse)
    _atomic_write(
        paths["json"],
        json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8") + b"\n",
    )
    _atomic_write(
        paths["html"],
        _render_html(
            payload,
            repairs,
            quarantines,
            identity,
            identity_delta,
            ticker_reuse,
        ).encode("utf-8"),
    )
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-root", type=Path, default=DEFAULT_REPORT_ROOT)
    args = parser.parse_args(argv)
    payload = run_audit(args.report_root)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
