"""On-demand matrix construction from the raw-to-matrix registry."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
import yaml

from quant_core.data.adapter.catalog_builder import rebuild as rebuild_catalog
from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.data.adapter.matrix_governance import is_temp_matrix_name
from quant_core.data.matrix.builder import MatrixBuilder


PLANNED_STATUSES = {"auto_ready", "derived_auto_ready"}
_EXACT_PLACEHOLDER_RE = re.compile(r"^\{([A-Za-z_][A-Za-z0-9_]*)\}$")


class MatrixEnsureError(RuntimeError):
    """Raised when a matrix cannot be built by the registry-backed ensure path."""


@dataclass(frozen=True)
class MatrixEnsureResult:
    name: str
    status: str
    paths: tuple[Path, ...]
    contract_id: str | None = None
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "paths": [str(path) for path in self.paths],
            "contract_id": self.contract_id,
            "message": self.message,
        }


def ensure_matrix(
    name: str,
    *,
    matrix_root: str | Path = ".data/matrix",
    temp_matrix_root: str | Path | None = None,
    registry_path: str | Path | None = None,
    project_root: str | Path | None = None,
    force: bool = False,
    _seen: set[str] | None = None,
) -> MatrixEnsureResult:
    """Ensure one base matrix exists by rebuilding it from the registry contract.

    This is deliberately single-name and registry-gated. It is the on-demand
    counterpart to the batch data-pipeline updater and is intended for consumer
    processes that encounter a missing base matrix after a governance reset.
    """

    matrix_root_p = Path(matrix_root)
    temp_root_p = Path(temp_matrix_root) if temp_matrix_root is not None else matrix_root_p.parent / "temp_matrix"
    if is_temp_matrix_name(name):
        path = temp_root_p / f"{name}.parquet"
        if path.exists():
            return MatrixEnsureResult(name=name, status="exists", paths=(path,))
        raise MatrixEnsureError(
            f"temp matrix {name!r} 缺失; temp_matrix 必须由 owner 管线重建, 不走 raw→matrix ensure"
        )

    path = matrix_root_p / f"{name}.parquet"
    if path.exists() and not force:
        return MatrixEnsureResult(name=name, status="exists", paths=(path,))

    seen = set(_seen or set())
    if name in seen:
        raise MatrixEnsureError(f"matrix ensure dependency cycle: {' -> '.join([*seen, name])}")
    seen.add(name)

    project_root_p = Path(project_root).resolve() if project_root is not None else _infer_project_root(matrix_root_p)
    registry_p = Path(registry_path) if registry_path is not None else _default_registry_path(project_root_p)
    registry = _load_registry(registry_p)
    contract, build_spec = _match_contract(name, registry)
    status = str(contract.get("status") or "")
    contract_id = str(contract.get("id") or "")
    if status not in PLANNED_STATUSES:
        raise MatrixEnsureError(
            f"matrix {name!r} contract {contract_id!r} status={status!r}; "
            f"不允许自动构建。notes={contract.get('notes', '')}"
        )

    if contract_id == "builtin_universe_membership":
        from quant_core.data.universe_membership import build_membership_matrix_by_name

        paths = build_membership_matrix_by_name(
            name,
            project_root=project_root_p,
            matrix_root=matrix_root_p,
            force=True,
        )
        _refresh_catalog_and_state(matrix_root_p, project_root_p)
        return MatrixEnsureResult(
            name=name,
            status="built",
            paths=tuple(Path(path) for path in (paths or [])),
            contract_id=contract_id,
        )

    if contract_id == "gild_industry_matrix":
        from data.pipeline.sources.gild.cn_eq_stock_industry.build_industry_matrix import build_matrix

        scheme = "zx1" if "_zx1_" in name else "sw1"
        build_matrix(scheme, dry_run=False)
        built_path = matrix_root_p / f"{name}.parquet"
        if not built_path.exists():
            raise MatrixEnsureError(f"gild_industry_matrix builder finished but did not create {built_path}")
        _refresh_catalog_and_state(matrix_root_p, project_root_p)
        return MatrixEnsureResult(
            name=name,
            status="built",
            paths=(built_path,),
            contract_id=contract_id,
        )

    if contract_id == "ricequant_industry_sw1_component_matrix":
        from data.pipeline.sources.ricequant.cn_indx_component.build_component_matrices import (
            build_sw1_industry_matrix,
        )

        build_sw1_industry_matrix(dry_run=False)
        built_path = matrix_root_p / f"{name}.parquet"
        if not built_path.exists():
            raise MatrixEnsureError(
                f"ricequant_industry_sw1_component_matrix builder finished but did not create {built_path}"
            )
        _refresh_catalog_and_state(matrix_root_p, project_root_p)
        return MatrixEnsureResult(
            name=name,
            status="built",
            paths=(built_path,),
            contract_id=contract_id,
        )

    if contract_id == "ricequant_trading_calendar_matrix":
        built_path = _build_ricequant_trading_calendar_matrix(
            name,
            project_root=project_root_p,
            matrix_root=matrix_root_p,
        )
        _refresh_catalog_and_state(matrix_root_p, project_root_p)
        return MatrixEnsureResult(
            name=name,
            status="built",
            paths=(built_path,),
            contract_id=contract_id,
        )

    if status == "derived_auto_ready":
        if not build_spec:
            raise MatrixEnsureError(f"matrix {name!r} derived contract {contract_id!r} 缺 build spec")
        return _ensure_derived(
            name,
            build_spec,
            matrix_root=matrix_root_p,
            temp_matrix_root=temp_root_p,
            registry_path=registry_p,
            project_root=project_root_p,
            seen=seen,
            contract_id=contract_id,
        )

    if not build_spec:
        raise MatrixEnsureError(f"matrix {name!r} contract {contract_id!r} 没有可执行 build spec")

    raw_df = _load_raw(build_spec=build_spec, project_root=project_root_p)
    fields_spec = _prepare_fields_spec(
        build_spec.get("fields_spec") or {},
        matrix_root=matrix_root_p,
        temp_matrix_root=temp_root_p,
        registry_path=registry_p,
        project_root=project_root_p,
        seen=seen,
    )
    paths = MatrixBuilder(matrix_root_p, temp_matrix_root=temp_root_p).build_from_raw(
        raw_df=raw_df,
        matrix_name=name,
        form=str(build_spec["form"]),
        fields_spec=fields_spec,
        md_meta=build_spec["md_meta"],
        user="agent",
        version="v1",
    )
    _refresh_catalog_and_state(matrix_root_p, project_root_p)
    return MatrixEnsureResult(
        name=name,
        status="built",
        paths=tuple(Path(path) for path in paths),
        contract_id=contract_id,
    )


def _build_ricequant_trading_calendar_matrix(
    name: str,
    *,
    project_root: Path,
    matrix_root: Path,
) -> Path:
    match = re.match(r"^ricequant_(?P<region>cn|hk)_all_market_trading_calendar_1d_is_open$", name)
    if not match:
        raise MatrixEnsureError(f"无法从 matrix 名推断交易日历市场: {name}")
    region = match.group("region")
    raw_path = project_root / ".data" / "raw" / "ricequant" / "trading_calendar" / "calendar.parquet"
    if not raw_path.exists():
        raise MatrixEnsureError(f"RiceQuant trading_calendar raw 不存在: {raw_path}")
    raw = pd.read_parquet(raw_path, columns=["market", "trading_date"])
    raw = raw.loc[raw["market"].astype(str).str.lower() == region, ["trading_date"]].copy()
    if raw.empty:
        raise MatrixEnsureError(f"RiceQuant trading_calendar raw 中无 market={region!r}")
    dates = pd.DatetimeIndex(pd.to_datetime(raw["trading_date"], errors="coerce").dropna().unique()).sort_values()
    if dates.empty:
        raise MatrixEnsureError(f"RiceQuant trading_calendar raw 中 market={region!r} 无有效 trading_date")
    index = pd.MultiIndex.from_arrays([dates, dates], names=["ann_date", "biz_date"])
    matrix_df = pd.DataFrame(
        1.0,
        index=index,
        columns=pd.Index([region], name="symbol"),
        dtype="float32",
    )
    today = datetime.now(UTC).date().isoformat()
    return MatrixBuilder(matrix_root).build_base_frame(
        matrix_df=matrix_df,
        matrix_name=name,
        md_meta={
            "matrix_source": "ricequant.get_trading_dates — trading_calendar",
            "matrix_class": "source_normalized",
            "derivation": (
                "source_normalized: raw trading_calendar rows list open trading dates; "
                "matrix converts row existence for the requested market into is_open=1.0."
            ),
            "transform_desc": "market trading_date list -> MultiIndex(ann_date=biz_date=trading_date) x market is_open",
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "补齐 FactorRunner 标准交易日历锚点",
            "raw_path": ".data/raw/ricequant/trading_calendar",
            "raw_fields": ["market", "trading_date"],
            "extract_snippet": "quant_core.data.matrix.ensure::_build_ricequant_trading_calendar_matrix",
            "scope": f"RiceQuant {region} market trading days",
            "time_range": f"{dates.min().date()} - {dates.max().date()}",
            "adjusted": "not applicable",
            "frequency": "1d",
            "known_limitations": [
                "raw 只列出开市日期；matrix 值 1.0 表示该 market 当日开市。",
                "不包含自然日闭市行，也不包含日内交易时段。",
            ],
        },
        user="agent",
        version="v1",
    )


def _infer_project_root(matrix_root: Path) -> Path:
    root = matrix_root.resolve()
    if root.name == "matrix" and root.parent.name == ".data":
        return root.parent.parent
    return Path.cwd().resolve()


def _default_registry_path(project_root: Path) -> Path:
    return (
        project_root
        / "agent"
        / "skills"
        / "data"
        / "data-pipeline-update"
        / "references"
        / "raw-to-matrix-build-registry.yaml"
    )


def _load_registry(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise MatrixEnsureError(f"raw-to-matrix registry 不存在: {path}")
    with path.open("r", encoding="utf-8") as fh:
        payload = yaml.safe_load(fh) or {}
    if not isinstance(payload, dict):
        raise MatrixEnsureError(f"raw-to-matrix registry 格式错误: {path}")
    return payload


def _match_contract(name: str, registry: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    for contract in registry.get("contracts", []) or []:
        matched, context = _match_any(contract.get("matrix_regex"), name)
        if not matched:
            continue
        build_spec = _render_build_spec(contract.get("build"), matrix_name=name, context=context)
        matrix_class = contract.get("matrix_class")
        if build_spec and isinstance(build_spec.get("md_meta"), dict):
            build_spec["md_meta"].setdefault("matrix_class", matrix_class or "raw_direct")
            if matrix_class == "source_normalized":
                build_spec["md_meta"].setdefault("derivation", contract.get("derivation", ""))
        return contract, build_spec
    default = registry.get("default", {})
    return {
        "id": "default",
        "status": default.get("status", "blocked_contract_missing"),
        "notes": default.get("notes", ""),
    }, None


def _match_any(patterns: list[str] | None, value: str) -> tuple[bool, dict[str, Any]]:
    if not patterns:
        return True, {}
    for pattern in patterns:
        match = re.search(pattern, value)
        if match:
            return True, dict(match.groupdict())
    return False, {}


def _render_build_spec(
    build: dict[str, Any] | None,
    *,
    matrix_name: str,
    context: dict[str, Any],
) -> dict[str, Any] | None:
    if not build:
        return None
    matrix_context = build.get("matrix_context") or {}
    specific_context = matrix_context.get(matrix_name, {})
    merged_context = {**context, **specific_context}
    base = {key: value for key, value in build.items() if key != "matrix_context"}
    merged = {**base, **specific_context}
    rendered = _render_value(merged, merged_context)
    if isinstance(rendered, dict):
        rendered["matrix_name"] = matrix_name
    return rendered


def _render_value(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        exact = _EXACT_PLACEHOLDER_RE.match(value)
        if exact:
            key = exact.group(1)
            return context.get(key, value)
        try:
            return value.format(**context)
        except (IndexError, KeyError):
            return value
    if isinstance(value, list):
        return [_render_value(item, context) for item in value]
    if isinstance(value, dict):
        return {key: _render_value(item, context) for key, item in value.items()}
    return value


def _load_raw(*, build_spec: dict[str, Any], project_root: Path) -> pd.DataFrame:
    loader = dict(build_spec.get("loader") or {})
    if build_spec.get("row_filter") and not loader.get("row_filter"):
        loader["row_filter"] = build_spec["row_filter"]
    raw_cache_dir = str(build_spec["raw_cache_dir"])
    dataset_dir = project_root / ".data" / "raw" / raw_cache_dir
    columns = loader.get("select_columns")
    df = _read_raw_files(dataset_dir, columns=columns, row_filters=_loader_row_filters(loader))
    date_col = str((build_spec.get("fields_spec") or {}).get("date_col") or build_spec.get("date_col") or "")
    unique_key = build_spec.get("unique_key") or []
    keys = [key for key in unique_key if key in df.columns]
    if keys and not df.empty:
        df = df.drop_duplicates(subset=keys, keep="last")
    return _apply_loader_ops(df, loader, date_col=date_col)


def _read_raw_files(
    dataset_dir: Path,
    *,
    columns: list[str] | None,
    row_filters: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    files = sorted(dataset_dir.glob("*.parquet"))
    if not files:
        raise MatrixEnsureError(f"raw 目录无 parquet: {dataset_dir}")
    frames: list[pd.DataFrame] = []
    for path in files:
        if columns is None:
            part = pd.read_parquet(path)
        else:
            import pyarrow.parquet as pq

            names = set(pq.read_schema(path).names)
            available = [col for col in columns if col in names]
            part = pd.read_parquet(path, columns=available) if available else pd.DataFrame()
            for col in columns:
                if col not in part.columns:
                    part[col] = pd.NA
            part = part[columns]
        if row_filters:
            part = _apply_row_filters(part, row_filters)
        frames.append(part)
    return pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0].copy()


def _loader_row_filters(loader: dict[str, Any]) -> list[dict[str, Any]]:
    row_filters: list[dict[str, Any]] = []
    row_filter = loader.get("row_filter")
    if row_filter:
        row_filters.append(row_filter)
    row_filters.extend(loader.get("row_filters") or [])
    return row_filters


def _apply_row_filters(df: pd.DataFrame, row_filters: list[dict[str, Any]]) -> pd.DataFrame:
    for row_filter in row_filters:
        column = row_filter.get("column")
        if column in df.columns:
            series = df[column].astype(str)
            if "contains" in row_filter:
                df = df[series.str.contains(str(row_filter["contains"]), na=False)]
            if "equals" in row_filter:
                df = df[series == str(row_filter["equals"])]
            if "regex" in row_filter:
                df = df[series.str.match(str(row_filter["regex"]), na=False)]
    return df


def _apply_loader_ops(
    df: pd.DataFrame,
    loader: dict[str, Any],
    *,
    date_col: str | None = None,
) -> pd.DataFrame:
    df = _apply_row_filters(df, _loader_row_filters(loader))
    add_constant = loader.get("add_constant_field")
    if add_constant:
        df = df.copy()
        df[str(add_constant["field"])] = add_constant.get("value", 1.0)

    derive_fields = []
    derive_field = loader.get("derive_field")
    if derive_field:
        derive_fields.append(derive_field)
    derive_fields.extend(loader.get("derive_fields") or [])
    for derive_field in derive_fields:
        df = _apply_derive_field(df, derive_field, date_col=date_col)

    dropna_subset = [col for col in loader.get("dropna_subset") or [] if col in df.columns]
    if dropna_subset:
        preserve_latest = pd.DataFrame()
        if loader.get("preserve_watermark_rows") and date_col and date_col in df.columns and not df.empty:
            dates = pd.to_datetime(df[date_col], errors="coerce")
            latest = dates.max()
            if pd.notna(latest):
                preserve_latest = df.loc[dates == latest].copy()
        df = df.dropna(subset=dropna_subset)
        if not preserve_latest.empty:
            remaining_dates = (
                pd.to_datetime(df[date_col], errors="coerce")
                if date_col in df.columns and not df.empty
                else pd.Series(dtype="datetime64[ns]")
            )
            latest = pd.to_datetime(preserve_latest[date_col], errors="coerce").max()
            if pd.notna(latest) and (remaining_dates.empty or not bool((remaining_dates == latest).any())):
                df = pd.concat([df, preserve_latest], ignore_index=True)

    dedupe_subset = [col for col in loader.get("drop_duplicates_subset") or [] if col in df.columns]
    if dedupe_subset:
        df = df.drop_duplicates(subset=dedupe_subset, keep="last")
    return df.reset_index(drop=True)


def _apply_derive_field(
    df: pd.DataFrame,
    derive_field: dict[str, Any],
    *,
    date_col: str | None,
) -> pd.DataFrame:
    name = str(derive_field.get("name") or "")
    if name == "date_days_since_epoch":
        source = str(derive_field.get("source") or date_col or "")
        if source not in df.columns:
            raise MatrixEnsureError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_days")
        dates = pd.to_datetime(df[source], errors="coerce")
        out = df.copy()
        out[target] = (dates - pd.Timestamp("1970-01-01")).dt.days
        return out
    if name == "year_end_date_from_year":
        source = str(derive_field.get("source") or "")
        if source not in df.columns:
            raise MatrixEnsureError(f"{name} missing raw column: {source}")
        target = str(derive_field.get("field") or f"{source}_date")
        years = pd.to_numeric(df[source], errors="coerce").astype("Int64")
        out = df.copy()
        out[target] = pd.to_datetime(years.astype("string") + "-12-31", errors="coerce")
        return out
    if name == "symbol_from_code_exchange":
        code_col = str(derive_field.get("code") or "")
        exchange_col = str(derive_field.get("exchange") or "")
        if code_col not in df.columns or exchange_col not in df.columns:
            raise MatrixEnsureError(f"{name} missing raw columns: {[code_col, exchange_col]}")
        target = str(derive_field.get("field") or "symbol")
        codes = df[code_col].astype(str).str.strip().str.zfill(6)
        exchanges = df[exchange_col].astype(str).str.strip().str.upper()
        out = df.copy()
        out[target] = codes + "." + exchanges
        return out
    if name == "report_key_from_year_id":
        year_col = str(derive_field.get("year") or "")
        id_col = str(derive_field.get("id") or "")
        if year_col not in df.columns or id_col not in df.columns:
            raise MatrixEnsureError(f"{name} missing raw columns: {[year_col, id_col]}")
        target = str(derive_field.get("field") or "report_key")
        years_num = pd.to_numeric(df[year_col], errors="coerce").astype("Int64")
        ids_num = pd.to_numeric(df[id_col], errors="coerce").astype("Int64")
        valid = years_num.notna() & ids_num.notna()
        keys = pd.Series(pd.NA, index=df.index, dtype="string")
        keys.loc[valid] = years_num.astype("string").loc[valid] + ":" + ids_num.astype("string").loc[valid]
        out = df.copy()
        out[target] = keys
        return out
    if name == "curve_key_from_curve_term":
        required = {"curve_code", "yield_type_code", "years_to_maturity"}
        missing = sorted(required.difference(df.columns))
        if missing:
            raise MatrixEnsureError(f"{name} missing raw columns: {missing}")
        out = df.copy()
        target = str(derive_field.get("field") or "curve_key")
        curve = pd.to_numeric(out["curve_code"], errors="coerce").astype("Int64").astype(str)
        ytype = pd.to_numeric(out["yield_type_code"], errors="coerce").astype("Int64").astype(str)
        term = out["years_to_maturity"].map(_format_term)
        out[target] = "curve" + curve + "_yt" + ytype + "_" + term + "y"
        return out
    raise MatrixEnsureError(f"unsupported derive_field: {name}")


def _format_term(value: object) -> str:
    number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
    if pd.isna(number):
        return str(value)
    number = float(number)
    return str(int(number)) if number.is_integer() else f"{number:g}"


def _prepare_fields_spec(
    fields_spec: dict[str, Any],
    *,
    matrix_root: Path,
    temp_matrix_root: Path,
    registry_path: Path,
    project_root: Path,
    seen: set[str],
) -> dict[str, Any]:
    spec = dict(fields_spec)
    calendar_from = spec.pop("calendar_dates_from_matrix", None)
    if calendar_from:
        ensure_matrix(
            str(calendar_from),
            matrix_root=matrix_root,
            temp_matrix_root=temp_matrix_root,
            registry_path=registry_path,
            project_root=project_root,
            _seen=seen,
        )
        df = pd.read_parquet(matrix_root / f"{calendar_from}.parquet")
        spec["calendar_dates"] = list(_matrix_dates(df))
    symbols_from = spec.pop("symbols_from_matrix", None)
    if symbols_from:
        ensure_matrix(
            str(symbols_from),
            matrix_root=matrix_root,
            temp_matrix_root=temp_matrix_root,
            registry_path=registry_path,
            project_root=project_root,
            _seen=seen,
        )
        df = pd.read_parquet(matrix_root / f"{symbols_from}.parquet")
        spec["symbols"] = [str(col) for col in df.columns]
    return spec


def _ensure_derived(
    name: str,
    build_spec: dict[str, Any],
    *,
    matrix_root: Path,
    temp_matrix_root: Path,
    registry_path: Path,
    project_root: Path,
    seen: set[str],
    contract_id: str,
) -> MatrixEnsureResult:
    parent_name = str(build_spec["derived_from_parent"])
    adj_name = str(build_spec["requires_matrix"])
    ensure_matrix(
        parent_name,
        matrix_root=matrix_root,
        temp_matrix_root=temp_matrix_root,
        registry_path=registry_path,
        project_root=project_root,
        _seen=seen,
    )
    ensure_matrix(
        adj_name,
        matrix_root=matrix_root,
        temp_matrix_root=temp_matrix_root,
        registry_path=registry_path,
        project_root=project_root,
        _seen=seen,
    )
    parent = pd.read_parquet(matrix_root / f"{parent_name}.parquet")
    adj = pd.read_parquet(matrix_root / f"{adj_name}.parquet")
    parent_single = _single_index_by_biz_date(parent)
    adj_single = _single_index_by_biz_date(adj)
    aligned = sparse_observation_asof_to_calendar(adj_single, parent_single.index)
    common = parent_single.columns.intersection(aligned.columns)
    derived = parent_single[common] * aligned[common]
    try:
        stacked = derived.stack(future_stack=True).dropna()
    except TypeError:
        stacked = derived.stack(dropna=True)
    long = stacked.rename("value").reset_index()
    index_cols = [col for col in long.columns if col != "value"]
    rename_map: dict[Any, str] = {}
    if index_cols:
        rename_map[index_cols[0]] = "date"
    if len(index_cols) > 1:
        rename_map[index_cols[1]] = "symbol"
    long = long.rename(columns=rename_map)[["date", "symbol", "value"]]
    paths = MatrixBuilder(matrix_root, temp_matrix_root=temp_matrix_root).build_from_raw(
        raw_df=long,
        matrix_name=name,
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "field": "value",
        },
        md_meta={
            "matrix_source": f"derived adjusted price: {parent_name} * {adj_name}",
            "matrix_class": "source_normalized",
            "derivation": str(build_spec.get("derivation") or f"{parent_name} * {adj_name}"),
            "transform_desc": "source_normalized adjusted price derived from parent price matrix and daily adjustment-factor matrix",
            "raw_path": str(matrix_root / f"{parent_name}.parquet"),
            "raw_fields": [parent_name, adj_name],
            "extract_snippet": "parent price * adjustment factor aligned by calendar",
            "scope": "A 股全市场",
            "adjusted": "后复权/复权因子口径",
            "frequency": "1d",
            "known_limitations": [
                "source_normalized matrix; parent and adjustment-factor matrices must be rebuilt first.",
            ],
        },
        user="agent",
        version="v1",
    )
    _refresh_catalog_and_state(matrix_root, project_root)
    return MatrixEnsureResult(name=name, status="built", paths=tuple(Path(path) for path in paths), contract_id=contract_id)


def _matrix_dates(df: pd.DataFrame) -> pd.DatetimeIndex:
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    return pd.DatetimeIndex(pd.to_datetime(values)).drop_duplicates().sort_values()


def _single_index_by_biz_date(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex):
        out = df.copy()
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index))
        return out
    level = "biz_date" if "biz_date" in df.index.names else df.index.names[-1]
    out = df.copy()
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(level)))
    return out.sort_index()


def _refresh_catalog_and_state(matrix_root: Path, project_root: Path) -> None:
    rebuild_catalog(matrix_root)
    expected_root = (project_root / ".data" / "matrix").resolve()
    try:
        if matrix_root.resolve() != expected_root:
            return
    except OSError:
        return
    try:
        from quant_core.state_index.scanner import scan_matrix

        scan_matrix()
    except Exception as exc:  # noqa: BLE001
        warnings.warn(
            f"[matrix.ensure] StateIndex matrix scan failed after ensure: {type(exc).__name__}: {exc}",
            stacklevel=2,
        )
