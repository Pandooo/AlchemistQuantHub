#!/usr/bin/env python3
"""Execute auto-ready matrix update nodes from the data-pipeline-update plan.

The script is intentionally narrow:
- read plan/build_spec from plan_matrix_updates.py
- execute only auto_ready / derived_auto_ready nodes
- use MatrixBuilder/MatrixUpdater, never direct ad-hoc matrix writes
- leave contract_candidate / blocked_custom_builder untouched
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_matrix_updates

from quant_core.data.adapter.event_state import sparse_observation_asof_to_calendar
from quant_core.data.matrix import MatrixAdapter, MatrixBuilder, MatrixUpdater
from quant_core.data.raw_layer import RawCatalog


PLANNED_STATUSES = {"auto_ready", "derived_auto_ready"}
DEFAULT_OVERLAP_DAYS = 10
MULTI_OUTPUT_EXTERNAL_CONTRACTS = {
    "gild_fund_portfolio_quarterly",
    "gild_holding_stat_qfii",
    "gogoal_industry_analyst_monthly",
    "gogoal_industry_analyst_monthly_ma7",
    "wind_fund_stock_portfolio_team",
    "wind_stock_valinfo_direct",
}
RQ_UNIVERSE_RE = re.compile(
    r"^ricequant_cn_eq_stock_universe_1d_index_(?P<code>\d{6})_(?P<exchange>[a-z0-9]+)_member$"
)


def _matrix_root(project_root: Path) -> Path:
    return project_root / ".data" / "matrix"


def _matrix_path(matrix_root: Path, matrix_name: str) -> Path:
    return Path(MatrixBuilder(matrix_root).route(matrix_name)["parquet_path"])


def _read_matrix(path: Path) -> pd.DataFrame:
    return MatrixAdapter(
        matrix_root=path.parent,
        code_style="wind",
        auto_update=False,
    ).get_matrix(path.stem, warn_stale=False)


def _matrix_dates(df: pd.DataFrame) -> pd.DatetimeIndex:
    idx = df.index
    if isinstance(idx, pd.MultiIndex):
        level = "biz_date" if "biz_date" in idx.names else idx.names[-1]
        values = idx.get_level_values(level)
    else:
        values = idx
    return pd.DatetimeIndex(pd.to_datetime(values)).drop_duplicates().sort_values()


def _matrix_time_range(path: Path) -> str | None:
    if not path.exists():
        return None
    df = _read_matrix(path)
    if df.empty:
        return None
    dates = _matrix_dates(df)
    if dates.empty:
        return None
    return f"{dates.min().date()} - {dates.max().date()}"


def _next_version(md_path: Path) -> str:
    if not md_path.exists():
        return "v1"
    text = md_path.read_text(encoding="utf-8")
    match = re.search(r"当前版本:\s*v(\d+)", text)
    if not match:
        return "v1"
    return f"v{int(match.group(1)) + 1}"


def _update_existing_md(
    *,
    matrix_name: str,
    project_root: Path,
    update_reason: str,
) -> None:
    """Update generated md metadata after MatrixUpdater incremental writes."""
    root = _matrix_root(project_root)
    md_path = root / f"{matrix_name}.md"
    matrix_path = root / f"{matrix_name}.parquet"
    if not md_path.exists() or not matrix_path.exists():
        return
    today = datetime.now(UTC).date().isoformat()
    version = _next_version(md_path)
    time_range = _matrix_time_range(matrix_path)
    text = md_path.read_text(encoding="utf-8")
    text = re.sub(r"- 更新时间: .+", f"- 更新时间: {today}", text)
    text = re.sub(
        r"- 当前版本: .+",
        f"- 当前版本: {version} (更新原因: {update_reason})",
        text,
    )
    if time_range:
        text = re.sub(r"- 时间范围: .+", f"- 时间范围: {time_range}", text)
    md_path.write_text(text, encoding="utf-8")


def _catalog(project_root: Path) -> RawCatalog:
    return RawCatalog(
        registry_path=project_root / "data" / "registry.yaml",
        raw_root=project_root / ".data" / "raw",
    )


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


def _read_raw_files(
    dataset_dir: Path,
    *,
    columns: list[str] | None,
    start: pd.Timestamp | None,
    row_filters: list[dict[str, Any]] | None = None,
) -> pd.DataFrame:
    files = sorted(dataset_dir.glob("*.parquet"))
    if start is not None:
        selected: list[Path] = []
        for path in files:
            if path.stem.isdigit():
                if int(path.stem) >= int(start.year):
                    selected.append(path)
            else:
                selected.append(path)
        files = selected
    if not files:
        return pd.DataFrame(columns=columns or [])
    frames = []
    for path in files:
        if columns is None:
            part = pd.read_parquet(path)
        else:
            import pyarrow.parquet as pq

            names = set(pq.read_schema(path).names)
            available = [col for col in columns if col in names]
            if available:
                part = pd.read_parquet(path, columns=available)
            else:
                part = pd.DataFrame()
            for col in columns:
                if col not in part.columns:
                    part[col] = pd.NA
            part = part[columns]
        if row_filters:
            part = _apply_row_filters(part, row_filters)
        frames.append(part)
    return pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0].copy()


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
        name = str(derive_field.get("name") or "")
        if name == "date_days_since_epoch":
            source = str(derive_field.get("source") or date_col or "")
            if source not in df.columns:
                raise ValueError(f"{name} missing raw column: {source}")
            target = str(derive_field.get("field") or f"{source}_days")
            dates = pd.to_datetime(df[source], errors="coerce")
            df = df.copy()
            df[target] = (dates - pd.Timestamp("1970-01-01")).dt.days
        elif name == "year_end_date_from_year":
            source = str(derive_field.get("source") or "")
            if source not in df.columns:
                raise ValueError(f"{name} missing raw column: {source}")
            target = str(derive_field.get("field") or f"{source}_date")
            years = pd.to_numeric(df[source], errors="coerce").astype("Int64")
            year_text = years.astype("string")
            df = df.copy()
            df[target] = pd.to_datetime(year_text + "-12-31", errors="coerce")
        elif name == "symbol_from_code_exchange":
            code_col = str(derive_field.get("code") or "")
            exchange_col = str(derive_field.get("exchange") or "")
            if code_col not in df.columns or exchange_col not in df.columns:
                raise ValueError(f"{name} missing raw columns: {[code_col, exchange_col]}")
            target = str(derive_field.get("field") or "symbol")
            codes = df[code_col].astype(str).str.strip().str.zfill(6)
            exchanges = df[exchange_col].astype(str).str.strip().str.upper()
            df = df.copy()
            df[target] = codes + "." + exchanges
        elif name == "report_key_from_year_id":
            year_col = str(derive_field.get("year") or "")
            id_col = str(derive_field.get("id") or "")
            if year_col not in df.columns or id_col not in df.columns:
                raise ValueError(f"{name} missing raw columns: {[year_col, id_col]}")
            target = str(derive_field.get("field") or "report_key")
            years_num = pd.to_numeric(df[year_col], errors="coerce").astype("Int64")
            ids_num = pd.to_numeric(df[id_col], errors="coerce").astype("Int64")
            valid = years_num.notna() & ids_num.notna()
            keys = pd.Series(pd.NA, index=df.index, dtype="string")
            years = years_num.astype("string")
            ids = ids_num.astype("string")
            keys.loc[valid] = years.loc[valid] + ":" + ids.loc[valid]
            df = df.copy()
            df[target] = keys
        elif name == "curve_key_from_curve_term":
            required = {"curve_code", "yield_type_code", "years_to_maturity"}
            missing = sorted(required.difference(df.columns))
            if missing:
                raise ValueError(f"{name} missing raw columns: {missing}")

            def _term(value: object) -> str:
                number = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
                if pd.isna(number):
                    return str(value)
                number = float(number)
                return str(int(number)) if number.is_integer() else f"{number:g}"

            df = df.copy()
            target = str(derive_field.get("field") or "curve_key")
            curve = pd.to_numeric(df["curve_code"], errors="coerce").astype("Int64").astype(str)
            ytype = pd.to_numeric(df["yield_type_code"], errors="coerce").astype("Int64").astype(str)
            term = df["years_to_maturity"].map(_term)
            df[target] = "curve" + curve + "_yt" + ytype + "_" + term + "y"
        else:
            raise ValueError(f"unsupported derive_field: {name}")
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
    complete = loader.get("complete_snapshot_symbols")
    if complete:
        snapshot_date_col = str(complete.get("date_col") or date_col or "")
        symbol_col = str(complete.get("symbol_col") or "")
        field = str(complete.get("field") or "")
        required = {snapshot_date_col, symbol_col, field}
        missing = sorted(col for col in required if col not in df.columns)
        if missing:
            raise ValueError(f"complete_snapshot_symbols missing raw columns: {missing}")
        fill_value = complete.get("fill_value", 0.0)
        dates = pd.DatetimeIndex(pd.to_datetime(df[snapshot_date_col], errors="coerce").dropna().unique()).sort_values()
        symbols = pd.Index(df[symbol_col].dropna().astype(str).drop_duplicates().sort_values())
        base = pd.MultiIndex.from_product([dates, symbols], names=[snapshot_date_col, symbol_col]).to_frame(index=False)
        current = df.copy()
        current[snapshot_date_col] = pd.to_datetime(current[snapshot_date_col], errors="coerce")
        current[symbol_col] = current[symbol_col].astype(str)
        current = current.drop_duplicates([snapshot_date_col, symbol_col], keep="last")
        df = base.merge(current, on=[snapshot_date_col, symbol_col], how="left")
        df[field] = df[field].fillna(fill_value)
    return df.reset_index(drop=True)


def _load_raw(
    *,
    build_spec: dict[str, Any],
    project_root: Path,
    start: pd.Timestamp | None,
) -> pd.DataFrame:
    raw_spec = None
    if build_spec.get("raw_dataset"):
        catalog = _catalog(project_root)
        raw_spec = catalog.get(str(build_spec["raw_dataset"]))
    loader = dict(build_spec.get("loader") or {})
    if build_spec.get("row_filter") and not loader.get("row_filter"):
        loader["row_filter"] = build_spec["row_filter"]
    columns = loader.get("select_columns")
    raw_cache_dir = (
        str(raw_spec.cache_dir)
        if raw_spec is not None
        else str(build_spec["raw_cache_dir"])
    )
    dataset_dir = project_root / ".data" / "raw" / raw_cache_dir
    df = _read_raw_files(
        dataset_dir,
        columns=columns,
        start=start,
        row_filters=_loader_row_filters(loader),
    )
    date_col = (
        str(raw_spec.date_col)
        if raw_spec is not None
        else str(build_spec.get("date_col") or "")
    )
    if start is not None and date_col and date_col in df.columns and not df.empty:
        dates = pd.to_datetime(df[date_col], errors="coerce")
        df = df[dates >= start]
    unique_key = raw_spec.unique_key if raw_spec is not None else build_spec.get("unique_key", [])
    keys = [key for key in unique_key if key in df.columns]
    if keys and not df.empty:
        df = df.drop_duplicates(subset=keys, keep="last")
    return _apply_loader_ops(df, loader, date_col=date_col)


def _prepare_fields_spec(
    fields_spec: dict[str, Any],
    *,
    project_root: Path,
) -> dict[str, Any]:
    spec = dict(fields_spec)
    matrix_root = _matrix_root(project_root)
    calendar_from = spec.pop("calendar_dates_from_matrix", None)
    if calendar_from:
        df = _read_matrix(_matrix_path(matrix_root, str(calendar_from)))
        spec["calendar_dates"] = list(_matrix_dates(df))
    symbols_from = spec.pop("symbols_from_matrix", None)
    if symbols_from:
        df = _read_matrix(_matrix_path(matrix_root, str(symbols_from)))
        spec["symbols"] = [str(col) for col in df.columns]
    return spec


def _run_incremental_node(
    node: dict[str, Any],
    *,
    project_root: Path,
    execute: bool,
) -> dict[str, Any]:
    build = node["build_spec"]
    loader = build.get("loader") or {}
    overlap_days = int(loader.get("overlap_days", DEFAULT_OVERLAP_DAYS))
    fields_spec = _prepare_fields_spec(build["fields_spec"], project_root=project_root)
    updater = MatrixUpdater(_matrix_root(project_root))

    def callback(last_date: str | None) -> pd.DataFrame:
        start = None
        if last_date:
            start = pd.Timestamp(last_date).normalize() - pd.Timedelta(days=overlap_days)
        return _load_raw(build_spec=build, project_root=project_root, start=start)

    if not execute:
        matrix_path = _matrix_path(_matrix_root(project_root), str(node["code"]))
        last_date = None
        if matrix_path.exists():
            dates = _matrix_dates(_read_matrix(matrix_path))
            if len(dates):
                last_date = str(dates.max().date())
        preview = callback(last_date)
        return {
            "status": "dry_run",
            "overlap_days": overlap_days,
            "last_date": last_date,
            "raw_rows_overlap_preview": int(len(preview)),
        }

    paths = updater.update(
        node["code"],
        mode="incremental",
        form=str(build["form"]),
        fields_spec=fields_spec,
        incremental_callback=callback,
    )
    _update_existing_md(
        matrix_name=node["code"],
        project_root=project_root,
        update_reason=f"data-pipeline-update incremental overlap {overlap_days}d",
    )
    return {
        "status": "done",
        "paths": [str(path) for path in paths],
        "time_range": _matrix_time_range(_matrix_path(_matrix_root(project_root), str(node["code"]))),
    }


def _run_rebuild_node(
    node: dict[str, Any],
    *,
    project_root: Path,
    execute: bool,
) -> dict[str, Any]:
    build = node["build_spec"]
    raw_df = _load_raw(build_spec=build, project_root=project_root, start=None)
    fields_spec = _prepare_fields_spec(build["fields_spec"], project_root=project_root)
    if not execute:
        return {"status": "dry_run", "raw_rows": int(len(raw_df))}

    version = _next_version(_matrix_path(_matrix_root(project_root), str(node["code"])).with_suffix(".md"))
    paths = MatrixBuilder(_matrix_root(project_root)).build_from_raw(
        raw_df=raw_df,
        matrix_name=node["code"],
        form=str(build["form"]),
        fields_spec=fields_spec,
        md_meta=build["md_meta"],
        user="agent",
        version=version,
    )
    return {
        "status": "done",
        "paths": [str(path) for path in paths],
        "time_range": _matrix_time_range(_matrix_path(_matrix_root(project_root), str(node["code"]))),
    }


def _single_index_by_biz_date(df: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(df.index, pd.MultiIndex):
        out = df.copy()
        out.index = pd.DatetimeIndex(pd.to_datetime(out.index))
        return out
    level = "biz_date" if "biz_date" in df.index.names else df.index.names[-1]
    out = df.copy()
    out.index = pd.DatetimeIndex(pd.to_datetime(out.index.get_level_values(level)))
    return out.sort_index()


def _run_derived_node(
    node: dict[str, Any],
    *,
    project_root: Path,
    execute: bool,
) -> dict[str, Any]:
    build = node["build_spec"]
    matrix_root = _matrix_root(project_root)
    parent_name = str(build["derived_from_parent"])
    adj_name = str(build["requires_matrix"])
    parent = _read_matrix(_matrix_path(matrix_root, parent_name))
    adj = _read_matrix(_matrix_path(matrix_root, adj_name))
    target_path = _matrix_path(matrix_root, str(node["code"]))
    last_date = None
    if target_path.exists():
        target = _read_matrix(target_path)
        dates = _matrix_dates(target)
        if len(dates):
            last_date = dates.max()
    start = (
        last_date.normalize() - pd.Timedelta(days=DEFAULT_OVERLAP_DAYS)
        if last_date is not None
        else None
    )

    parent_single = _single_index_by_biz_date(parent)
    if start is not None:
        parent_single = parent_single[parent_single.index >= start]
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
    long = long.rename(columns=rename_map)
    long = long[["date", "symbol", "value"]]
    if not execute:
        return {"status": "dry_run", "raw_rows": int(len(long)), "parent": parent_name, "adj": adj_name}

    updater = MatrixUpdater(matrix_root)

    def callback(_: str | None) -> pd.DataFrame:
        return long

    paths = updater.update(
        node["code"],
        mode="incremental",
        form="OTV",
        fields_spec={
            "date_col": "date",
            "ann_date_col": "date",
            "biz_date_col": "date",
            "symbol_col": "symbol",
            "field": "value",
        },
        incremental_callback=callback,
    )
    _update_existing_md(
        matrix_name=node["code"],
        project_root=project_root,
        update_reason="data-pipeline-update derived overlap 10d",
    )
    return {
        "status": "done",
        "paths": [str(path) for path in paths],
        "time_range": _matrix_time_range(_matrix_path(matrix_root, str(node["code"]))),
    }


def _build_gild_citic_index_map(*, project_root: Path, execute: bool) -> dict[str, Any]:
    raw_index = pd.read_parquet(
        project_root / ".data" / "raw" / "gild" / "cn_eq_index_basicinfo" / "all.parquet"
    )
    industry = pd.read_parquet(
        project_root / ".data" / "raw" / "gild" / "cn_eq_stock_industry" / "classification.parquet"
    )
    code_map = (
        industry.loc[
            industry["standard"].eq(37) & industry["ifperformed"].eq(1),
            ["firstindustrycode", "firstindustryname"],
        ]
        .drop_duplicates()
        .copy()
    )
    code_map["industry_name_key"] = code_map["firstindustryname"].astype(str).str.strip()

    selected = raw_index.loc[
        raw_index["industrystandard"].eq(37)
        & raw_index["indextype"].eq(30)
        & raw_index["componenttype"].eq(1001)
        & raw_index["indexdesigntype"].eq(1)
        & raw_index["relationship"].eq(5)
        & raw_index["enddate"].isna(),
        ["secucode", "secuabbr"],
    ].copy()
    selected = selected[selected["secucode"].astype(str).str.fullmatch(r"CI005\d{3}", na=False)]
    selected["industry_name_key"] = (
        selected["secuabbr"].astype(str).str.replace(r"^中信", "", regex=True).str.strip()
    )
    mapped = selected.merge(code_map, on="industry_name_key", how="left")
    mapped["firstindustrycode"] = pd.to_numeric(mapped["firstindustrycode"], errors="coerce")
    mapped = mapped.dropna(subset=["firstindustrycode"]).sort_values("secucode")
    if not execute:
        return {
            "status": "dry_run_external",
            "mapped_rows": int(len(mapped)),
            "missing_rows": int(len(selected) - len(mapped)),
        }

    today = datetime.now(UTC).date().isoformat()
    paths = MatrixBuilder(_matrix_root(project_root)).build_from_raw(
        raw_df=mapped,
        matrix_name="gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode",
        form="OV",
        fields_spec={"symbol_col": "secucode", "field": "firstindustrycode"},
        md_meta={
            "matrix_source": "gild.cn_eq_index_basicinfo + gild.cn_eq_stock_industry standard=37",
            "transform_desc": (
                "OV static mapping: CITIC 2019 level-1 industry index code -> "
                "Gild stock-industry firstindustrycode, joined by current industry Chinese name."
            ),
            "initialized_at": today,
            "updated_at": today,
            "initialized_by": "agent",
            "update_reason": "data-pipeline-update external refresh",
            "raw_path": ".data/raw/gild/cn_eq_index_basicinfo/",
            "raw_fields": [
                "secucode",
                "secuabbr",
                "industrystandard",
                "industrytype",
                "indextype",
                "componenttype",
                "indexdesigntype",
                "relationship",
                "firstindustrycode",
                "firstindustryname",
            ],
            "extract_snippet": (
                "filter industrystandard=37, indextype=30, componenttype=1001, "
                "indexdesigntype=1, relationship=5, active CI005*** first-level indexes; "
                "join current standard=37 firstindustryname after removing prefix."
            ),
            "scope": "CITIC 2019 level-1 A-share industry indexes, 30 industries",
            "time_range": f"static snapshot, current raw as of {today}",
            "adjusted": "not applicable",
            "frequency": "static",
            "known_limitations": [
                "Static dictionary mapping; historical stock membership still comes from gild_cn_eq_stock_industry_zx1_firstindustrycode event_state_snapshot.",
                "Index quote CI005030 starts in 2017; before that date the industry can be present in stock industry mapping but has no tradable index quote.",
            ],
        },
        user="agent",
        version=_next_version(
            _matrix_root(project_root)
            / "gild_cn_eq_index_basicinfo_static_citic1_firstindustrycode.md"
        ),
    )
    return {"status": "done", "paths": [str(path) for path in paths], "mapped_rows": int(len(mapped))}


def _import_from_script_dir(script_dir: Path, module_name: str) -> Any:
    sys.path.insert(0, str(script_dir))
    try:
        if module_name in sys.modules:
            del sys.modules[module_name]
        return __import__(module_name)
    finally:
        try:
            sys.path.remove(str(script_dir))
        except ValueError:
            pass


def _run_gild_fund_portfolio_builder(*, project_root: Path, execute: bool) -> dict[str, Any]:
    script_dir = project_root / "data" / "pipeline" / "sources" / "gild" / "cn_fund_portfolio"
    flow = _import_from_script_dir(script_dir, "build_industry_flow_matrix")
    team = _import_from_script_dir(script_dir, "build_team_fund_factor_matrix")
    long, flow_summary = flow.build_long_frame()
    fund_scores, industry_scores, team_summary = team.build_frames()
    summary = {"flow": flow_summary, "team": team_summary}
    if not execute:
        return {"status": "dry_run_external", "summary": summary}
    paths = []
    paths.extend(flow.write_matrices(long))
    paths.extend(team.write_matrices(fund_scores, industry_scores))
    return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}


def _run_gild_holding_stat_builder(*, project_root: Path, execute: bool) -> dict[str, Any]:
    script_dir = project_root / "data" / "pipeline" / "sources" / "gild" / "cn_eq_stock_holding_stat"
    builder = _import_from_script_dir(script_dir, "build_holding_stat_matrices")
    raw = builder._load_raw()
    summary = builder.build_summary(raw)
    if not execute:
        return {"status": "dry_run_external", "summary": summary}
    paths = builder.write_matrices(raw)
    return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}


def _run_gogoal_industry_analyst_builder(
    *,
    project_root: Path,
    execute: bool,
    ma_window: int = 1,
    suffix: str = "",
) -> dict[str, Any]:
    script_dir = (
        project_root
        / "data"
        / "pipeline"
        / "sources"
        / "gogoal"
        / "cn_eq_industry_analyst_prosperity"
    )
    builder = _import_from_script_dir(script_dir, "build_analyst_base_matrices")
    frames, panel, selected, summary = builder.build_frames(ma_window=ma_window)
    if not execute:
        return {"status": "dry_run_external", "summary": summary}
    paths = builder.write_matrices(
        frames,
        panel,
        selected,
        summary,
        suffix=suffix,
        ma_window=ma_window,
    )
    return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}


def _run_wind_stock_valinfo_builder(*, project_root: Path, execute: bool) -> dict[str, Any]:
    script_dir = project_root / "data" / "pipeline" / "sources" / "wind" / "cn_eq_stock_valinfo"
    builder = _import_from_script_dir(script_dir, "build_valinfo_matrix")
    raw = builder._load_raw()
    summary = builder.build_summary(raw)
    if not execute:
        return {"status": "dry_run_external", "summary": summary}
    paths = builder.write_matrices(raw)
    return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}


def _run_wind_fund_stock_portfolio_builder(*, project_root: Path, execute: bool) -> dict[str, Any]:
    script_dir = project_root / "data" / "pipeline" / "sources" / "wind" / "cn_fund_stock_portfolio"
    long_builder = _import_from_script_dir(script_dir, "build_portfolio_long_matrix")
    team_builder = _import_from_script_dir(script_dir, "build_team_fund_factor_matrix")
    raw = long_builder._load_raw()
    long_summary = long_builder.build_summary(raw)
    fund_scores, industry_scores, team_summary = team_builder.build_frames()
    summary = {"long": long_summary, "team": team_summary}
    if not execute:
        return {"status": "dry_run_external", "summary": summary}
    paths = [long_builder.write_matrix(raw)]
    paths.extend(team_builder.write_matrices(fund_scores, industry_scores))
    return {"status": "done", "paths": [str(path) for path in paths], "summary": summary}


def _run_external_node(
    node: dict[str, Any],
    *,
    project_root: Path,
    execute: bool,
) -> dict[str, Any]:
    if not execute:
        return {"status": "dry_run_external", "runner": node.get("runner")}
    if node["contract_id"] == "builtin_universe_membership":
        from quant_core.data.universe_membership import build_membership_matrix_by_name

        paths = build_membership_matrix_by_name(
            node["code"],
            project_root=project_root,
            matrix_root=_matrix_root(project_root),
            force=True,
        )
        return {"status": "done", "paths": [str(path) for path in (paths or [])]}
    if node["contract_id"] == "gild_industry_matrix":
        from data.pipeline.sources.gild.cn_eq_stock_industry.build_industry_matrix import build_matrix

        scheme = "zx1" if "_zx1_" in node["code"] else "sw1"
        summary = build_matrix(scheme, dry_run=False)
        return {"status": "done", "summary": summary}
    if node["contract_id"] == "gild_index_basicinfo_citic1_map":
        return _build_gild_citic_index_map(project_root=project_root, execute=execute)
    if node["contract_id"] == "gild_fund_portfolio_quarterly":
        return _run_gild_fund_portfolio_builder(project_root=project_root, execute=execute)
    if node["contract_id"] == "gild_holding_stat_qfii":
        return _run_gild_holding_stat_builder(project_root=project_root, execute=execute)
    if node["contract_id"] == "gogoal_industry_analyst_monthly":
        return _run_gogoal_industry_analyst_builder(project_root=project_root, execute=execute)
    if node["contract_id"] == "gogoal_industry_analyst_monthly_ma7":
        return _run_gogoal_industry_analyst_builder(
            project_root=project_root,
            execute=execute,
            ma_window=7,
            suffix="ma7",
        )
    if node["contract_id"] == "wind_stock_valinfo_direct":
        return _run_wind_stock_valinfo_builder(project_root=project_root, execute=execute)
    if node["contract_id"] == "wind_fund_stock_portfolio_team":
        return _run_wind_fund_stock_portfolio_builder(project_root=project_root, execute=execute)
    return {"status": "skipped_unsupported_external", "runner": node.get("runner")}


def _is_ricequant_universe_node(node: dict[str, Any]) -> re.Match[str] | None:
    if node.get("contract_id") != "builtin_universe_membership":
        return None
    return RQ_UNIVERSE_RE.fullmatch(str(node["code"]))


def _load_ricequant_component_slices(
    *,
    project_root: Path,
    target_codes: set[str],
) -> dict[str, pd.DataFrame]:
    """Scan the large index component raw once and keep only requested indices."""
    raw_dir = project_root / ".data" / "raw" / "ricequant" / "cn_indx_component"
    columns = ["index_id", "secu_code", "date"]
    buckets: dict[str, list[pd.DataFrame]] = {code: [] for code in target_codes}
    for path in sorted(raw_dir.glob("*.parquet")):
        frame = pd.read_parquet(path, columns=columns)
        raw_index = frame["index_id"].astype(str).str.strip()
        raw_code = raw_index.str.split(".", n=1).str[0].str.zfill(6)
        mask = raw_code.isin(target_codes)
        if not bool(mask.any()):
            continue
        selected = frame.loc[mask].copy()
        selected["_target_code"] = raw_code.loc[mask].to_numpy()
        for code, group in selected.groupby("_target_code", sort=False):
            buckets.setdefault(str(code), []).append(group.drop(columns=["_target_code"]))

    return {
        code: (
            pd.concat(frames, ignore_index=True)
            if frames
            else pd.DataFrame(columns=columns)
        )
        for code, frames in buckets.items()
    }


def _prepare_ricequant_universe_context(
    nodes: list[dict[str, Any]],
    *,
    project_root: Path,
) -> dict[str, Any]:
    from quant_core.data.universe_membership import load_calendar, load_raw_dataset

    codes = {
        match.group("code")
        for node in nodes
        if (match := _is_ricequant_universe_node(node)) is not None
    }
    return {
        "component_by_code": _load_ricequant_component_slices(
            project_root=project_root,
            target_codes=codes,
        ),
        "instruments": load_raw_dataset("rq_cn_indx_instrument", project_root=project_root),
        "calendar": load_calendar(project_root=project_root, matrix_root=_matrix_root(project_root)),
    }


def _run_ricequant_universe_node(
    node: dict[str, Any],
    *,
    project_root: Path,
    execute: bool,
    context: dict[str, Any] | None,
) -> dict[str, Any]:
    match = _is_ricequant_universe_node(node)
    if match is None:
        raise ValueError(f"not a RiceQuant universe node: {node['code']}")
    if not execute:
        return {"status": "dry_run_external", "runner": node.get("runner")}
    if context is None:
        context = _prepare_ricequant_universe_context([node], project_root=project_root)

    from quant_core.data.universe_membership import build_index_membership_matrix

    code = match.group("code")
    exchange = match.group("exchange").upper()
    component_raw = context["component_by_code"].get(code)
    if component_raw is None or component_raw.empty:
        raise ValueError(f"rq_cn_indx_component has no rows for index code {code}")
    paths = build_index_membership_matrix(
        f"{code}.{exchange}",
        project_root=project_root,
        matrix_root=_matrix_root(project_root),
        force=True,
        component_raw=component_raw,
        instruments=context["instruments"],
        calendar=context["calendar"],
    )
    return {
        "status": "done",
        "paths": [str(path) for path in (paths or [])],
        "raw_rows": int(len(component_raw)),
    }


def _priority(node: dict[str, Any]) -> tuple[int, str]:
    cid = node.get("contract_id")
    code = node["code"]
    if cid == "ricequant_quote_1d_direct_fields":
        return (10, code)
    if cid in {
        "ricequant_valuation_1d_direct_fields",
        "ricequant_turnover_1d_direct_fields",
        "ricequant_profitability_1d_direct_fields",
        "ricequant_vwap_1d_direct",
        "ricequant_index_quote_1d_close_direct",
    }:
        return (20, code)
    if cid == "ricequant_adj_factor_event_pit":
        return (25, code)
    if cid == "ricequant_quote_1d_daily_adj_factor":
        return (30, code)
    if cid in {"ricequant_sparse_status_flags", "ricequant_basicinfo_listed_date_snapshot"}:
        return (35, code)
    if node.get("contract_status") == "derived_auto_ready":
        return (40, code)
    if cid in {"builtin_universe_membership", "gild_industry_matrix"}:
        return (50, code)
    if cid == "wind_stock_valinfo_direct":
        return (55, code)
    if cid == "wind_fund_stock_portfolio_team":
        return (60, code)
    return (100, code)


def _node_changed_since(node: dict[str, Any], since: pd.Timestamp | None) -> bool:
    if since is None:
        return True
    dates: list[pd.Timestamp] = []
    for key in ("target_watermark", "previous_watermark"):
        value = node.get(key)
        if value:
            parsed = pd.Timestamp(value)
            if not pd.isna(parsed):
                dates.append(parsed.normalize())
    for raw in node.get("raws") or []:
        watermark = raw.get("watermark")
        if watermark:
            parsed = pd.Timestamp(watermark)
            if not pd.isna(parsed):
                dates.append(parsed.normalize())
        mtime = raw.get("mtime")
        if mtime:
            parsed = pd.Timestamp(datetime.fromtimestamp(float(mtime), tz=UTC))
            if not pd.isna(parsed):
                dates.append(parsed.tz_convert(None).normalize())
    return bool(dates and max(dates) >= since.normalize())


def run(
    project_root: Path,
    *,
    execute: bool,
    only: set[str] | None = None,
    since: pd.Timestamp | None = None,
) -> dict[str, Any]:
    plan = plan_matrix_updates.build_plan(project_root, include_watermark=True)
    nodes = [
        node for node in plan["matrix_nodes"]
        if node.get("contract_status") in PLANNED_STATUSES
    ]
    if only:
        nodes = [node for node in nodes if node["code"] in only]
    nodes = [node for node in nodes if _node_changed_since(node, since)]
    nodes = sorted(nodes, key=_priority)
    ricequant_universe_context = (
        _prepare_ricequant_universe_context(nodes, project_root=project_root)
        if execute and any(_is_ricequant_universe_node(node) for node in nodes)
        else None
    )

    results: list[dict[str, Any]] = []
    external_results_by_contract: dict[str, dict[str, Any]] = {}
    for node in nodes:
        try:
            if _is_ricequant_universe_node(node):
                detail = _run_ricequant_universe_node(
                    node,
                    project_root=project_root,
                    execute=execute,
                    context=ricequant_universe_context,
                )
            elif node.get("contract_status") == "derived_auto_ready":
                detail = _run_derived_node(node, project_root=project_root, execute=execute)
            elif node.get("build_spec"):
                action = str(node.get("action") or "")
                if action == "matrix_incremental":
                    detail = _run_incremental_node(node, project_root=project_root, execute=execute)
                else:
                    detail = _run_rebuild_node(node, project_root=project_root, execute=execute)
            else:
                contract_id = str(node.get("contract_id") or "")
                if execute and contract_id in external_results_by_contract:
                    detail = {
                        "status": "done_reused_external",
                        "original": external_results_by_contract[contract_id],
                    }
                else:
                    detail = _run_external_node(node, project_root=project_root, execute=execute)
                    if execute and contract_id in MULTI_OUTPUT_EXTERNAL_CONTRACTS:
                        external_results_by_contract[contract_id] = detail.copy()
            status = detail.pop("status", "done")
        except Exception as exc:  # noqa: BLE001
            status = "failed"
            detail = {"error": f"{type(exc).__name__}: {exc}"}
        results.append(
            {
                "code": node["code"],
                "contract_id": node.get("contract_id"),
                "action": node.get("action"),
                "status": status,
                **detail,
            }
        )
        if status == "failed":
            break
    counts: dict[str, int] = {}
    for row in results:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {"execute": execute, "counts": counts, "results": results}


def main() -> int:
    parser = argparse.ArgumentParser(description="Execute planned auto-ready matrix updates.")
    parser.add_argument("--root", default=".", help="AQH project root")
    parser.add_argument("--execute", action="store_true", help="write matrix outputs")
    parser.add_argument("--matrix", action="append", default=[], help="limit to matrix name; repeatable")
    parser.add_argument("--since", help="only execute nodes whose raw watermark or mtime is on/after YYYY-MM-DD")
    parser.add_argument("--json", action="store_true", help="emit JSON")
    args = parser.parse_args()

    since = pd.Timestamp(args.since) if args.since else None
    payload = run(
        Path(args.root).resolve(),
        execute=args.execute,
        only=set(args.matrix) or None,
        since=since,
    )
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    else:
        print("execute=%s counts=%s" % (payload["execute"], json.dumps(payload["counts"], ensure_ascii=False)))
        for row in payload["results"]:
            print(f"- {row['status']}: {row['code']} ({row['contract_id']})")
            if row.get("time_range"):
                print(f"  time_range={row['time_range']}")
            if row.get("error"):
                print(f"  error={row['error']}")
    return 0 if not any(row["status"] == "failed" for row in payload["results"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
