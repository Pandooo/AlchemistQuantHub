"""FMP 可配置数据管道。"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from data.pipeline.sources.fmp.fetcher import (
    FmpFetcher,
    _audit_direct_sec_document,
    _resolve_sec_primary_document_from_index,
    mask_key,
)
from data.pipeline.sources.fmp.storage import FmpStorage

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_CONFIG_PATH = _DIR / "config.yaml"
_CACHE_ROOT = Path(__file__).resolve().parents[4] / ".data" / "raw" / "fmp"
_PROGRESS_FILE = Path(__file__).resolve().parents[4] / "logs" / "fmp" / ".quota" / "fetch_progress.json"


def _json_sha256(payload: object) -> str:
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _symbol_set_sha256(symbols: set[str] | list[str]) -> str:
    payload = "\n".join(sorted({str(symbol) for symbol in symbols}))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def per_symbol_heal_starts(
    last_dates: dict[str, str],
    *,
    overlap_days: int,
    heal_days: int,
) -> tuple[dict[str, str], dict[str, Any]]:
    """逐标的增量起点 (分三档, 均回看 ``overlap_days``)。

    - 正常 / 自愈: 最新日距数据集最新日 <= ``heal_days`` → 从**自己的**最新日回看。
      被中断运行漏掉的标的落在这一档, 下一轮即补齐。
    - 久未更新 (多为已退市): 落后 > ``heal_days`` → 仍按**数据集**最新日回看。
      若从自己的最新日起拉, 每天都会把它退市前的历史行重新拉回、改写旧年分区, 无新信息。
    - 无数据的新增 symbol 不在返回值里 → fetcher 退回配置起点全量回填。
    """
    if not last_dates:
        return {}, {"dataset_last": None, "current": 0, "heal": 0, "stale": 0}
    last = {s: pd.Timestamp(d).normalize() for s, d in last_dates.items()}
    dataset_last = max(last.values())
    overlap = pd.Timedelta(days=overlap_days)
    dataset_start = str((dataset_last - overlap).date())
    starts: dict[str, str] = {}
    counts = {"dataset_last": str(dataset_last.date()), "current": 0, "heal": 0, "stale": 0}
    for symbol, ts in last.items():
        lag = (dataset_last - ts).days
        if lag > heal_days:
            starts[symbol] = dataset_start
            counts["stale"] += 1
        else:
            starts[symbol] = str((ts - overlap).date())
            counts["current" if lag <= overlap_days else "heal"] += 1
    return starts, counts


def _load_config() -> dict[str, Any]:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


class FmpPipeline:
    """FMP 数据管道。

    用法:
        pipeline = FmpPipeline()
        pipeline.run_dataset("us_acs_eod")
        pipeline.update_dataset("us_acs_eod")
        pipeline.update_all()
    """

    def __init__(self, config: dict[str, Any] | None = None):
        self.cfg = config or _load_config()
        self.storage = FmpStorage(_CACHE_ROOT)
        self.fetcher = FmpFetcher(_CACHE_ROOT)
        self._progress: dict | None = None

    @property
    def progress(self) -> dict:
        if self._progress is None:
            self._progress = self._load_progress()
        return self._progress

    # ── 核心方法 ───────────────────────────────────────────

    def run_dataset(
        self,
        name: str,
        years: list[int] | None = None,
        force: bool = False,
        replace: bool = False,
        incremental_start: str | None = None,
        incremental_starts: dict[str, str] | None = None,
    ) -> dict:
        """运行单个数据集的管道。"""
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "snapshot")
        snapshot_modes = {
            "snapshot",
            "reference_snapshot",
            "security_master_snapshot",
            "asset_list_snapshot",
            "profile_bulk_snapshot",
        }
        manifest_modes = {"symbol_eod", "symbol_event", "calendar_event", "sec_lifecycle"}
        dedup_keys = ds_cfg.get("dedup_keys")
        date_col = ds_cfg.get("date_col", "date")
        if mode in {"security_master_snapshot", "asset_list_snapshot", "profile_bulk_snapshot"}:
            replace = True
        write_mode = "replace" if replace else "merge"

        if ds_cfg.get("progress_contract") and not force:
            previous = self.progress.get("datasets", {}).get(name, {})
            previous_contract = previous.get("contract", {})
            if (
                previous.get("status") in {"RUNNING", "FAILED"}
                and previous_contract.get("endpoint") == ds_cfg.get("endpoint")
                and previous_contract.get("queryTo")
            ):
                ds_cfg["end_date"] = str(previous_contract["queryTo"])

        attempt_manifest: dict[str, Any] | None = None
        if mode in manifest_modes and (
            ds_cfg.get("emit_fetch_manifest")
            or ds_cfg.get("require_complete_universe")
        ):
            attempt_manifest = {
                "status": "RUNNING",
                "qualityStatus": "RUNNING",
                "attemptLevel": True,
                "dataset": name,
                "source": "fmp",
                "endpoint": ds_cfg.get("endpoint"),
                "requestedQueryFrom": (
                    incremental_start
                    or ds_cfg.get("start_date")
                    or f"{ds_cfg.get('start_year', 2005)}-01-01"
                ),
                "requestedQueryTo": ds_cfg.get("end_date") or date.today().isoformat(),
                "startedAt": datetime.now(UTC).isoformat(),
            }
            self.storage.save_json(
                attempt_manifest,
                name,
                "fetch_manifest.json",
            )
            if ds_cfg.get("progress_contract"):
                attempt_progress = self.progress.setdefault("datasets", {}).setdefault(
                    name,
                    {},
                )
                attempt_progress["attempt_previous_status"] = attempt_progress.get(
                    "status"
                )
                attempt_progress.update(
                    {
                        "status": "RUNNING",
                        "attempt_level": True,
                        "attempt_started_at": attempt_manifest["startedAt"],
                    }
                )
                attempt_progress.pop("finished_at", None)
                self._save_progress(self.progress)

        symbol_last_dates: dict[str, str] = {}
        if mode == "symbol_eod" and (
            ds_cfg.get("per_symbol_incremental")
            or ds_cfg.get("manifest_full_stats")
        ):
            symbol_last_dates = self.storage.get_symbol_last_dates(name, date_col)

        def skip_check(dataset: str, symbol: str) -> bool:
            if force:
                return False
            return self._is_symbol_done(dataset, symbol)

        total_rows = 0
        errors: dict[str, str] = {}
        pending_sidecars: dict[str, object] = {}
        universe_manifest: dict[str, Any] | None = None

        # 逐标的立刻落盘会让每个标的都把整年 parquet 读出来 concat 再写回 ——
        # 7869 个标的 × 74 万行就是 O(n^2), 日更一夜跑不完。改为攒批 flush。
        # 顺序不能反: 必须先落盘再 _mark_symbol_done, 否则中断后这批标的
        # 被当成已完成, 数据却没写进去。
        FLUSH_SYMBOLS = 200
        FLUSH_ROWS = 500_000
        batch_frames: list[pd.DataFrame] = []
        batch_symbols: list[str] = []
        batch_rows = 0

        def flush_batch() -> None:
            nonlocal batch_frames, batch_symbols, batch_rows, total_rows
            if not batch_frames:
                return
            frames, symbols, nrows = batch_frames, batch_symbols, batch_rows
            batch_frames, batch_symbols, batch_rows = [], [], 0
            merged = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
            saved = self.storage.save_by_year(
                merged, name, date_col, dedup_keys, write_mode=write_mode)
            total_rows += saved
            for sym in symbols:
                self._mark_symbol_done(name, sym, save=False)
            self._save_progress(self.progress)
            if universe_manifest is not None:
                self._checkpoint_manifest(name, universe_manifest)
            logger.info("%s: 落盘 %d 标的 / 新增 %d 行 (文件累计 %d 行)",
                        name, len(symbols), nrows, saved)

        def record_attempt_failure(exc: Exception) -> None:
            if attempt_manifest is None:
                return
            failed_at = datetime.now(UTC).isoformat()
            failure = dict(universe_manifest or attempt_manifest)
            failure.update(
                {
                    "status": "FAILED",
                    "qualityStatus": "FAILED",
                    "attemptLevel": universe_manifest is None,
                    "error": mask_key(str(exc)),
                    "failedAt": failed_at,
                    "finishedAt": failed_at,
                }
            )
            failure.pop("completedAt", None)
            self.storage.save_json(
                failure,
                name,
                "fetch_manifest.json",
            )
            if ds_cfg.get("progress_contract"):
                failed_progress = self.progress.setdefault(
                    "datasets",
                    {},
                ).setdefault(name, {})
                failed_progress.update(
                    {
                        "status": "FAILED",
                        "attempt_level": universe_manifest is None,
                        "attempt_error": failure["error"],
                        "finished_at": failed_at,
                    }
                )
                self._save_progress(self.progress)

        def iter_fetch_results():
            try:
                yield from self.fetcher.fetch(
                    name,
                    ds_cfg,
                    years=years,
                    skip_check=skip_check,
                    incremental_start=incremental_start,
                    incremental_starts=incremental_starts,
                    existing_symbols=symbol_last_dates,
                )
            except Exception as exc:
                record_attempt_failure(exc)
                raise

        try:
            for result in iter_fetch_results():
                pending_sidecars.update(result.metadata.get("sidecars", {}))
                if result.metadata.get("universe_manifest"):
                    universe_manifest = dict(result.metadata["universe_manifest"])
                    if ds_cfg.get("progress_contract"):
                        try:
                            self._prepare_symbol_progress(
                                name,
                                universe_manifest,
                                force=force,
                            )
                        except Exception as exc:
                            record_attempt_failure(exc)
                            raise
                    self._checkpoint_manifest(name, universe_manifest)
                selection_audit = result.metadata.get("selection_audit")
                selection_symbol = str(result.metadata.get("symbol", "")).strip().upper()
                if universe_manifest is not None and selection_audit and selection_symbol:
                    audits = universe_manifest.setdefault("symbolFetchAudit", {})
                    audits[selection_symbol] = dict(selection_audit)
                    self._refresh_sec_lifecycle_fetch_counters(universe_manifest)
                    self.progress.setdefault("datasets", {}).setdefault(name, {})[
                        "symbol_fetch_audit"
                    ] = audits
                source_bytes = result.metadata.get("source_bytes", {})
                if source_bytes:
                    try:
                        self._commit_sec_source_bytes(name, ds_cfg, source_bytes)
                    except Exception as exc:
                        symbol = str(result.metadata.get("symbol", ""))
                        message = mask_key(str(exc))
                        errors[symbol] = message
                        self._mark_symbol_error(name, symbol, message)
                        if universe_manifest is not None and symbol:
                            self._checkpoint_manifest(name, universe_manifest)
                        continue
                if result.df is None or result.df.empty:
                    if result.metadata.get("error"):
                        symbol = str(result.metadata["symbol"])
                        errors[symbol] = result.metadata["error"]
                        self._mark_symbol_error(name, symbol, result.metadata["error"])
                    elif result.metadata.get("empty") and result.metadata.get("symbol"):
                        self._mark_symbol_done(
                            name,
                            str(result.metadata["symbol"]),
                            empty=(
                                mode == "sec_lifecycle"
                                or not bool(result.metadata.get("had_existing_data"))
                            ),
                        )
                    if universe_manifest is not None and result.metadata.get("symbol"):
                        self._checkpoint_manifest(name, universe_manifest)
                    continue

                if mode in snapshot_modes:
                    filename = ds_cfg.get("storage_filename", "snapshot.parquet")
                    saved = self.storage.save(result.df, name, dedup_keys, filename=filename, write_mode=write_mode)
                    total_rows += saved
                    logger.info("%s snapshot: %d rows", name, saved)
                else:
                    sym = result.metadata.get("symbol", "")
                    batch_frames.append(result.df)
                    batch_rows += len(result.df)
                    if sym:
                        batch_symbols.append(sym)
                    if len(batch_symbols) >= FLUSH_SYMBOLS or batch_rows >= FLUSH_ROWS:
                        flush_batch()
        except BaseException:
            # 异常路径: 先把已拉到的这批落盘, 免得重跑时白打一遍 API;
            # 落盘本身再失败也不能掩盖原异常。
            try:
                flush_batch()
            except Exception:
                logger.exception("%s: 中断收尾落盘失败, 本批 %d 标的需重拉",
                                 name, len(batch_symbols))
            raise
        flush_batch()

        completion_error: str | None = None
        if universe_manifest is not None:
            universe = set(universe_manifest.get("universeSymbols", []))
            ds_progress = self.progress.get("datasets", {}).get(name, {})
            completed = set(ds_progress.get("completed_symbols", [])) & universe
            empty = set(ds_progress.get("empty_symbols", [])) & universe
            progress_errors = {
                str(symbol): str(message)
                for symbol, message in ds_progress.get("errors", {}).items()
                if symbol in universe
            }
            selector_cap_errors = sum(
                bool(
                    re.search(
                        r"(?:cap exceeded|> cap=|超过 .*_max|超过 .*max)",
                        message,
                    )
                )
                for message in progress_errors.values()
            )
            universe_manifest["capViolationCount"] = int(
                universe_manifest.get("capViolationCount", 0)
            ) + selector_cap_errors
            resolved = completed | empty
            unresolved = sorted(universe - resolved)
            required = set(universe_manifest.get("requiredSymbols", []))
            required_missing = sorted(required - completed)
            raw_missing: list[str] = []
            required_coverage_errors: dict[str, str] = {}
            lifecycle_gate_errors: list[str] = []
            if ds_cfg.get("manifest_full_stats"):
                required_finite_fields = tuple(
                    dict.fromkeys(
                        str(field).strip()
                        for field in ds_cfg.get("required_finite_fields", [])
                        if str(field).strip()
                    )
                )
                raw_stats = self.storage.get_symbol_stats(
                    name,
                    date_col,
                    finite_fields=required_finite_fields,
                )
                raw_symbols = set(raw_stats)
                raw_missing = sorted(completed - raw_symbols)
                universe_manifest.update(
                    {
                        "rawSymbolCount": len(raw_symbols),
                        "rawSymbols": sorted(raw_symbols),
                        "rawSymbolSha256": _symbol_set_sha256(raw_symbols),
                        "symbolStats": raw_stats,
                    }
                )
                start_required = ds_cfg.get("required_start_date")
                start_tolerance = int(ds_cfg.get("required_start_tolerance_days", 0))
                end_tolerance = int(ds_cfg.get("required_end_tolerance_days", 0))
                for symbol in sorted(required):
                    stats = raw_stats.get(symbol)
                    if not stats or int(stats.get("rows", 0)) <= 0:
                        required_coverage_errors[symbol] = "raw 无有效记录"
                        continue
                    problems: list[str] = []
                    coverage_fields = required_finite_fields or ("",)
                    for field in coverage_fields:
                        if field:
                            suffix = field[:1].upper() + field[1:]
                            rows_key = f"finite{suffix}Rows"
                            min_key = f"finite{suffix}MinDate"
                            max_key = f"finite{suffix}MaxDate"
                            if int(stats.get(rows_key, 0)) <= 0:
                                problems.append(f"{rows_key}=0")
                                continue
                        else:
                            min_key = "minDate"
                            max_key = "maxDate"

                        min_date = stats.get(min_key)
                        max_date = stats.get(max_key)
                        if min_date is None or max_date is None:
                            problems.append(f"{min_key}/{max_key} 缺失")
                            continue
                        if start_required:
                            latest_allowed_start = (
                                pd.Timestamp(start_required)
                                + pd.Timedelta(days=start_tolerance)
                            ).normalize()
                            if pd.Timestamp(min_date) > latest_allowed_start:
                                problems.append(
                                    f"{min_key}={min_date} > "
                                    f"{latest_allowed_start.date()}"
                                )
                        latest_required = (
                            pd.Timestamp(universe_manifest["queryTo"])
                            - pd.Timedelta(days=end_tolerance)
                        ).normalize()
                        if pd.Timestamp(max_date) < latest_required:
                            problems.append(
                                f"{max_key}={max_date} < {latest_required.date()}"
                            )
                    if problems:
                        required_coverage_errors[symbol] = "; ".join(problems)

            if mode == "sec_lifecycle":
                review_apply_errors: list[str] = []
                review_apply_audit: dict[str, Any] = {}
                try:
                    review_apply_audit = self._apply_sec_lifecycle_review_ledger(
                        name,
                        ds_cfg,
                    )
                except Exception as exc:
                    review_apply_errors.append(
                        f"review ledger apply failed: {mask_key(str(exc))}"
                    )
                lifecycle_stats = self._sec_lifecycle_manifest_stats(
                    name,
                    ds_cfg,
                    universe,
                    review_apply_errors=review_apply_errors,
                    selector_manifest=universe_manifest,
                )
                for key, value in review_apply_audit.items():
                    lifecycle_stats.setdefault(key, value)
                universe_manifest.update(lifecycle_stats)
                raw_symbols = set(lifecycle_stats.get("rawSymbols", []))
                raw_missing = sorted(completed - raw_symbols)
                required_coverage_errors.update(
                    {
                        str(symbol): str(message)
                        for symbol, message in lifecycle_stats.get(
                            "requiredCoverageErrors",
                            {},
                        ).items()
                    }
                )
                selector_audit_errors: list[str] = []
                fetch_audits = universe_manifest.get("symbolFetchAudit", {}) or {}
                audit_symbols = set(fetch_audits)
                missing_fetch_audit = sorted(resolved - audit_symbols)
                extra_fetch_audit = sorted(audit_symbols - universe)
                if missing_fetch_audit:
                    selector_audit_errors.append(
                        f"missing symbol fetch audit={missing_fetch_audit[:20]}"
                    )
                if extra_fetch_audit:
                    selector_audit_errors.append(
                        f"extra symbol fetch audit={extra_fetch_audit[:20]}"
                    )
                query_plans = universe_manifest.get("symbolQueryPlans", {}) or {}
                status_cap = int(ds_cfg.get("status_filings_max", 2))
                k_cap = int(ds_cfg.get("k_filings_max", 3))
                identity_cap = int(ds_cfg.get("identity_filings_max", 2))
                evidence_dir = (
                    self.storage.dataset_dir(name)
                    / str(ds_cfg.get("source_bytes_dir", "source_bytes")).strip()
                )
                for symbol, audit in sorted(fetch_audits.items()):
                    plan_sha = (query_plans.get(symbol) or {}).get("planSha256")
                    if audit.get("planSha256") != plan_sha:
                        selector_audit_errors.append(f"{symbol}: plan SHA mismatch")
                    planned = list(audit.get("plannedAccessions", ()))
                    downloaded = list(audit.get("downloadedAccessions", ()))
                    if planned != downloaded:
                        selector_audit_errors.append(
                            f"{symbol}: planned/downloaded accessions mismatch"
                        )
                    counts = audit.get("selectionCounts", {}) or {}
                    for tier, cap in (
                        ("status", status_cap),
                        ("issuer_notice", k_cap),
                        ("identity", identity_cap),
                    ):
                        if int(counts.get(tier, 0)) > cap:
                            selector_audit_errors.append(
                                f"{symbol}: {tier} cap exceeded"
                            )
                    evidence_shas = audit.get("downloadedSourceSha256", {}) or {}
                    if set(evidence_shas) != set(downloaded):
                        selector_audit_errors.append(
                            f"{symbol}: downloaded evidence SHA map mismatch"
                        )
                    for accession, sha in sorted(evidence_shas.items()):
                        if not re.fullmatch(r"[0-9a-f]{64}", str(sha)):
                            selector_audit_errors.append(
                                f"{symbol}:{accession}: invalid evidence SHA"
                            )
                            continue
                        evidence_path = evidence_dir / f"{sha}.txt"
                        if not evidence_path.is_file():
                            selector_audit_errors.append(
                                f"{symbol}:{accession}: missing evidence bytes"
                            )
                        elif hashlib.sha256(evidence_path.read_bytes()).hexdigest() != sha:
                            selector_audit_errors.append(
                                f"{symbol}:{accession}: evidence SHA mismatch"
                            )
                    metadata_shas = (
                        audit.get("downloadedFilingMetadataSha256", {}) or {}
                    )
                    resolution_errors, _, _ = (
                        self._sec_document_resolution_audit_errors(
                            name,
                            ds_cfg,
                            symbol=symbol,
                            audit=audit,
                            downloaded=set(downloaded),
                            source_shas=evidence_shas,
                            metadata_shas=metadata_shas,
                        )
                    )
                    selector_audit_errors.extend(resolution_errors)
                universe_manifest["selectorAuditErrors"] = selector_audit_errors
                universe_manifest["symbolFetchAuditSha256"] = _json_sha256(fetch_audits)
                lifecycle_gate_errors.extend(selector_audit_errors)
                review_required = int(lifecycle_stats.get("reviewRequiredCount", 0))
                if review_required:
                    lifecycle_gate_errors.append(
                        f"review_required={review_required}"
                    )
                lifecycle_gate_errors.extend(
                    str(value)
                    for value in lifecycle_stats.get("gateErrors", [])
                )

            empty_blockers = sorted(empty) if not ds_cfg.get("allow_empty_symbols") else []
            manifest_status = (
                "PASS"
                if not progress_errors
                and not unresolved
                and not required_missing
                and not raw_missing
                and not required_coverage_errors
                and not empty_blockers
                and not lifecycle_gate_errors
                else "FAILED"
            )
            finished_at = datetime.now(UTC).isoformat()
            universe_manifest.update(
                {
                    "status": manifest_status,
                    "qualityStatus": (
                        "PASS_WITH_EMPTY"
                        if manifest_status == "PASS" and empty
                        else manifest_status
                    ),
                    "completedSymbols": sorted(completed),
                    "emptySymbols": sorted(empty),
                    "errorSymbols": progress_errors,
                    "unresolvedSymbols": unresolved,
                    "requiredMissing": required_missing,
                    "rawMissingCompletedSymbols": raw_missing,
                    "requiredCoverageErrors": required_coverage_errors,
                    "resolvedCount": len(resolved),
                    "completedCount": len(completed),
                    "emptyCount": len(empty),
                    "errorCount": len(progress_errors),
                    "lifecycleGateErrors": lifecycle_gate_errors,
                    "finishedAt": finished_at,
                }
            )
            if manifest_status == "PASS":
                universe_manifest["completedAt"] = finished_at
            pending_sidecars["fetch_manifest.json"] = universe_manifest
            ds_progress["status"] = manifest_status
            ds_progress["finished_at"] = finished_at
            ds_progress["completed_count"] = len(completed)
            ds_progress["empty_count"] = len(empty)
            ds_progress["error_count"] = len(progress_errors)
            self._save_progress(self.progress)
            if ds_cfg.get("require_complete_universe") and manifest_status != "PASS":
                completion_error = (
                    f"{name} universe gate FAIL: errors={len(progress_errors)} "
                    f"unresolved={len(unresolved)} required_missing={required_missing} "
                    f"raw_missing={len(raw_missing)} coverage={required_coverage_errors} "
                    f"lifecycle={lifecycle_gate_errors}"
                )

        for filename, payload in sorted(pending_sidecars.items()):
            self.storage.save_json(payload, name, filename)
            logger.info("%s sidecar: %s", name, filename)

        if errors:
            logger.warning("%s: %d 个 symbol 错误", name, len(errors))

        try:
            self._register_declaration(name, ds_cfg)
        except Exception as exc:
            if mode == "sec_lifecycle" and universe_manifest is not None:
                failed_at = datetime.now(UTC).isoformat()
                registration_error = (
                    "raw_registry_registration_failed: " + mask_key(str(exc))
                )
                failed_manifest = dict(universe_manifest)
                lifecycle_errors = list(
                    failed_manifest.get("lifecycleGateErrors", [])
                )
                lifecycle_errors.append(registration_error)
                failed_manifest.update(
                    {
                        "status": "FAILED",
                        "qualityStatus": "FAILED",
                        "lifecycleGateErrors": lifecycle_errors,
                        "rawRegistryStatus": "FAILED",
                        "rawRegistryError": registration_error,
                        "failedAt": failed_at,
                        "finishedAt": failed_at,
                    }
                )
                failed_manifest.pop("completedAt", None)
                self.storage.save_json(
                    failed_manifest,
                    name,
                    "fetch_manifest.json",
                )
                ds_progress = self.progress.setdefault("datasets", {}).setdefault(
                    name,
                    {},
                )
                ds_progress.update(
                    {
                        "status": "FAILED",
                        "raw_registry_error": registration_error,
                        "finished_at": failed_at,
                    }
                )
                self._save_progress(self.progress)
            raise RuntimeError(
                f"{name} raw_registry 注册失败: {mask_key(str(exc))}"
            ) from exc
        if completion_error:
            raise RuntimeError(completion_error)
        return {"dataset": name, "rows": total_rows, "errors": len(errors)}

    def update_dataset(self, name: str) -> dict:
        """增量更新: 检测缺失数据，最小化拉取量 + schema 一致性检查。"""
        ds_cfg = self.resolve_dataset_config(name)
        mode = ds_cfg.get("mode", "snapshot")

        if mode in {"security_master_snapshot", "asset_list_snapshot", "profile_bulk_snapshot"}:
            return self.run_dataset(name, force=True, replace=True)
        if mode == "snapshot":
            return self.run_dataset(name, force=True)
        if mode == "exchange_calendar":
            logger.info("%s: 稀疏例外表执行完整刷新", name)
            return self.run_dataset(name, force=True, replace=True)
        if mode == "sec_lifecycle":
            # 完整查询范围和 candidate SHA 属于中继契约；FAILED/RUNNING 时
            # run_dataset 会冻结 queryTo 并只重试未完成 symbol。绝不 replace 旧证据。
            return self.run_dataset(name)

        if mode == "symbol_eod" and ds_cfg.get("per_symbol_incremental"):
            date_col = ds_cfg.get("date_col", "date")
            overlap_days = int(
                ds_cfg.get(
                    "update_overlap_days",
                    self.cfg.get("update", {}).get("overlap_days", 5),
                )
            )
            last_dates = self.storage.get_symbol_last_dates(name, date_col)
            if not last_dates:
                logger.info("%s: 无逐标的缓存水位, 执行全量拉取", name)
                return self.run_dataset(name)
            symbol_starts = {
                symbol: str(
                    (
                        pd.Timestamp(last_date) - pd.Timedelta(days=overlap_days)
                    ).date()
                )
                for symbol, last_date in last_dates.items()
            }
            logger.info(
                "%s: %d 个存量 symbol 逐标的回看 %d 自然日；新增 symbol 从配置起点全量回填",
                name,
                len(symbol_starts),
                overlap_days,
            )
            return self.run_dataset(
                name,
                force=True,
                incremental_starts=symbol_starts,
            )

        if mode == "symbol_mkt_cap" and ds_cfg.get("per_symbol_incremental"):
            # 数据集级水位 (下方通用分支) 会被一次中断的部分运行推前, 其余标的从此不再回看:
            # 2026-07-10..08-27 曾因此缺 3,064 只 (约 1,200 只的部分运行把水位推到 08-27)。
            # 逐标的水位让漏掉的标的下一轮自动补齐。
            date_col = ds_cfg.get("date_col", "date")
            overlap_days = int(
                ds_cfg.get(
                    "update_overlap_days",
                    self.cfg.get("update", {}).get("overlap_days", 5),
                )
            )
            last_dates = self.storage.get_symbol_last_dates(name, date_col)
            if not last_dates:
                logger.info("%s: 无逐标的缓存水位, 执行全量拉取", name)
                return self.run_dataset(name)
            symbol_starts, counts = per_symbol_heal_starts(
                last_dates,
                overlap_days=overlap_days,
                heal_days=int(ds_cfg.get("per_symbol_heal_days", 180)),
            )
            logger.info(
                "%s: 逐标的水位 (数据集最新 %s) —— 正常 %d / 自愈回看 %d / 久未更新按数据集水位 %d; "
                "无数据的新增 symbol 从配置起点全量回填",
                name,
                counts["dataset_last"],
                counts["current"],
                counts["heal"],
                counts["stale"],
            )
            return self.run_dataset(
                name,
                force=True,
                incremental_starts=symbol_starts,
            )

        cached_years = self.storage.get_cached_years(name)
        if cached_years:
            schemas = {}
            for y in cached_years:
                info = self.storage.get_schema_info(name, y)
                if info:
                    schemas[y] = info["col_count"]
            col_counts = set(schemas.values())
            if len(col_counts) > 1:
                logger.warning(
                    "%s: Schema 不一致! 列数分布: %s → 建议 --force --replace 重拉",
                    name, {y: c for y, c in schemas.items() if c != max(col_counts)})

        date_col = ds_cfg.get("date_col", "date")
        incremental_start = None
        last_date = self.storage.get_last_date(name, date_col) if date_col else None
        if last_date:
            overlap_days = int(
                ds_cfg.get(
                    "update_overlap_days",
                    self.cfg.get("update", {}).get("overlap_days", 5),
                )
            )
            incremental_start = str((pd.Timestamp(last_date) - timedelta(days=overlap_days)).date())
            logger.info("%s: 增量从 %s 起步 (%d 自然日回看, last_date=%s)",
                        name, incremental_start, overlap_days, last_date)

        if not incremental_start and not cached_years:
            logger.info("%s: 无缓存数据, 执行全量拉取", name)
            return self.run_dataset(name)

        if not incremental_start:
            logger.info("%s: 已是最新", name)
            self._register_declaration(name, ds_cfg)
            return {"dataset": name, "rows": 0, "status": "up_to_date"}

        logger.info("%s: 增量更新 from=%s", name, incremental_start)
        return self.run_dataset(name, force=True, incremental_start=incremental_start)

    def update_all(self, exclude: set[str] | None = None) -> dict:
        """增量更新全部数据集。"""
        exclude = exclude or set()
        results = []
        for name in self._dataset_update_order():
            if name in exclude:
                logger.info("跳过: %s", name)
                continue
            logger.info("→ %s", name)
            result = self.update_dataset(name)
            results.append(result)
        return {"datasets": results}

    def _dataset_update_order(self) -> list[str]:
        """按 depends_on 拓扑排序；未知依赖与环依赖均 fail-closed。"""
        datasets = self.cfg.get("datasets", {})
        state: dict[str, int] = {}
        ordered: list[str] = []

        def visit(name: str, stack: tuple[str, ...]) -> None:
            if name not in datasets:
                raise ValueError(f"FMP dataset 未知依赖: {name}")
            marker = state.get(name, 0)
            if marker == 2:
                return
            if marker == 1:
                cycle = " -> ".join((*stack, name))
                raise ValueError(f"FMP dataset depends_on 存在环: {cycle}")
            state[name] = 1
            for dependency in datasets[name].get("depends_on", []):
                visit(str(dependency), (*stack, name))
            state[name] = 2
            ordered.append(name)

        for dataset in sorted(datasets):
            visit(dataset, ())
        return ordered

    def clean_dataset(self, name: str, years: list[int] | None = None, progress_only: bool = False) -> dict:
        """清除数据集缓存文件和进度标记。"""
        cleaned_files = 0
        if not progress_only:
            d = _CACHE_ROOT / name
            if years:
                for y in years:
                    if self.storage.delete_year(name, y):
                        cleaned_files += 1
            elif d.exists():
                for f in d.glob("*.parquet"):
                    f.unlink()
                    cleaned_files += 1

        cleaned_progress = False
        if name in self.progress.get("datasets", {}):
            del self.progress["datasets"][name]
            self._save_progress(self.progress)
            cleaned_progress = True

        return {"cleaned_files": cleaned_files, "cleaned_progress": cleaned_progress}

    def append_lifecycle_review(
        self,
        *,
        dataset: str,
        symbol: str,
        source_accession: str,
        event_type: str,
        source_sha256: str,
        decision: str,
        reviewer: str,
        reviewed_at_utc: str,
        rationale: str,
        effective_suspend_date: str | None = None,
        security_title: str | None = None,
        security_type: str | None = None,
    ) -> dict[str, Any]:
        """显式人工输入一条 lifecycle 裁定；代码不生成或猜测业务决定。"""
        from data.pipeline.sources.fmp.lifecycle import (
            apply_lifecycle_review_ledger,
            build_lifecycle_review_entry,
            parse_lifecycle_review_ledger,
        )

        ds_cfg = self.resolve_dataset_config(dataset)
        if ds_cfg.get("mode") != "sec_lifecycle":
            raise ValueError(f"{dataset} 不是 sec_lifecycle 数据集")
        ledger_filename = self._review_ledger_filename(ds_cfg)
        ledger_path = self.storage.dataset_dir(dataset) / ledger_filename
        ledger_bytes = ledger_path.read_bytes() if ledger_path.is_file() else None
        existing_entries, _ = parse_lifecycle_review_ledger(ledger_bytes)

        frames = self._load_sec_lifecycle_frames(dataset)
        records = (
            pd.concat(frames.values(), ignore_index=True, sort=False).to_dict("records")
            if frames
            else []
        )
        normalized_records, _ = apply_lifecycle_review_ledger(records, ledger_bytes)
        requested_key = (
            str(symbol).strip().upper(),
            str(source_accession).strip(),
            str(event_type).strip(),
            str(source_sha256).strip().lower(),
        )
        matches = [
            record
            for record in normalized_records
            if (
                str(record.get("symbol") or "").strip().upper(),
                str(record.get("source_accession") or "").strip(),
                str(record.get("event_type") or "").strip(),
                str(record.get("source_sha256") or "").strip().lower(),
            )
            == requested_key
        ]
        if len(matches) != 1:
            raise RuntimeError(
                f"人工裁定 exact key 必须唯一命中一条 raw parser 记录，实际 {len(matches)}"
            )
        if requested_key in existing_entries:
            raise RuntimeError(
                "人工裁定 exact key 已存在；append-only 账本禁止覆盖或 last-write-wins"
            )
        entry = build_lifecycle_review_entry(
            matches[0],
            decision=decision,
            reviewer=reviewer,
            reviewed_at_utc=reviewed_at_utc,
            rationale=rationale,
            effective_suspend_date=effective_suspend_date,
            security_title=security_title,
            security_type=security_type,
        )
        expected_ledger_sha = hashlib.sha256(ledger_bytes or b"").hexdigest()
        self.storage.append_jsonl(
            entry,
            dataset,
            ledger_filename,
            expected_existing_sha256=expected_ledger_sha,
        )
        committed_bytes = ledger_path.read_bytes()
        committed_entries, ledger_sha = parse_lifecycle_review_ledger(committed_bytes)
        if requested_key not in committed_entries:
            raise RuntimeError("人工裁定追加后 exact key 复验失败")
        return {
            "dataset": dataset,
            "ledgerFilename": ledger_filename,
            "ledgerSha256": ledger_sha,
            "entrySha256": entry["entry_sha256"],
            "entryCount": len(committed_entries),
        }

    @staticmethod
    def _review_ledger_filename(ds_cfg: dict[str, Any]) -> str:
        filename = str(
            ds_cfg.get("review_ledger_filename", "review_ledger.jsonl")
        ).strip()
        if not filename or Path(filename).name != filename or not filename.endswith(".jsonl"):
            raise ValueError(f"非法 review_ledger_filename: {filename!r}")
        return filename

    def _load_sec_lifecycle_frames(self, dataset: str) -> dict[int, pd.DataFrame]:
        frames: dict[int, pd.DataFrame] = {}
        for year in self.storage.get_cached_years(dataset):
            path = self.storage.cache_root / dataset / f"{year}.parquet"
            frames[year] = pd.read_parquet(path)
        return frames

    def _apply_sec_lifecycle_review_ledger(
        self,
        dataset: str,
        ds_cfg: dict[str, Any],
    ) -> dict[str, Any]:
        """以 append-only ledger 重建 final 事件字段，并原子替换受影响分区。"""
        from data.pipeline.sources.fmp.lifecycle import (
            apply_lifecycle_review_ledger,
        )

        ledger_filename = self._review_ledger_filename(ds_cfg)
        ledger_path = self.storage.dataset_dir(dataset) / ledger_filename
        ledger_bytes = ledger_path.read_bytes() if ledger_path.is_file() else None
        frames = self._load_sec_lifecycle_frames(dataset)
        if not frames:
            _, audit = apply_lifecycle_review_ledger([], ledger_bytes)
            return {"reviewLedgerFilename": ledger_filename, **audit}

        partition_col = "__raw_partition_year"
        combined_parts: list[pd.DataFrame] = []
        for year, frame in frames.items():
            part = frame.copy()
            if partition_col in part.columns:
                raise RuntimeError(f"raw lifecycle 含保留列冲突: {partition_col}")
            part[partition_col] = year
            combined_parts.append(part)
        combined = pd.concat(combined_parts, ignore_index=True, sort=False)
        resolved_records, audit = apply_lifecycle_review_ledger(
            combined.to_dict("records"),
            ledger_bytes,
        )
        resolved = pd.DataFrame.from_records(resolved_records)
        if partition_col not in resolved.columns:
            raise RuntimeError("审核账本应用后丢失 raw partition identity")

        rewritten_years: list[int] = []
        for year, original in frames.items():
            updated = resolved.loc[resolved[partition_col].eq(year)].drop(
                columns=[partition_col]
            )
            updated = updated.reset_index(drop=True)
            desired_columns = [
                *original.columns,
                *(column for column in updated.columns if column not in original.columns),
            ]
            updated = updated.reindex(columns=desired_columns)
            original_identity = original.to_json(
                orient="split",
                date_format="iso",
                date_unit="ns",
                index=False,
                default_handler=str,
            )
            updated_identity = updated.to_json(
                orient="split",
                date_format="iso",
                date_unit="ns",
                index=False,
                default_handler=str,
            )
            if original_identity == updated_identity:
                continue
            self.storage.save(
                updated,
                dataset,
                ds_cfg.get("dedup_keys"),
                year=year,
                write_mode="replace",
            )
            rewritten_years.append(year)
        return {
            "reviewLedgerFilename": ledger_filename,
            **audit,
            "reviewRewrittenYears": rewritten_years,
        }

    def _commit_sec_source_bytes(
        self,
        dataset: str,
        ds_cfg: dict[str, Any],
        evidence: dict[str, bytes],
    ) -> int:
        """以 content-addressed、write-once 方式提交 SEC 原文证据。"""
        directory_name = str(ds_cfg.get("source_bytes_dir", "source_bytes")).strip()
        if not directory_name or Path(directory_name).name != directory_name:
            raise ValueError(f"非法 source_bytes_dir: {directory_name!r}")
        evidence_dir = self.storage.dataset_dir(dataset) / directory_name
        evidence_dir.mkdir(parents=True, exist_ok=True)
        committed = 0
        for declared_sha, body in sorted(evidence.items()):
            sha = str(declared_sha).strip().lower()
            if not re.fullmatch(r"[0-9a-f]{64}", sha):
                raise ValueError(f"非法 SEC source SHA: {declared_sha!r}")
            if not isinstance(body, bytes) or not body:
                raise ValueError(f"SEC source {sha} 必须是非空 bytes")
            actual_sha = hashlib.sha256(body).hexdigest()
            if actual_sha != sha:
                raise ValueError(f"SEC source SHA 声明不一致: {sha} != {actual_sha}")
            path = evidence_dir / f"{sha}.txt"
            if path.exists():
                existing = path.read_bytes()
                if hashlib.sha256(existing).hexdigest() != sha or existing != body:
                    raise RuntimeError(
                        f"既有 SEC content-addressed 证据与 SHA 不一致，拒绝覆盖: {path}"
                    )
                continue

            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
            tmp = evidence_dir / f".{sha}.{os.getpid()}.{stamp}.tmp"
            with tmp.open("xb") as handle:
                handle.write(body)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(tmp, path)
                committed += 1
            except FileExistsError:
                existing = path.read_bytes()
                if hashlib.sha256(existing).hexdigest() != sha or existing != body:
                    raise RuntimeError(
                        f"并发提交的 SEC 证据冲突，拒绝覆盖: {path}"
                    ) from None
            finally:
                tmp.unlink(missing_ok=True)
        return committed

    def _sec_document_resolution_audit_errors(
        self,
        dataset: str,
        ds_cfg: dict[str, Any],
        *,
        symbol: str,
        audit: dict[str, Any],
        downloaded: set[str],
        source_shas: dict[str, Any],
        metadata_shas: dict[str, Any],
    ) -> tuple[list[str], set[str], set[str]]:
        """离线重放逐 accession resolver，并复验 index/primary 两套 bytes。"""
        errors: list[str] = []
        resolver_shas: set[str] = set()
        primary_shas: set[str] = set()
        resolutions = audit.get("documentResolutionAudit", {}) or {}
        if not isinstance(resolutions, dict) or set(resolutions) != downloaded:
            errors.append(f"{symbol}: document resolution audit mismatch")
            resolutions = {}

        def audit_int(value: Any, *, label: str) -> int:
            try:
                parsed = int(value)
            except (TypeError, ValueError):
                errors.append(f"{symbol}: invalid integer audit field={label}")
                return -1
            return parsed

        primary_requests = audit_int(
            audit.get("secPrimaryDocumentRequestCount", -1),
            label="secPrimaryDocumentRequestCount",
        )
        resolver_requests = audit_int(
            audit.get("secResolverIndexRequestCount", -1),
            label="secResolverIndexRequestCount",
        )
        total_requests = audit_int(
            audit.get("secBytesRequestCount", -1),
            label="secBytesRequestCount",
        )
        fallback_count = sum(
            isinstance(value, dict)
            and value.get("resolutionMethod") == "sec_filing_index_seq1"
            for value in resolutions.values()
        )
        if primary_requests != len(downloaded):
            errors.append(f"{symbol}: primary request/download count mismatch")
        if resolver_requests != fallback_count:
            errors.append(f"{symbol}: resolver request/audit count mismatch")
        if total_requests != primary_requests + resolver_requests:
            errors.append(f"{symbol}: SEC request counter equation mismatch")

        directory_name = str(ds_cfg.get("source_bytes_dir", "source_bytes")).strip()
        evidence_dir = self.storage.dataset_dir(dataset) / directory_name
        expected_resolver_version = str(
            ds_cfg.get("document_url_resolver_version") or ""
        ).strip()
        required_resolution_keys = {
            "resolutionMethod",
            "documentUrlResolverVersion",
            "providerIndexUrl",
            "providerMetadataSha256",
            "resolverIndexSha256",
            "resolverIndexBytesRelpath",
            "resolverIndexByteCount",
            "officialCik",
            "archiveCik",
            "officialAccession",
            "officialFilingDate",
            "seq",
            "type",
            "documentName",
            "resolvedPrimaryUrl",
            "primarySha256",
            "primaryBytesRelpath",
            "primaryByteCount",
        }
        for accession, resolution in sorted(resolutions.items()):
            prefix = f"{symbol}:{accession}"
            if not isinstance(resolution, dict):
                errors.append(f"{prefix}: resolution audit must be an object")
                continue
            missing_keys = sorted(required_resolution_keys - set(resolution))
            if missing_keys:
                errors.append(f"{prefix}: resolution audit missing={missing_keys}")
                continue
            if str(resolution.get("officialAccession") or "") != accession:
                errors.append(
                    f"{prefix}: resolution map key/official accession mismatch"
                )
            if (
                str(resolution.get("documentUrlResolverVersion") or "")
                != expected_resolver_version
            ):
                errors.append(f"{prefix}: resolver version mismatch")
            if (
                str(resolution.get("providerMetadataSha256") or "")
                != str(metadata_shas.get(accession) or "")
            ):
                errors.append(f"{prefix}: provider metadata SHA mismatch")
            primary_sha = str(resolution.get("primarySha256") or "")
            if primary_sha != str(source_shas.get(accession) or ""):
                errors.append(f"{prefix}: primary/source SHA mismatch")
            expected_primary_relpath = (
                f"{directory_name}/{primary_sha}.txt" if primary_sha else ""
            )
            if resolution.get("primaryBytesRelpath") != expected_primary_relpath:
                errors.append(f"{prefix}: primary relpath mismatch")
            if not re.fullmatch(r"[0-9a-f]{64}", primary_sha):
                errors.append(f"{prefix}: invalid primary SHA")
            else:
                primary_shas.add(primary_sha)
                primary_path = evidence_dir / f"{primary_sha}.txt"
                if not primary_path.is_file():
                    errors.append(f"{prefix}: missing primary bytes")
                else:
                    primary_body = primary_path.read_bytes()
                    if hashlib.sha256(primary_body).hexdigest() != primary_sha:
                        errors.append(f"{prefix}: primary SHA mismatch")
                    if audit_int(
                        resolution.get("primaryByteCount", -1),
                        label=f"{accession}.primaryByteCount",
                    ) != len(primary_body):
                        errors.append(f"{prefix}: primary byte count mismatch")

            method = str(resolution.get("resolutionMethod") or "")
            if method == "fmp_final_link":
                if (
                    resolution.get("resolverIndexSha256") is not None
                    or resolution.get("resolverIndexBytesRelpath") is not None
                    or audit_int(
                        resolution.get("resolverIndexByteCount", -1),
                        label=f"{accession}.resolverIndexByteCount",
                    )
                    != 0
                    or resolution.get("seq") is not None
                ):
                    errors.append(f"{prefix}: direct path carries resolver evidence")
                try:
                    replayed_direct = _audit_direct_sec_document(
                        {
                            "accessionNumber": resolution.get("officialAccession"),
                            "cik": resolution.get("officialCik"),
                            "filingDate": resolution.get("officialFilingDate"),
                            "formType": resolution.get("type"),
                            "finalLink": resolution.get("resolvedPrimaryUrl"),
                        },
                        str(resolution.get("resolvedPrimaryUrl") or ""),
                    )
                except Exception as exc:
                    errors.append(
                        f"{prefix}: direct audit replay failed: {mask_key(str(exc))}"
                    )
                    continue
                for key, replayed_value in replayed_direct.items():
                    if resolution.get(key) != replayed_value:
                        errors.append(f"{prefix}: direct replay {key} mismatch")
                continue
            if method != "sec_filing_index_seq1":
                errors.append(f"{prefix}: unknown resolution method={method!r}")
                continue

            resolver_sha = str(resolution.get("resolverIndexSha256") or "")
            expected_resolver_relpath = (
                f"{directory_name}/{resolver_sha}.txt" if resolver_sha else ""
            )
            if resolution.get("resolverIndexBytesRelpath") != expected_resolver_relpath:
                errors.append(f"{prefix}: resolver index relpath mismatch")
            if not re.fullmatch(r"[0-9a-f]{64}", resolver_sha):
                errors.append(f"{prefix}: invalid resolver index SHA")
                continue
            resolver_shas.add(resolver_sha)
            resolver_path = evidence_dir / f"{resolver_sha}.txt"
            if not resolver_path.is_file():
                errors.append(f"{prefix}: missing resolver index bytes")
                continue
            resolver_body = resolver_path.read_bytes()
            if hashlib.sha256(resolver_body).hexdigest() != resolver_sha:
                errors.append(f"{prefix}: resolver index SHA mismatch")
                continue
            if audit_int(
                resolution.get("resolverIndexByteCount", -1),
                label=f"{accession}.resolverIndexByteCount",
            ) != len(resolver_body):
                errors.append(f"{prefix}: resolver index byte count mismatch")
            try:
                replayed = _resolve_sec_primary_document_from_index(
                    {
                        "accessionNumber": resolution.get("officialAccession"),
                        "cik": resolution.get("officialCik"),
                        "filingDate": resolution.get("officialFilingDate"),
                        "formType": resolution.get("type"),
                        "link": resolution.get("providerIndexUrl"),
                    },
                    str(resolution.get("providerIndexUrl") or ""),
                    resolver_body,
                )
            except Exception as exc:
                errors.append(
                    f"{prefix}: resolver replay failed: {mask_key(str(exc))}"
                )
                continue
            for key, replayed_value in replayed.items():
                if resolution.get(key) != replayed_value:
                    errors.append(f"{prefix}: resolver replay {key} mismatch")
        return errors, resolver_shas, primary_shas

    def _sec_lifecycle_manifest_stats(
        self,
        dataset: str,
        ds_cfg: dict[str, Any],
        universe: set[str],
        *,
        review_apply_errors: list[str] | None = None,
        selector_manifest: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """从已提交 parquet 与 SEC bytes 重算 lifecycle 正式门禁。"""
        from data.pipeline.sources.fmp.lifecycle import (
            EXTRACTION_RULE_VERSION,
            PARSER_AUDIT_FIELDS,
            REVIEW_AUDIT_FIELDS,
            parse_lifecycle_review_ledger,
        )

        required_fields = {
            str(value).strip()
            for value in ds_cfg.get("required_raw_fields", ())
            if str(value).strip()
        }
        audit_fields = required_fields | {
            "source_bytes_relpath",
            "filing_metadata_sha256",
            "document_selection_rule_version",
            "document_selection_plan_sha256",
            "selection_tier",
            "selection_rank",
            *PARSER_AUDIT_FIELDS,
            *REVIEW_AUDIT_FIELDS,
        }
        frames: list[pd.DataFrame] = []
        schema_errors: list[str] = []
        for year in self.storage.get_cached_years(dataset):
            schema = self.storage.get_schema_info(dataset, year)
            if not schema:
                schema_errors.append(f"{year}.parquet schema 不可读")
                continue
            available = set(schema.get("columns", []))
            missing = sorted(audit_fields - available)
            if missing:
                schema_errors.append(f"{year}.parquet 缺字段 {missing}")
                continue
            path = self.storage.cache_root / dataset / f"{year}.parquet"
            frames.append(pd.read_parquet(path, columns=sorted(audit_fields)))

        expected_statuses = {
            "exit_candidate",
            "no_exit",
            "pit_warning",
            "review_required",
            "non_common",
        }
        gate_errors = [*schema_errors, *(review_apply_errors or [])]
        if frames:
            selector_events = pd.concat(frames, ignore_index=True, sort=False)
            selector_events["symbol"] = (
                selector_events["symbol"]
                .fillna("")
                .astype(str)
                .str.strip()
                .str.upper()
            )
            events = selector_events.loc[
                selector_events["symbol"].isin(universe)
            ].copy()
        else:
            selector_events = pd.DataFrame(columns=sorted(audit_fields))
            events = selector_events.copy()

        dedup_keys = ["symbol", "source_accession", "event_type"]
        duplicate_count = int(events.duplicated(dedup_keys, keep=False).sum())
        if duplicate_count:
            gate_errors.append(f"raw duplicate event rows={duplicate_count}")
            events = events.drop_duplicates(dedup_keys, keep="last")

        selector_raw_gate_errors: list[str] = []
        expected_event_keys: set[tuple[str, str, str]] = set()
        planned_filings_by_symbol: dict[str, dict[str, dict[str, Any]]] = {}
        resolver_index_shas: set[str] = set()
        downloaded_primary_shas: set[str] = set()

        def audit_text(value: Any) -> str:
            if value is None:
                return ""
            try:
                if pd.isna(value):
                    return ""
            except (TypeError, ValueError):
                pass
            return str(value).strip()

        if selector_manifest is not None:
            selector_version = str(
                selector_manifest.get("selectorVersion") or ""
            ).strip()
            query_plans = selector_manifest.get("symbolQueryPlans", {}) or {}
            fetch_audits = selector_manifest.get("symbolFetchAudit", {}) or {}
            if not selector_version:
                selector_raw_gate_errors.append("current selectorVersion missing")
            resolver_version = str(
                selector_manifest.get("documentUrlResolverVersion") or ""
            ).strip()
            selector_resolver_version = str(
                (selector_manifest.get("selectorConfig", {}) or {}).get(
                    "document_url_resolver_version"
                )
                or ""
            ).strip()
            configured_resolver_version = str(
                ds_cfg.get("document_url_resolver_version") or ""
            ).strip()
            if (
                not resolver_version
                or resolver_version != selector_resolver_version
                or resolver_version != configured_resolver_version
            ):
                selector_raw_gate_errors.append(
                    "current document URL resolver version mismatch"
                )
            audit_primary_requests = sum(
                int(value.get("secPrimaryDocumentRequestCount", 0))
                for value in fetch_audits.values()
            )
            audit_resolver_requests = sum(
                int(value.get("secResolverIndexRequestCount", 0))
                for value in fetch_audits.values()
            )
            audit_total_requests = sum(
                int(value.get("secBytesRequestCount", 0))
                for value in fetch_audits.values()
            )
            audit_resolution_count = sum(
                len(value.get("documentResolutionAudit", {}) or {})
                for value in fetch_audits.values()
            )
            manifest_counter_values = {
                "secPrimaryDocumentRequestCount": audit_primary_requests,
                "secResolverIndexRequestCount": audit_resolver_requests,
                "secBytesRequestCount": audit_total_requests,
                "secDocumentResolutionAuditCount": audit_resolution_count,
            }
            for field, expected_value in manifest_counter_values.items():
                if int(selector_manifest.get(field, -1)) != expected_value:
                    selector_raw_gate_errors.append(
                        f"current manifest {field} mismatch"
                    )
            if audit_total_requests != audit_primary_requests + audit_resolver_requests:
                selector_raw_gate_errors.append(
                    "current manifest SEC request counter equation mismatch"
                )
            for symbol in sorted(universe):
                audit = fetch_audits.get(symbol)
                if not isinstance(audit, dict):
                    selector_raw_gate_errors.append(
                        f"{symbol}: current symbol fetch audit missing"
                    )
                    continue
                if str(audit.get("selectorVersion") or "") != selector_version:
                    selector_raw_gate_errors.append(
                        f"{symbol}: current selector version mismatch"
                    )
                plan_sha = str((query_plans.get(symbol) or {}).get("planSha256") or "")
                if not plan_sha or str(audit.get("planSha256") or "") != plan_sha:
                    selector_raw_gate_errors.append(
                        f"{symbol}: current plan SHA mismatch"
                    )

                planned_by_accession: dict[str, dict[str, Any]] = {}
                planned_rows = audit.get("plannedFilings", [])
                if not isinstance(planned_rows, list):
                    selector_raw_gate_errors.append(
                        f"{symbol}: plannedFilings must be a list"
                    )
                    planned_rows = []
                for filing in planned_rows:
                    if not isinstance(filing, dict):
                        selector_raw_gate_errors.append(
                            f"{symbol}: malformed planned filing"
                        )
                        continue
                    filing_accession = str(filing.get("accession") or "").strip()
                    if not filing_accession:
                        selector_raw_gate_errors.append(
                            f"{symbol}: planned filing missing accession"
                        )
                        continue
                    if filing_accession in planned_by_accession:
                        selector_raw_gate_errors.append(
                            f"{symbol}:{filing_accession}: duplicate planned filing"
                        )
                        continue
                    planned_by_accession[filing_accession] = filing
                planned_filings_by_symbol[symbol] = planned_by_accession

                downloaded_rows = audit.get("downloadedAccessions", [])
                if not isinstance(downloaded_rows, list):
                    selector_raw_gate_errors.append(
                        f"{symbol}: downloadedAccessions must be a list"
                    )
                    downloaded_rows = []
                downloaded = {
                    str(value).strip()
                    for value in downloaded_rows
                    if str(value).strip()
                }
                if len(downloaded) != len(downloaded_rows):
                    selector_raw_gate_errors.append(
                        f"{symbol}: duplicate or empty downloaded accession"
                    )
                if set(planned_by_accession) != downloaded:
                    selector_raw_gate_errors.append(
                        f"{symbol}: planned filing/downloaded accession mismatch"
                    )
                source_shas = audit.get("downloadedSourceSha256", {}) or {}
                metadata_shas = (
                    audit.get("downloadedFilingMetadataSha256", {}) or {}
                )
                if not isinstance(source_shas, dict) or set(source_shas) != downloaded:
                    selector_raw_gate_errors.append(
                        f"{symbol}: current accession/source SHA audit mismatch"
                    )
                    source_shas = {}
                if not isinstance(metadata_shas, dict) or set(metadata_shas) != downloaded:
                    selector_raw_gate_errors.append(
                        f"{symbol}: current filing metadata SHA audit mismatch"
                    )
                    metadata_shas = {}
                for filing_accession, value in source_shas.items():
                    if not re.fullmatch(r"[0-9a-f]{64}", str(value)):
                        selector_raw_gate_errors.append(
                            f"{symbol}:{filing_accession}: invalid current source SHA"
                        )
                for filing_accession, value in metadata_shas.items():
                    if not re.fullmatch(r"[0-9a-f]{64}", str(value)):
                        selector_raw_gate_errors.append(
                            f"{symbol}:{filing_accession}: invalid current metadata SHA"
                        )
                (
                    resolution_errors,
                    symbol_resolver_shas,
                    symbol_primary_shas,
                ) = (
                    self._sec_document_resolution_audit_errors(
                        dataset,
                        ds_cfg,
                        symbol=symbol,
                        audit=audit,
                        downloaded=downloaded,
                        source_shas=source_shas,
                        metadata_shas=metadata_shas,
                    )
                )
                selector_raw_gate_errors.extend(resolution_errors)
                resolver_index_shas.update(symbol_resolver_shas)
                downloaded_primary_shas.update(symbol_primary_shas)

                emitted_rows = audit.get("emittedEventKeys")
                if not isinstance(emitted_rows, list):
                    selector_raw_gate_errors.append(
                        f"{symbol}: current emitted event keys missing"
                    )
                    emitted_rows = []
                symbol_event_keys: set[tuple[str, str, str]] = set()
                for emitted in emitted_rows:
                    if not isinstance(emitted, dict):
                        selector_raw_gate_errors.append(
                            f"{symbol}: malformed emitted event key"
                        )
                        continue
                    event_key = (
                        str(emitted.get("symbol") or "").strip().upper(),
                        str(emitted.get("source_accession") or "").strip(),
                        str(emitted.get("event_type") or "").strip(),
                    )
                    if not all(event_key) or event_key[0] != symbol:
                        selector_raw_gate_errors.append(
                            f"{symbol}: malformed emitted event key={event_key}"
                        )
                        continue
                    if event_key in symbol_event_keys:
                        selector_raw_gate_errors.append(
                            f"{symbol}: duplicate emitted event key={event_key}"
                        )
                        continue
                    if event_key[1] not in downloaded:
                        selector_raw_gate_errors.append(
                            f"{symbol}: emitted accession not downloaded={event_key[1]}"
                        )
                    symbol_event_keys.add(event_key)
                expected_event_keys.update(symbol_event_keys)

            actual_event_keys = {
                (
                    str(row.symbol).strip().upper(),
                    str(row.source_accession).strip(),
                    str(row.event_type).strip(),
                )
                for row in selector_events[dedup_keys].itertuples(index=False)
            }
            missing_event_keys = sorted(expected_event_keys - actual_event_keys)
            stale_event_keys = sorted(actual_event_keys - expected_event_keys)
            if missing_event_keys:
                selector_raw_gate_errors.append(
                    f"current emitted event keys missing from raw={missing_event_keys[:20]}"
                )
            if stale_event_keys:
                selector_raw_gate_errors.append(
                    f"stale raw event keys not emitted by current run={stale_event_keys[:20]}"
                )

            for row in selector_events.to_dict(orient="records"):
                symbol = audit_text(row.get("symbol")).upper()
                filing_accession = audit_text(row.get("source_accession"))
                audit = fetch_audits.get(symbol) or {}
                planned = planned_filings_by_symbol.get(symbol, {}).get(
                    filing_accession
                )
                plan_sha = str((query_plans.get(symbol) or {}).get("planSha256") or "")
                if audit_text(row.get("document_selection_rule_version")) != selector_version:
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw selector version mismatch"
                    )
                if audit_text(row.get("document_selection_plan_sha256")) != plan_sha:
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw plan SHA mismatch"
                    )
                if planned is None:
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw accession not in current filing plan"
                    )
                else:
                    if audit_text(row.get("selection_tier")) != audit_text(
                        planned.get("tier")
                    ):
                        selector_raw_gate_errors.append(
                            f"{symbol}:{filing_accession}: raw selection tier mismatch"
                        )
                    try:
                        raw_rank = float(row.get("selection_rank"))
                        planned_rank = int(planned.get("rank"))
                        rank_matches = raw_rank.is_integer() and int(raw_rank) == planned_rank
                    except (TypeError, ValueError):
                        rank_matches = False
                    if not rank_matches:
                        selector_raw_gate_errors.append(
                            f"{symbol}:{filing_accession}: raw selection rank mismatch"
                        )
                source_shas = audit.get("downloadedSourceSha256", {}) or {}
                if audit_text(row.get("source_sha256")) != audit_text(
                    source_shas.get(filing_accession)
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw source SHA not in current audit"
                    )
                metadata_shas = (
                    audit.get("downloadedFilingMetadataSha256", {}) or {}
                )
                if audit_text(row.get("filing_metadata_sha256")) != audit_text(
                    metadata_shas.get(filing_accession)
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw filing metadata SHA not in current audit"
                    )
                resolution = (
                    audit.get("documentResolutionAudit", {}) or {}
                ).get(filing_accession)
                if not isinstance(resolution, dict):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw resolution audit missing"
                    )
                    continue
                if audit_text(row.get("source_url")) != audit_text(
                    resolution.get("resolvedPrimaryUrl")
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw source URL/resolution mismatch"
                    )
                if audit_text(row.get("source_bytes_relpath")) != audit_text(
                    resolution.get("primaryBytesRelpath")
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw primary relpath/resolution mismatch"
                    )
                if audit_text(row.get("source_form_type")).upper() != audit_text(
                    resolution.get("type")
                ).upper():
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw form/resolution mismatch"
                    )
                raw_filing_date = pd.to_datetime(
                    row.get("source_filing_date"), errors="coerce"
                )
                raw_filing_date_text = (
                    ""
                    if pd.isna(raw_filing_date)
                    else pd.Timestamp(raw_filing_date)
                    .normalize()
                    .date()
                    .isoformat()
                )
                if raw_filing_date_text != audit_text(
                    resolution.get("officialFilingDate")
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw filingDate/resolution mismatch"
                    )
                raw_cik = re.sub(r"^0+", "", audit_text(row.get("cik"))) or "0"
                resolution_cik = (
                    re.sub(r"^0+", "", audit_text(resolution.get("officialCik")))
                    or "0"
                )
                if raw_cik != resolution_cik:
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw CIK/resolution mismatch"
                    )
                if filing_accession != audit_text(
                    resolution.get("officialAccession")
                ):
                    selector_raw_gate_errors.append(
                        f"{symbol}:{filing_accession}: raw accession/resolution mismatch"
                    )
            gate_errors.extend(selector_raw_gate_errors)

        actual_event_keys = sorted(
            {
                (
                    str(row.symbol).strip().upper(),
                    str(row.source_accession).strip(),
                    str(row.event_type).strip(),
                )
                for row in selector_events[dedup_keys].itertuples(index=False)
            }
        )
        expected_event_keys_sorted = sorted(expected_event_keys)
        actual_event_key_records = [
            {
                "symbol": symbol,
                "source_accession": filing_accession,
                "event_type": event_type,
            }
            for symbol, filing_accession, event_type in actual_event_keys
        ]
        expected_event_key_records = [
            {
                "symbol": symbol,
                "source_accession": filing_accession,
                "event_type": event_type,
            }
            for symbol, filing_accession, event_type in expected_event_keys_sorted
        ]

        statuses = events.get(
            "extraction_status",
            pd.Series(dtype="string"),
        ).fillna("").astype(str)
        unknown_statuses = sorted(set(statuses) - expected_statuses - {""})
        if unknown_statuses:
            gate_errors.append(f"unknown extraction_status={unknown_statuses}")
        missing_status_count = int(statuses.eq("").sum())
        if missing_status_count:
            gate_errors.append(
                f"missing extraction_status rows={missing_status_count}"
            )
        status_counts = {
            status: int((statuses == status).sum())
            for status in sorted(expected_statuses)
        }

        accepted = events.get(
            "accepted_at_et",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        accepted_missing_count = int(accepted.eq("").sum())

        ann = pd.to_datetime(events.get("ann_date"), errors="coerce").dt.normalize()
        source_filing = pd.to_datetime(
            events.get("source_filing_date"),
            errors="coerce",
        ).dt.normalize()
        ann_mismatch = int((ann.isna() | source_filing.isna() | ann.ne(source_filing)).sum())
        if ann_mismatch:
            gate_errors.append(f"ann_date!=source_filing_date rows={ann_mismatch}")
        effective = pd.to_datetime(
            events.get("effective_suspend_date"),
            errors="coerce",
        )
        exit_without_effective = int(
            ((statuses == "exit_candidate") & effective.isna()).sum()
        )
        if exit_without_effective:
            gate_errors.append(
                f"exit_candidate missing effective date rows={exit_without_effective}"
            )
        warning_with_effective = int(
            ((statuses == "pit_warning") & effective.notna()).sum()
        )
        if warning_with_effective:
            gate_errors.append(
                f"pit_warning must not have effective date rows={warning_with_effective}"
            )
        event_types = events.get("event_type", pd.Series(dtype="string")).fillna("").astype(str)
        unexpected_event_types = sorted(
            set(event_types) - {"primary_listing_suspension", "security_classification"}
        )
        if unexpected_event_types:
            gate_errors.append(f"unexpected event_type={unexpected_event_types}")
        invalid_non_common = int(
            ((statuses == "non_common") & event_types.ne("security_classification")).sum()
        )
        if invalid_non_common:
            gate_errors.append(
                f"non_common event_type mismatch rows={invalid_non_common}"
            )
        primary_event = event_types.eq("primary_listing_suspension")
        classification_event = event_types.eq("security_classification")
        invalid_status_combo = int(
            (
                (
                    primary_event
                    & ~statuses.isin(
                        {"exit_candidate", "no_exit", "pit_warning", "review_required"}
                    )
                )
                | (classification_event & ~statuses.isin({"non_common", "review_required"}))
            ).sum()
        )
        if invalid_status_combo:
            gate_errors.append(
                f"event/status combination invalid rows={invalid_status_combo}"
            )
        effective_before_ann = int(
            (
                statuses.eq("exit_candidate")
                & effective.notna()
                & ann.notna()
                & effective.lt(ann)
            ).sum()
        )
        if effective_before_ann:
            gate_errors.append(
                f"effective date before ann_date rows={effective_before_ann}"
            )
        security_type = events.get(
            "security_type",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        non_common_missing_security_type = int(
            (statuses.eq("non_common") & security_type.eq("")).sum()
        )
        if non_common_missing_security_type:
            gate_errors.append(
                "non_common missing security_type rows="
                f"{non_common_missing_security_type}"
            )

        source_sha = events.get(
            "source_sha256",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip().str.lower()
        missing_sha_count = int(source_sha.eq("").sum())
        if missing_sha_count:
            gate_errors.append(f"missing source SHA rows={missing_sha_count}")
        sha_values = sorted(
            {
                str(value)
                for value in source_sha
                if str(value).strip()
            }
        )
        invalid_sha = sorted(
            value for value in sha_values if not re.fullmatch(r"[0-9a-f]{64}", value)
        )
        if invalid_sha:
            gate_errors.append(f"invalid source SHA count={len(invalid_sha)}")
        if selector_manifest is None:
            downloaded_primary_shas.update(
                value for value in sha_values if value not in invalid_sha
            )
        else:
            unexpected_raw_source_shas = sorted(
                set(sha_values) - downloaded_primary_shas
            )
            if unexpected_raw_source_shas:
                gate_errors.append(
                    "raw event primary SHA not in complete resolution audit="
                    f"{unexpected_raw_source_shas[:20]}"
                )
        accession = events.get(
            "source_accession",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        missing_accession_count = int(accession.eq("").sum())
        if missing_accession_count:
            gate_errors.append(
                f"missing source accession rows={missing_accession_count}"
            )
        rule_versions = sorted(
            {
                str(value).strip()
                for value in events.get(
                    "extraction_rule_version",
                    pd.Series(dtype="string"),
                ).dropna()
                if str(value).strip()
            }
        )
        if rule_versions != ([EXTRACTION_RULE_VERSION] if len(events) else []):
            gate_errors.append(
                f"extraction rule version mismatch={rule_versions}"
            )

        parser_status = events.get(
            "parser_extraction_status",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        unknown_parser_statuses = sorted(set(parser_status) - expected_statuses - {""})
        if unknown_parser_statuses:
            gate_errors.append(
                f"unknown parser_extraction_status={unknown_parser_statuses}"
            )
        missing_parser_status = int(parser_status.eq("").sum())
        if missing_parser_status:
            gate_errors.append(
                f"missing parser_extraction_status rows={missing_parser_status}"
            )
        parser_rule = events.get(
            "parser_extraction_rule_version",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        parser_rule_mismatch = int(parser_rule.ne(EXTRACTION_RULE_VERSION).sum())
        if parser_rule_mismatch:
            gate_errors.append(
                f"parser extraction rule version mismatch rows={parser_rule_mismatch}"
            )

        ledger_filename = self._review_ledger_filename(ds_cfg)
        ledger_path = self.storage.dataset_dir(dataset) / ledger_filename
        ledger_bytes = ledger_path.read_bytes() if ledger_path.is_file() else None
        ledger_entries: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        ledger_sha: str | None = None
        try:
            ledger_entries, ledger_sha = parse_lifecycle_review_ledger(ledger_bytes)
        except Exception as exc:
            gate_errors.append(f"review ledger invalid: {mask_key(str(exc))}")

        parser_review = parser_status.eq("review_required")
        resolved_review = parser_review & statuses.ne("review_required")
        unresolved_review = parser_review & statuses.eq("review_required")
        review_values = {
            field: events.get(field, pd.Series(dtype="string"))
            .fillna("")
            .astype(str)
            .str.strip()
            for field in REVIEW_AUDIT_FIELDS
        }
        review_any = pd.Series(False, index=events.index, dtype=bool)
        for values in review_values.values():
            review_any = review_any | values.ne("")
        stray_review_audit = int((~parser_review & review_any).sum())
        if stray_review_audit:
            gate_errors.append(
                f"review audit present on non-review parser rows={stray_review_audit}"
            )
        required_review_fields = (
            "review_decision",
            "review_reviewer",
            "review_reviewed_at_utc",
            "review_rationale",
            "review_ledger_entry_sha256",
            "review_ledger_sha256",
        )
        incomplete_review_audit = int(
            (
                resolved_review
                & pd.concat(
                    [review_values[field].eq("") for field in required_review_fields],
                    axis=1,
                ).any(axis=1)
            ).sum()
        )
        if incomplete_review_audit:
            gate_errors.append(
                f"resolved review missing audit fields rows={incomplete_review_audit}"
            )
        if ledger_sha is not None:
            ledger_sha_mismatch = int(
                (
                    resolved_review
                    & review_values["review_ledger_sha256"].ne(ledger_sha)
                ).sum()
            )
            if ledger_sha_mismatch:
                gate_errors.append(
                    f"review ledger SHA mismatch rows={ledger_sha_mismatch}"
                )
        entry_sha_values = {
            str(entry.get("entry_sha256")) for entry in ledger_entries.values()
        }
        unknown_entry_sha = int(
            (
                resolved_review
                & ~review_values["review_ledger_entry_sha256"].isin(entry_sha_values)
            ).sum()
        )
        if unknown_entry_sha:
            gate_errors.append(
                f"review ledger entry SHA unknown rows={unknown_entry_sha}"
            )
        directory_name = str(ds_cfg.get("source_bytes_dir", "source_bytes")).strip()
        evidence_errors: list[str] = []
        relpaths = events.get(
            "source_bytes_relpath",
            pd.Series(dtype="string"),
        ).fillna("").astype(str).str.strip()
        for row_sha, relpath in zip(source_sha, relpaths, strict=True):
            expected = f"{directory_name}/{row_sha}.txt" if row_sha else ""
            if relpath != expected:
                evidence_errors.append(f"relpath_mismatch:{row_sha or 'missing_sha'}")
        for sha in sha_values:
            if sha in invalid_sha:
                continue
            path = self.storage.cache_root / dataset / directory_name / f"{sha}.txt"
            if not path.is_file():
                evidence_errors.append(f"missing:{sha}")
                continue
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                evidence_errors.append(f"sha_mismatch:{sha}")
        if evidence_errors:
            gate_errors.append(f"source bytes errors={len(evidence_errors)}")

        raw_symbols = sorted(
            value for value in events["symbol"].astype(str).unique() if value
        )
        required_statuses = {
            str(symbol).strip().upper(): str(status).strip()
            for symbol, status in (ds_cfg.get("required_candidate_statuses", {}) or {}).items()
        }
        required_coverage: dict[str, dict[str, Any]] = {}
        required_coverage_errors: dict[str, str] = {}
        for symbol, required_status in sorted(required_statuses.items()):
            matches = events.loc[
                events["symbol"].eq(symbol) & statuses.eq(required_status)
            ]
            accessions = sorted(
                {
                    str(value)
                    for value in matches.get(
                        "source_accession",
                        pd.Series(dtype="string"),
                    ).dropna()
                }
            )
            required_coverage[symbol] = {
                "requiredStatus": required_status,
                "matchedCount": int(len(matches)),
                "sourceAccessions": accessions,
                "covered": bool(len(matches)),
            }
            if matches.empty:
                required_coverage_errors[symbol] = (
                    f"missing required extraction_status={required_status}"
                )

        primary_sha_values = sorted(downloaded_primary_shas)
        resolver_sha_values = sorted(resolver_index_shas)
        content_object_sha_values = sorted(
            downloaded_primary_shas | resolver_index_shas
        )
        return {
            "rawRecordCount": int(len(events)),
            "rawSymbols": raw_symbols,
            "rawSymbolCount": len(raw_symbols),
            "rawSymbolSha256": _symbol_set_sha256(raw_symbols),
            "eventStatusCounts": status_counts,
            "exitCandidateCount": status_counts["exit_candidate"],
            "noExitCount": status_counts["no_exit"],
            "pitWarningCount": status_counts["pit_warning"],
            "reviewRequiredCount": status_counts["review_required"],
            "parserReviewRequiredCount": int(parser_review.sum()),
            "reviewResolvedCount": int(resolved_review.sum()),
            "reviewUnresolvedCount": int(unresolved_review.sum()),
            "nonCommonCount": status_counts["non_common"],
            "acceptedAtEtPresentCount": int(accepted.ne("").sum()),
            "acceptedAtEtMissingCount": accepted_missing_count,
            "acceptedAtEtAuditOnly": True,
            "reviewLedgerFilename": ledger_filename,
            "reviewLedgerSha256": ledger_sha,
            "reviewLedgerEntryCount": len(ledger_entries),
            "reviewLedgerEntrySha256Values": sorted(entry_sha_values),
            "rawEventPrimaryBytesCount": len(sha_values),
            "rawEventPrimaryByteSha256Values": sha_values,
            "rawEventPrimaryBytesSetSha256": _json_sha256(sha_values),
            "sourcePrimaryBytesCount": len(primary_sha_values),
            "sourcePrimaryByteSha256Values": primary_sha_values,
            "sourcePrimaryBytesSetSha256": _json_sha256(primary_sha_values),
            "sourceBytesCount": len(content_object_sha_values),
            "sourceByteSha256Values": content_object_sha_values,
            "sourceBytesSetSha256": _json_sha256(content_object_sha_values),
            "sourceBytesErrors": evidence_errors,
            "resolverIndexBytesCount": len(resolver_sha_values),
            "resolverIndexByteSha256Values": resolver_sha_values,
            "resolverIndexBytesSetSha256": _json_sha256(
                resolver_sha_values
            ),
            "secContentAddressedObjectCount": len(content_object_sha_values),
            "secContentAddressedObjectSha256Values": content_object_sha_values,
            "secContentAddressedObjectSetSha256": _json_sha256(
                content_object_sha_values
            ),
            "currentEmittedEventKeyCount": len(expected_event_key_records),
            "currentEmittedEventKeysSha256": _json_sha256(
                expected_event_key_records
            ),
            "currentRawEventKeyCount": len(actual_event_key_records),
            "currentRawEventKeysSha256": _json_sha256(actual_event_key_records),
            "currentSelectorRawGateErrors": selector_raw_gate_errors,
            "requiredCoverage": required_coverage,
            "requiredCoverageErrors": required_coverage_errors,
            "gateErrors": gate_errors,
        }

    # ── 注册 ───────────────────────────────────────────────

    def _register_declaration(self, name: str, ds_cfg: dict) -> str:
        """拉取落地后把消费侧声明 upsert 入统一状态库 raw_registry。

        ★ 纯取数节点要显式关掉 (AQH_RAW_REGISTRY=off, 2026-09-18 起):
          raw_registry 记的是「本工作区有哪些数据集可消费」, 是**消费侧**的账。
          绿联 NAS 上的 worker 只负责把字节抓进数据池, 它那边根本没有 quant_core,
          真让它注册也只会写进一个没人读的本地 sqlite, 与主库越走越远。

          用环境变量显式关、而不是"import 失败就跳过", 是因为本机跑的时候
          quant_core 缺失属于真故障, 必须硬报错 —— 静默跳过注册正是这套管线
          最容易出的那类问题 (看着成功, 状态库里却什么都没有)。
        """
        if os.environ.get("AQH_RAW_REGISTRY", "").strip().lower() in {"0", "off", "no", "skip"}:
            logger.info("%s: 跳过 raw_registry 注册 (AQH_RAW_REGISTRY=off) —— "
                        "本节点是纯取数节点, 注册由消费侧完成", name)
            return "skipped"
        date_col = ds_cfg.get("date_col", "date")
        dedup = list(ds_cfg.get("dedup_keys") or ())
        asset_col = next((k for k in dedup if k != date_col), "")
        mode = ds_cfg.get("mode", "snapshot")
        snapshot_mode = mode in {
            "snapshot",
            "security_master_snapshot",
            "asset_list_snapshot",
            "profile_bulk_snapshot",
        }
        partition_pattern = "snapshot.parquet" if snapshot_mode else "{year}.parquet"
        spec = {
            "source": "fmp",
            "backend": "parquet",
            "cache_dir": f"fmp/{name}",
            "date_col": date_col if not snapshot_mode else "",
            "asset_col": asset_col,
            "unique_key": dedup,
            "table": "fmp_" + name.replace("/", "_").lower(),
            "partition_pattern": partition_pattern,
        }
        from quant_core.state_index.registry_sync import upsert_raw_dataset

        action = upsert_raw_dataset(
            "fmp_" + name.replace("/", "_").lower(),
            spec,
        )
        if action not in {"created", "updated"}:
            raise RuntimeError(f"raw_registry 返回未知 action: {action!r}")
        logger.info("%s: raw_registry 声明已注册 (%s)", name, action)
        return action

    def register_all_declarations(self) -> dict:
        """全量对账: config.yaml 全部 datasets 声明刷入统一状态库。"""
        results = {"created": 0, "updated": 0, "failed": []}
        for name in sorted(self.cfg.get("datasets", {})):
            try:
                ds_cfg = self.resolve_dataset_config(name)
                action = self._register_declaration(name, ds_cfg)
                results[action] += 1
            except Exception as exc:
                results["failed"].append(f"{name}: {exc}")
        return results

    # ── 配置 ───────────────────────────────────────────────

    def resolve_dataset_config(self, name: str) -> dict:
        """合并数据集配置与全局默认值。"""
        datasets = self.cfg.get("datasets", {})
        if name not in datasets:
            raise KeyError(f"未知数据集: {name}")
        ds = datasets[name].copy()
        for key, val in self.cfg.get("defaults", {}).items():
            ds.setdefault(key, val)
        ds["name"] = name
        return ds

    # ── 进度管理 ───────────────────────────────────────────

    @staticmethod
    def _refresh_sec_lifecycle_fetch_counters(manifest: dict[str, Any]) -> None:
        audits = manifest.get("symbolFetchAudit", {}) or {}
        manifest["fmpIndexRequestCount"] = sum(
            int(value.get("indexRequestCount", 0)) for value in audits.values()
        )
        manifest["fmpIndexRowCount"] = sum(
            int(value.get("indexRowCount", 0)) for value in audits.values()
        )
        manifest["secPlannedDocumentCount"] = sum(
            len(value.get("plannedAccessions", ())) for value in audits.values()
        )
        manifest["secBytesRequestCount"] = sum(
            int(value.get("secBytesRequestCount", 0)) for value in audits.values()
        )
        manifest["secPrimaryDocumentRequestCount"] = sum(
            int(value.get("secPrimaryDocumentRequestCount", 0))
            for value in audits.values()
        )
        manifest["secResolverIndexRequestCount"] = sum(
            int(value.get("secResolverIndexRequestCount", 0))
            for value in audits.values()
        )
        manifest["secDownloadedDocumentCount"] = sum(
            len(value.get("downloadedAccessions", ())) for value in audits.values()
        )
        manifest["secDocumentResolutionAuditCount"] = sum(
            len(value.get("documentResolutionAudit", {}))
            for value in audits.values()
        )
        manifest["emptyEvidenceCount"] = sum(
            value.get("stopReason") == "empty_evidence" for value in audits.values()
        )
        manifest["capViolationCount"] = sum(
            int(value.get("capViolationCount", 0)) for value in audits.values()
        )

    @staticmethod
    def _manifest_contract(manifest: dict[str, Any]) -> dict[str, Any]:
        symbol_query_from = manifest.get("symbolQueryFrom", {})
        return {
            "endpoint": manifest.get("endpoint"),
            "queryFrom": manifest.get("queryFrom"),
            "queryTo": manifest.get("queryTo"),
            "universeSha256": manifest.get("universeSha256"),
            "candidateSha256": manifest.get("candidateSha256"),
            "symbolWindowYears": manifest.get("symbolWindowYears"),
            "requiredRawFields": manifest.get("requiredRawFields", []),
            "requiredFiniteFields": manifest.get("requiredFiniteFields", []),
            "requiredCandidateStatuses": manifest.get(
                "requiredCandidateStatuses",
                {},
            ),
            "lifecycleForms": manifest.get("lifecycleForms", []),
            "identityForms": manifest.get("identityForms", []),
            "identityFilingsPerForm": manifest.get("identityFilingsPerForm"),
            "extractionRuleVersion": manifest.get("extractionRuleVersion"),
            "selectorVersion": manifest.get("selectorVersion"),
            "documentUrlResolverVersion": manifest.get(
                "documentUrlResolverVersion"
            ),
            "selectorConfigSha256": manifest.get("selectorConfigSha256"),
            "symbolQueryPlansSha256": manifest.get("symbolQueryPlansSha256"),
            "symbolQueryFromSha256": _json_sha256(symbol_query_from),
        }

    def _prepare_symbol_progress(
        self,
        dataset: str,
        manifest: dict[str, Any],
        *,
        force: bool,
    ) -> None:
        """冻结一次 symbol run 的契约，仅同契约允许复用中继 marker。"""
        universe = set(manifest.get("universeSymbols", []))
        contract = self._manifest_contract(manifest)
        contract_sha = _json_sha256(contract)
        previous = self.progress.setdefault("datasets", {}).get(dataset, {})
        previous_status = previous.get(
            "attempt_previous_status",
            previous.get("status"),
        )
        if (
            not force
            and manifest.get("selectorVersion")
            and previous_status in {"RUNNING", "FAILED"}
            and previous.get("contract_sha256")
            and previous.get("contract_sha256") != contract_sha
        ):
            raise RuntimeError(
                f"{dataset} incomplete resume contract drift；"
                "请使用显式 --force 启动 fresh run，禁止静默复用 marker"
            )
        can_resume = (
            not force
            and previous.get("contract_sha256") == contract_sha
            and previous_status in {"RUNNING", "FAILED"}
        )
        if can_resume:
            completed = sorted(set(previous.get("completed_symbols", [])) & universe)
            empty = sorted(set(previous.get("empty_symbols", [])) & universe)
            errors = {
                str(symbol): str(message)
                for symbol, message in previous.get("errors", {}).items()
                if symbol in universe
            }
            run_id = str(previous.get("run_id"))
            started_at = str(previous.get("started_at"))
            symbol_fetch_audit = {
                str(symbol): dict(value)
                for symbol, value in previous.get("symbol_fetch_audit", {}).items()
                if symbol in universe
            }
        else:
            completed = []
            empty = []
            errors = {}
            symbol_fetch_audit = {}
            started_at = str(manifest.get("startedAt") or datetime.now(UTC).isoformat())
            stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
            run_id = f"{stamp}-{contract_sha[:12]}"

        self.progress.setdefault("datasets", {})[dataset] = {
            "status": "RUNNING",
            "run_id": run_id,
            "started_at": started_at,
            "updated_at": datetime.now(UTC).isoformat(),
            "contract": contract,
            "contract_sha256": contract_sha,
            "completed_symbols": completed,
            "empty_symbols": empty,
            "errors": errors,
            "symbol_fetch_audit": symbol_fetch_audit,
        }
        manifest["symbolFetchAudit"] = symbol_fetch_audit
        self._refresh_sec_lifecycle_fetch_counters(manifest)
        manifest.update(
            {
                "runId": run_id,
                "startedAt": started_at,
                "contract": contract,
                "contractSha256": contract_sha,
                "resumed": can_resume,
                "resumeCompletedCount": len(completed),
                "resumeEmptyCount": len(empty),
                "resumeErrorCount": len(errors),
            }
        )
        self._save_progress(self.progress)

    def _checkpoint_manifest(
        self,
        dataset: str,
        manifest: dict[str, Any],
    ) -> None:
        """把 RUNNING 状态与当前逐 symbol marker 原子写入数据集 sidecar。"""
        universe = set(manifest.get("universeSymbols", []))
        ds_progress = self.progress.get("datasets", {}).get(dataset, {})
        completed = sorted(set(ds_progress.get("completed_symbols", [])) & universe)
        empty = sorted(set(ds_progress.get("empty_symbols", [])) & universe)
        errors = {
            str(symbol): str(message)
            for symbol, message in ds_progress.get("errors", {}).items()
            if symbol in universe
        }
        checkpoint = dict(manifest)
        checkpoint.update(
            {
                "status": "RUNNING",
                "checkpointAt": datetime.now(UTC).isoformat(),
                "completedSymbols": completed,
                "emptySymbols": empty,
                "errorSymbols": errors,
                "resolvedCount": len(completed) + len(empty),
                "completedCount": len(completed),
                "emptyCount": len(empty),
                "errorCount": len(errors),
                "universeSymbolCount": len(universe),
            }
        )
        self.storage.save_json(checkpoint, dataset, "fetch_manifest.json")

    def _load_progress(self) -> dict:
        if _PROGRESS_FILE.exists():
            try:
                return json.loads(_PROGRESS_FILE.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"datasets": {}}

    def _save_progress(self, progress: dict) -> None:
        _PROGRESS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _PROGRESS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(_PROGRESS_FILE)

    def _mark_symbol_done(
        self,
        dataset: str,
        symbol: str,
        *,
        empty: bool = False,
        save: bool = True,
    ) -> None:
        ds_progress = self.progress.setdefault("datasets", {}).setdefault(dataset, {
            "status": "in_progress",
            "completed_symbols": [],
            "empty_symbols": [],
            "errors": {},
        })
        completed_symbols = ds_progress.setdefault("completed_symbols", [])
        empty_symbols = ds_progress.setdefault("empty_symbols", [])
        errors = ds_progress.setdefault("errors", {})
        if empty:
            if symbol not in empty_symbols:
                empty_symbols.append(symbol)
            if symbol in completed_symbols:
                completed_symbols.remove(symbol)
        else:
            if symbol not in completed_symbols:
                completed_symbols.append(symbol)
            if symbol in empty_symbols:
                empty_symbols.remove(symbol)
        errors.pop(symbol, None)
        ds_progress["updated_at"] = str(date.today())
        if save:
            self._save_progress(self.progress)

    def _mark_symbol_error(self, dataset: str, symbol: str, message: str) -> None:
        ds_progress = self.progress.setdefault("datasets", {}).setdefault(dataset, {
            "status": "in_progress",
            "completed_symbols": [],
            "empty_symbols": [],
            "errors": {},
        })
        for key in ("completed_symbols", "empty_symbols"):
            values = ds_progress.setdefault(key, [])
            if symbol in values:
                values.remove(symbol)
        ds_progress.setdefault("errors", {})[symbol] = message
        ds_progress["updated_at"] = str(date.today())
        self._save_progress(self.progress)

    def _is_symbol_done(self, dataset: str, symbol: str) -> bool:
        ds_progress = self.progress.get("datasets", {}).get(dataset, {})
        return symbol in ds_progress.get("completed_symbols", []) or symbol in ds_progress.get("empty_symbols", [])
