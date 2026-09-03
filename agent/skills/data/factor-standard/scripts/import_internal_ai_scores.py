#!/usr/bin/env python3
"""校验内部 AI score 交接包，并通过 factor standard pipeline 安装。

两阶段用法：

    .venv/bin/python3 import_internal_ai_scores.py prepare BUNDLE.zip
    .venv/bin/python3 import_internal_ai_scores.py install logs/runs/.../import_plan.json

``prepare`` 只在 ``logs/runs`` 生成经过逐文件 SHA-256 校验的 date×symbol
Parquet；``install`` 不直接写 factor result，而是调用
``FactorStandardPipeline.seed_factor_from_score``。若包中出现尚未 standardize 的
factor code，安装会在任何写入前失败，要求先走 factor standard skill 入库。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from datetime import datetime, timezone
from typing import Any
import zipfile

import pandas as pd

from data.pipeline.sources.factor_standard.pipeline import FactorStandardPipeline
from quant_core.matrix.code_style import translate
from quant_core.state_index import actions
from quant_core.state_index.query import list_entities


SCHEMA_VERSION = "aqh.internal_ai_score_bundle.v1"
PLAN_SCHEMA_VERSION = "aqh.internal_ai_score_import_plan.v1"
STOCK_SYMBOL_RE = re.compile(r"^\d{6}\.(?:XSHG|XSHE|BJSE)$")
PROJECT_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_RUN_ROOT = PROJECT_ROOT / "logs" / "runs"
BUFFER_SIZE = 4 * 1024 * 1024


class BundleValidationError(RuntimeError):
    """交接包不满足可安装约束。"""


def _json_write_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(tmp_path, path)


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(BUFFER_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _factor_code(factor_name: str) -> str:
    return f"INTERNAL_AI_{factor_name.upper()}"


def _safe_member_name(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts


def _validate_manifest(archive: zipfile.ZipFile) -> dict[str, Any]:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise BundleValidationError("ZIP 含重复成员路径")
    unsafe = [name for name in names if not _safe_member_name(name)]
    if unsafe:
        raise BundleValidationError(f"ZIP 含不安全路径: {unsafe[:3]}")
    if "manifest.json" not in names:
        raise BundleValidationError("ZIP 缺 manifest.json")
    try:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleValidationError(f"manifest.json 无法解析: {exc}") from exc

    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise BundleValidationError(
            f"schema_version={manifest.get('schema_version')!r}，期望 {SCHEMA_VERSION!r}"
        )
    factor_order = manifest.get("factor_order")
    factors = manifest.get("factors")
    if not isinstance(factor_order, list) or not factor_order:
        raise BundleValidationError("manifest.factor_order 为空或类型错误")
    if not isinstance(factors, list):
        raise BundleValidationError("manifest.factors 类型错误")
    if len(factor_order) != len(set(factor_order)):
        raise BundleValidationError("manifest.factor_order 含重复因子")
    if [item.get("factor_name") for item in factors] != factor_order:
        raise BundleValidationError("manifest.factors 顺序与 factor_order 不一致")
    if manifest.get("missing_factors") or manifest.get("empty_factors"):
        raise BundleValidationError(
            "交接包不完整: "
            f"missing={manifest.get('missing_factors')}, empty={manifest.get('empty_factors')}"
        )
    if int(manifest.get("factor_count_requested", -1)) != len(factor_order):
        raise BundleValidationError("factor_count_requested 与 factor_order 不一致")
    if int(manifest.get("factor_count_packaged", -1)) != len(factor_order):
        raise BundleValidationError("factor_count_packaged 与 factor_order 不一致")

    expected_members = {"manifest.json"}
    expected_file_count = 0
    expected_bytes = 0
    for factor in factors:
        files = factor.get("files")
        if not isinstance(files, list) or not files:
            raise BundleValidationError(f"{factor.get('factor_name')} 没有文件清单")
        dates: set[str] = set()
        for item in files:
            member = str(item.get("archive_path") or "")
            if not _safe_member_name(member):
                raise BundleValidationError(f"manifest 含不安全路径: {member!r}")
            if member in expected_members:
                raise BundleValidationError(f"manifest 含重复成员: {member}")
            date = str(item.get("date") or "")
            if not date or date in dates:
                raise BundleValidationError(
                    f"{factor.get('factor_name')} 日期缺失或重复: {date!r}"
                )
            dates.add(date)
            expected_members.add(member)
            expected_file_count += 1
            expected_bytes += int(item.get("size", -1))
    if set(names) != expected_members:
        missing = sorted(expected_members - set(names))
        extra = sorted(set(names) - expected_members)
        raise BundleValidationError(
            f"ZIP 成员与 manifest 不一致: missing={missing[:3]}, extra={extra[:3]}"
        )
    if int(manifest.get("file_count", -1)) != expected_file_count:
        raise BundleValidationError("manifest.file_count 与文件清单不一致")
    if int(manifest.get("total_uncompressed_bytes", -1)) != expected_bytes:
        raise BundleValidationError("manifest.total_uncompressed_bytes 与文件清单不一致")
    return manifest


def _read_daily_score(
    archive: zipfile.ZipFile,
    item: dict[str, Any],
    *,
    stock_axis: bool,
) -> tuple[pd.Series, tuple[str, ...]]:
    member = str(item["archive_path"])
    payload = archive.read(member)
    if len(payload) != int(item["size"]):
        raise BundleValidationError(f"文件大小不一致: {member}")
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != str(item.get("sha256") or ""):
        raise BundleValidationError(f"SHA-256 不一致: {member}")
    try:
        frame = pd.read_csv(
            io.BytesIO(payload),
            encoding="utf-8-sig",
            usecols=["stock", "factor_value"],
            dtype={"stock": "string"},
        )
    except Exception as exc:  # noqa: BLE001
        raise BundleValidationError(f"CSV 读取失败 {member}: {exc}") from exc
    if frame.empty:
        raise BundleValidationError(f"CSV 为空: {member}")
    if frame["stock"].isna().any():
        raise BundleValidationError(f"stock 含空值: {member}")

    symbols = frame["stock"].astype(str).map(lambda value: translate(value, "ricequant"))
    if symbols.duplicated().any():
        examples = symbols[symbols.duplicated(keep=False)].head(3).tolist()
        raise BundleValidationError(f"代码标准化后重复 {member}: {examples}")
    non_stock_symbols: tuple[str, ...] = ()
    if stock_axis:
        valid_stock_count = int(symbols.map(lambda value: bool(STOCK_SYMBOL_RE.fullmatch(value))).sum())
        non_stock_symbols = tuple(
            sorted({value for value in symbols if not STOCK_SYMBOL_RE.fullmatch(value)})
        )
        if valid_stock_count <= 0:
            raise BundleValidationError(
                f"股票轴没有有效 A 股代码: {member}"
            )
        if len(non_stock_symbols) / len(symbols) > 0.001:
            raise BundleValidationError(
                f"股票轴非标准代码占比超过 0.1% {member}: {list(non_stock_symbols[:3])}"
            )

    raw_values = frame["factor_value"]
    values = pd.to_numeric(raw_values, errors="coerce")
    invalid_values = raw_values.notna() & values.isna()
    if invalid_values.any():
        examples = raw_values[invalid_values].head(3).astype(str).tolist()
        raise BundleValidationError(f"factor_value 含非数值 {member}: {examples}")
    return (
        pd.Series(values.to_numpy(dtype="float64"), index=symbols, dtype="float64"),
        non_stock_symbols,
    )


def prepare_bundle(bundle_path: Path, output_dir: Path) -> Path:
    bundle_path = bundle_path.expanduser().resolve()
    if not bundle_path.is_file():
        raise FileNotFoundError(f"交接包不存在: {bundle_path}")
    output_dir = output_dir.expanduser().resolve()
    score_dir = output_dir / "scores"
    score_dir.mkdir(parents=True, exist_ok=False)
    bundle_sha256 = _sha256_path(bundle_path)

    with zipfile.ZipFile(bundle_path) as archive:
        manifest = _validate_manifest(archive)
        excluded_names = {
            str(item.get("factor_name"))
            for item in manifest.get("stock_strategy_exclusions", [])
        }
        prepared: list[dict[str, Any]] = []
        for position, factor in enumerate(manifest["factors"], start=1):
            factor_name = str(factor["factor_name"])
            rows: list[pd.Series] = []
            non_stock_symbols: set[str] = set()
            for item in factor["files"]:
                series, daily_non_stock_symbols = _read_daily_score(
                    archive,
                    item,
                    stock_axis=factor_name not in excluded_names,
                )
                non_stock_symbols.update(daily_non_stock_symbols)
                series.name = pd.Timestamp(item["date"])
                rows.append(series)
            score = pd.DataFrame(rows).sort_index().sort_index(axis=1)
            score.index = pd.DatetimeIndex(score.index, name="date")
            score.columns = pd.Index(score.columns, name="symbol")
            if score.index.has_duplicates:
                raise BundleValidationError(f"{factor_name} 合并后日期重复")
            if int(score.notna().sum().sum()) <= 0:
                raise BundleValidationError(f"{factor_name} 合并后全部为空")

            factor_code = _factor_code(factor_name)
            score_path = score_dir / f"{factor_code.lower()}.parquet"
            tmp_path = score_path.with_suffix(".parquet.tmp")
            score.to_parquet(tmp_path)
            os.replace(tmp_path, score_path)
            summary = {
                "factor_name": factor_name,
                "factor_code": factor_code,
                "stock_axis": factor_name not in excluded_names,
                "score_path": str(score_path),
                "score_sha256": _sha256_path(score_path),
                "shape": list(score.shape),
                "first_date": score.index.min().date().isoformat(),
                "last_date": score.index.max().date().isoformat(),
                "non_null_count": int(score.notna().sum().sum()),
                "non_stock_symbols": sorted(non_stock_symbols),
            }
            prepared.append(summary)
            print(
                f"[{position}/{len(manifest['factors'])}] {factor_name}: "
                f"{summary['shape']} {summary['first_date']}~{summary['last_date']}"
                + (
                    f" residual_non_stock={summary['non_stock_symbols']}"
                    if summary["non_stock_symbols"]
                    else ""
                ),
                flush=True,
            )

    plan = {
        "schema_version": PLAN_SCHEMA_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "bundle_path": str(bundle_path),
        "bundle_name": bundle_path.name,
        "bundle_sha256": bundle_sha256,
        "bundle_schema_version": SCHEMA_VERSION,
        "factor_order": manifest["factor_order"],
        "stock_strategy_exclusions": manifest.get("stock_strategy_exclusions", []),
        "factors": prepared,
    }
    plan_path = output_dir / "import_plan.json"
    _json_write_atomic(plan_path, plan)
    return plan_path


def install_prepared(plan_path: Path, *, sync_lifecycle: bool) -> Path:
    plan_path = plan_path.expanduser().resolve()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("schema_version") != PLAN_SCHEMA_VERSION:
        raise BundleValidationError("import plan schema 不匹配")
    factors = plan.get("factors")
    if not isinstance(factors, list) or not factors:
        raise BundleValidationError("import plan 没有 factor")

    for item in factors:
        score_path = Path(item["score_path"])
        if not score_path.is_file():
            raise BundleValidationError(f"准备产物不存在: {score_path}")
        if _sha256_path(score_path) != item.get("score_sha256"):
            raise BundleValidationError(f"准备产物 SHA-256 不一致: {score_path}")
        score = pd.read_parquet(score_path)
        if list(score.shape) != item.get("shape"):
            raise BundleValidationError(f"准备产物 shape 漂移: {score_path}")

    entities = {
        str(item["entity_code"]): item
        for item in list_entities(entity_type="factor_standard")
    }
    target_codes = [str(item["factor_code"]) for item in factors]
    missing = [code for code in target_codes if code not in entities]
    if missing:
        raise BundleValidationError(
            "以下因子尚未 standardize，安装未写入任何 score: " + ", ".join(missing)
        )

    previous_lifecycle = {
        code: str(entities[code].get("lifecycle_state") or "registered")
        for code in target_codes
    }
    for code in target_codes:
        if previous_lifecycle[code] != "registered":
            actions.set_lifecycle("factor_standard", code, "registered")

    pipeline = FactorStandardPipeline()
    installed: list[dict[str, Any]] = []
    try:
        for position, item in enumerate(factors, start=1):
            factor_code = str(item["factor_code"])
            result = pipeline.seed_factor_from_score(
                factor_code,
                source_score=item["score_path"],
                source_label=(
                    f"internal_ai_bundle:{plan.get('bundle_name')}"
                    f"#sha256={plan.get('bundle_sha256')}"
                ),
                force=True,
                update_after=False,
                run_backtest=False,
            )
            if result.get("status") != "done":
                raise RuntimeError(f"{factor_code} pipeline 安装失败: {result}")
            installed.append(
                {
                    "factor_code": factor_code,
                    "cache_dir": result.get("cache_dir"),
                    "first_date": item["first_date"],
                    "last_date": item["last_date"],
                    "shape": item["shape"],
                }
            )
            print(f"[{position}/{len(factors)}] 已安装 {factor_code}", flush=True)
    except Exception:
        for code, state in previous_lifecycle.items():
            if state != "registered":
                actions.set_lifecycle("factor_standard", code, state)
        raise

    retired_absent: list[str] = []
    if sync_lifecycle:
        target_set = set(target_codes)
        for code, entity in sorted(entities.items()):
            if not code.startswith("INTERNAL_AI_") or code in target_set:
                continue
            if entity.get("lifecycle_state") != "retired":
                actions.set_lifecycle("factor_standard", code, "retired")
                retired_absent.append(code)

    report = {
        "schema_version": "aqh.internal_ai_score_install_report.v1",
        "installed_at_utc": datetime.now(timezone.utc).isoformat(),
        "plan_path": str(plan_path),
        "bundle_name": plan.get("bundle_name"),
        "bundle_sha256": plan.get("bundle_sha256"),
        "installed_count": len(installed),
        "installed": installed,
        "lifecycle_sync": sync_lifecycle,
        "retired_absent": retired_absent,
        "stock_strategy_exclusions": plan.get("stock_strategy_exclusions", []),
    }
    report_path = plan_path.parent / "install_report.json"
    _json_write_atomic(report_path, report)
    return report_path


def _default_output_dir() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return DEFAULT_RUN_ROOT / f"internal_ai_score_import_{stamp}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="内部 AI score 交接包校验与安装")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare = subparsers.add_parser("prepare", help="校验 ZIP 并生成逐因子标准 Parquet")
    prepare.add_argument("bundle")
    prepare.add_argument("--output-dir", default=None)

    install = subparsers.add_parser("install", help="通过 factor standard pipeline 安装准备产物")
    install.add_argument("plan")
    install.add_argument(
        "--sync-lifecycle",
        action="store_true",
        help="将包外 INTERNAL_AI factor 标记为 retired；包内全部标记为 registered",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "prepare":
            output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir()
            plan_path = prepare_bundle(Path(args.bundle), output_dir)
            print(f"准备完成: {plan_path}")
        else:
            report_path = install_prepared(
                Path(args.plan),
                sync_lifecycle=bool(args.sync_lifecycle),
            )
            print(f"安装完成: {report_path}")
        return 0
    except (BundleValidationError, FileNotFoundError, RuntimeError, OSError) as exc:
        print(f"安装失败: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
