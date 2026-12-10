"""Pool Skill 源无关构建引擎 — 支持宽表掩码 / 长表成分 / PIT 进出区间回放。

无外部框架依赖、无数据源预设：
- 宽表布尔/0-1 矩阵 (``date × symbol``)
- 长表成分记录 (``date, symbol[, in_pool]``)
- PIT 成分进出区间 (``symbol, entry_date, exit_date`` + 交易日历，按 ``[entry_date, exit_date)`` 回放，杜绝前视偏差)
- 零依赖 Class-Based 脚本基类 ``BasePool``，支持同事在 ``data/pool/<name>.py`` 编写并执行
"""

from __future__ import annotations

import importlib.util
import inspect
import os
import re
import shutil
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from .manifest import (
    MANIFEST_FILENAME,
    AssetStatus,
    PoolContract,
    PoolLineage,
    PoolManifest,
    PoolState,
    atomic_write_text,
    dir_size_and_files,
    validate_pool_name,
    write_parquet_with_manifest,
)
from .symbols import normalize_columns, normalize_symbol_series

PoolInputFormat = Literal["auto", "wide", "long", "intervals"]

_DATE_ALIASES = frozenset({"date", "trade_date", "tradingday", "trading_day", "datetime", "日期", "交易日期"})
_SYM_ALIASES = frozenset({"symbol", "secucode", "code", "ts_code", "ticker", "stock", "order_book_id", "代码", "证券代码"})
_ENTRY_ALIASES = frozenset({"entry_date", "in_date", "indate", "start_date", "effective_date", "纳入日期"})
_EXIT_ALIASES = frozenset({"exit_date", "out_date", "outdate", "end_date", "remove_date", "剔除日期"})


def read_tabular(path: str | Path, *, sheet_name: str | int = 0, **read_kwargs: Any) -> pd.DataFrame:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"输入文件不存在: {p}")
    ext = p.suffix.lower()
    if ext in (".parquet", ".pq"):
        return pd.read_parquet(p, **read_kwargs)
    if ext == ".csv":
        return pd.read_csv(p, **read_kwargs)
    if ext == ".tsv":
        return pd.read_csv(p, sep="\t", **read_kwargs)
    if ext in (".xlsx", ".xls", ".xlsm"):
        return pd.read_excel(p, sheet_name=sheet_name, **read_kwargs)
    if ext in (".jsonl", ".ndjson"):
        return pd.read_json(p, lines=True, **read_kwargs)
    if ext == ".json":
        return pd.read_json(p, **read_kwargs)
    if ext == ".feather":
        return pd.read_feather(p, **read_kwargs)
    raise ValueError(f"不支持的文件格式 {ext!r}")


def intervals_to_pool_mask(
    intervals_df: pd.DataFrame,
    *,
    symbol_col: str,
    entry_col: str,
    exit_col: str | None = None,
    calendar: Sequence[Any] | pd.DatetimeIndex | None = None,
    normalize_symbols: bool = True,
) -> pd.DataFrame:
    """将 PIT 成分进出区间表 ``[entry_date, exit_date)`` 回放为严格 PIT 日频布尔掩码。

    - ``exit_date`` 为空（NaT/None）表示截至日历末日仍在池内；
    - ``calendar`` 省略时，默认生成从最早 ``entry_date`` 到最晚事件日的工作日历（强烈建议传入真实交易日历）。
    """
    required = {symbol_col, entry_col}
    if exit_col is not None:
        required.add(exit_col)
    missing = required - set(intervals_df.columns)
    if missing:
        raise ValueError(f"intervals_to_pool_mask 缺少列: {sorted(missing)}")

    work = intervals_df[list(required)].copy()
    work["_sym"] = (
        normalize_symbol_series(work[symbol_col]) if normalize_symbols else work[symbol_col].astype(str)
    )
    work["_entry"] = pd.to_datetime(work[entry_col], errors="coerce").dt.normalize()
    if exit_col is not None:
        work["_exit"] = pd.to_datetime(work[exit_col], errors="coerce").dt.normalize()
    else:
        work["_exit"] = pd.NaT
    work = work.dropna(subset=["_sym", "_entry"])
    if work.empty:
        raise ValueError("intervals_to_pool_mask: 有效区间为空")

    if calendar is not None:
        cal = pd.DatetimeIndex(pd.to_datetime(list(calendar))).normalize().drop_duplicates().sort_values()
    else:
        max_exit = work["_exit"].dropna().max() if work["_exit"].notna().any() else work["_entry"].max()
        end_dt = max(work["_entry"].max(), max_exit)
        cal = pd.bdate_range(work["_entry"].min(), end_dt)

    cal_ns = cal.asi8
    symbols = sorted(work["_sym"].unique())
    sym_to_idx = {s: i for i, s in enumerate(symbols)}
    mat = np.zeros((len(cal), len(symbols)), dtype=bool)

    entries_ns = work["_entry"].astype("datetime64[ns]").astype("int64").to_numpy()
    has_exit = work["_exit"].notna().to_numpy()
    exits_ns = np.where(has_exit, work["_exit"].fillna(pd.Timestamp("2200-01-01")).astype("datetime64[ns]").astype("int64").to_numpy(), np.iinfo(np.int64).max)
    sym_indices = [sym_to_idx[s] for s in work["_sym"]]

    for col_idx, st_ns, ed_ns, finite_exit in zip(sym_indices, entries_ns, exits_ns, has_exit):
        lo = int(np.searchsorted(cal_ns, st_ns, side="left"))
        hi = int(np.searchsorted(cal_ns, ed_ns, side="left")) if finite_exit else len(cal_ns)
        if lo < hi:
            mat[lo:hi, col_idx] = True

    out = pd.DataFrame(mat, index=cal, columns=symbols, dtype=bool)
    out.index.name = "date"
    return out


def prepare_pool_frame(
    df: pd.DataFrame,
    *,
    format: PoolInputFormat = "auto",
    date_col: str | None = None,
    symbol_col: str | None = None,
    value_col: str | None = None,
    entry_col: str | None = None,
    exit_col: str | None = None,
    calendar: Sequence[Any] | pd.DatetimeIndex | None = None,
    normalize_symbols: bool = True,
) -> pd.DataFrame:
    """将宽表 / 长表 / 进出区间表统一规范为 ``DatetimeIndex × Wind symbol (bool)`` 股票池宽表。"""
    if not isinstance(df, pd.DataFrame) or df.empty:
        raise ValueError("pool 输入必须为非空 pandas.DataFrame")

    low_map = {str(c).lower(): str(c) for c in df.columns}
    resolved_fmt = format
    if resolved_fmt == "auto":
        if entry_col is not None or any(a in low_map for a in _ENTRY_ALIASES):
            resolved_fmt = "intervals"
        elif symbol_col is not None or value_col is not None:
            resolved_fmt = "long"
        elif isinstance(df.index, pd.DatetimeIndex) or date_col is not None:
            resolved_fmt = "wide"
        elif any(a in low_map for a in _SYM_ALIASES) and any(a in low_map for a in _DATE_ALIASES) and len(df.columns) <= 4:
            resolved_fmt = "long"
        elif len(df.columns) >= 2 and str(df.columns[0]).lower() in _DATE_ALIASES:
            resolved_fmt = "wide"
        else:
            raise ValueError(
                f"无法自动判定 pool 输入形态，请显式传 format='wide'|'long'|'intervals'。当前列: {list(df.columns)[:12]}"
            )

    if resolved_fmt == "intervals":
        sym_c = symbol_col or next((low_map[a] for a in _SYM_ALIASES if a in low_map), None)
        ent_c = entry_col or next((low_map[a] for a in _ENTRY_ALIASES if a in low_map), None)
        ext_c = exit_col or next((low_map[a] for a in _EXIT_ALIASES if a in low_map), None)
        if not sym_c or not ent_c:
            raise ValueError(f"intervals 模式需要 symbol_col 与 entry_col；当前列: {list(df.columns)[:12]}")
        out = intervals_to_pool_mask(
            df,
            symbol_col=sym_c,
            entry_col=ent_c,
            exit_col=ext_c,
            calendar=calendar,
            normalize_symbols=normalize_symbols,
        )
    elif resolved_fmt == "long":
        sym_c = symbol_col or next((low_map[a] for a in _SYM_ALIASES if a in low_map), None)
        dt_c = date_col or next((low_map[a] for a in _DATE_ALIASES if a in low_map), None)
        if not sym_c or not dt_c:
            raise ValueError(f"long 模式需要 date_col 与 symbol_col；当前列: {list(df.columns)[:12]}")
        work = df.copy()
        work["_dt"] = pd.to_datetime(work[dt_c], errors="coerce").dt.normalize()
        work["_sym"] = normalize_symbol_series(work[sym_c]) if normalize_symbols else work[sym_c].astype(str)
        work = work.dropna(subset=["_dt", "_sym"])
        if value_col and value_col in work.columns:
            work["_val"] = work[value_col].fillna(False).astype(bool)
        else:
            work["_val"] = True
        out = work.pivot_table(index="_dt", columns="_sym", values="_val", aggfunc="max", fill_value=False)
        out = out.astype(bool)
        out.index.name = "date"
        out.columns.name = None
    else:
        work = df.copy()
        if isinstance(work.index, pd.MultiIndex):
            work = work.reset_index(level=0, drop=True).groupby(level=0).last()
        dt_c = date_col
        if dt_c is None and not isinstance(work.index, pd.DatetimeIndex):
            if len(work.columns) >= 2 and str(work.columns[0]).lower() in _DATE_ALIASES:
                dt_c = str(work.columns[0])
        if dt_c is not None:
            work = work.set_index(dt_c)
        work.index = pd.DatetimeIndex(pd.to_datetime(work.index, errors="coerce")).normalize()
        if work.index.isna().any():
            raise ValueError("pool 宽表日期索引含无法解析的 NaT")
        if normalize_symbols:
            work = normalize_columns(work)
        if work.columns.duplicated().any():
            raise ValueError("pool 归一化 Wind 代码后出现重复列，请检查上游 symbol 映射")
        out = work.fillna(False).astype(bool)
        out.index.name = "date"

    if calendar is not None and resolved_fmt != "intervals":
        cal = pd.DatetimeIndex(pd.to_datetime(list(calendar))).normalize().drop_duplicates().sort_values()
        out = out.reindex(cal, fill_value=False)

    out = out.sort_index()
    out = out.sort_index(axis=1)
    return out


def save_pool(
    df: pd.DataFrame,
    *,
    name: str,
    root: str | Path,
    format: PoolInputFormat = "auto",
    date_col: str | None = None,
    symbol_col: str | None = None,
    value_col: str | None = None,
    entry_col: str | None = None,
    exit_col: str | None = None,
    calendar: Sequence[Any] | pd.DatetimeIndex | None = None,
    normalize_symbols: bool = True,
    sources: Sequence[str] | None = None,
    region: str = "cn",
    asset_class: str = "eq_stock",
    variant: str = "",
    constraints: Sequence[str] | None = None,
    contract: PoolContract | None = None,
    lineage: PoolLineage | None = None,
    owner: str | None = None,
    version: str = "v1",
    status: AssetStatus = "stable",
    description: str = "",
    strict_name: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
    allow_overwrite: bool = False,
    single_file: bool = False,
) -> Path:
    """两阶段原子落盘标准股票池（含 ``_manifest.json`` + ``README.md`` + Parquet Footer）。"""
    validate_pool_name(name, strict=strict_name, forbidden_tokens=forbidden_tokens)
    pool_df = prepare_pool_frame(
        df,
        format=format,
        date_col=date_col,
        symbol_col=symbol_col,
        value_col=value_col,
        entry_col=entry_col,
        exit_col=exit_col,
        calendar=calendar,
        normalize_symbols=normalize_symbols,
    )

    c = contract or PoolContract(constraints=list(constraints or []))
    if constraints and not c.constraints:
        c.constraints = list(constraints)
    c.validate()
    lin = lineage or PoolLineage()
    if owner:
        lin.owner = owner

    daily_counts = pool_df.sum(axis=1)
    daily_stats = {
        "min": int(daily_counts.min()),
        "mean": round(float(daily_counts.mean()), 2),
        "max": int(daily_counts.max()),
        "zero_days": int((daily_counts == 0).sum()),
    }
    manifest = PoolManifest(
        name=name,
        version=version,
        status=status,
        sources=list(sources or []),
        region=region,
        asset_class=asset_class,
        variant=variant,
        description=description,
        contract=c,
        state=PoolState(
            date_min=pool_df.index.min().date().isoformat(),
            date_max=pool_df.index.max().date().isoformat(),
            n_dates=int(len(pool_df.index)),
            n_symbols=int(len(pool_df.columns)),
            null_rate=0.0,
        ),
        lineage=lin,
        extra={"daily_members": daily_stats},
    )

    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)

    if single_file:
        target_pq = root_path / f"{name}.parquet"
        if target_pq.exists() and not allow_overwrite:
            raise FileExistsError(f"目标 pool 已存在且默认禁止原地覆盖: {target_pq}；请升版本号或传 allow_overwrite=True")
        tmp_pq = root_path / f".tmp_{name}_{os.getpid()}.parquet"
        try:
            write_parquet_with_manifest(pool_df, tmp_pq, manifest.to_json())
            manifest.state.file_count = 1
            manifest.state.total_bytes = tmp_pq.stat().st_size
            manifest.state.partitions = [target_pq.name]
            write_parquet_with_manifest(pool_df, tmp_pq, manifest.to_json())
            atomic_write_text(root_path / f"{name}.manifest.json", manifest.to_json())
            atomic_write_text(root_path / f"{name}.md", manifest.render_readme())
            os.replace(tmp_pq, target_pq)
        except Exception:
            tmp_pq.unlink(missing_ok=True)
            raise
        return target_pq

    target_dir = root_path / name
    if target_dir.exists() and not allow_overwrite:
        raise FileExistsError(f"目标 pool 目录已存在且默认禁止原地覆盖: {target_dir}；请升版本号或传 allow_overwrite=True")
    tmp_dir = root_path / f".tmp_{name}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    try:
        tmp_dir.mkdir(parents=True, exist_ok=False)
        data_pq = tmp_dir / "data.parquet"
        write_parquet_with_manifest(pool_df, data_pq, manifest.to_json())
        fcount, tbytes, parts = dir_size_and_files(tmp_dir)
        manifest.state.file_count = fcount
        manifest.state.total_bytes = tbytes
        manifest.state.partitions = parts
        write_parquet_with_manifest(pool_df, data_pq, manifest.to_json())
        atomic_write_text(tmp_dir / MANIFEST_FILENAME, manifest.to_json())
        atomic_write_text(tmp_dir / "README.md", manifest.render_readme())
        if target_dir.exists():
            shutil.rmtree(target_dir)
        os.rename(tmp_dir, target_dir)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return target_dir


def ingest_pool(
    path: str | Path,
    *,
    name: str,
    root: str | Path,
    sheet_name: str | int = 0,
    calendar_file: str | Path | None = None,
    calendar_col: str | None = None,
    read_kwargs: dict[str, Any] | None = None,
    **save_kwargs: Any,
) -> Path:
    """一步将任意本地文件（Excel/CSV/Parquet/JSON）转为标准股票池。"""
    src_path = Path(path)
    df = read_tabular(src_path, sheet_name=sheet_name, **(read_kwargs or {}))
    if calendar_file is not None and save_kwargs.get("calendar") is None:
        cal_df = read_tabular(calendar_file)
        if calendar_col and calendar_col in cal_df.columns:
            save_kwargs["calendar"] = cal_df[calendar_col].tolist()
        elif isinstance(cal_df.index, pd.DatetimeIndex):
            save_kwargs["calendar"] = cal_df.index
        else:
            save_kwargs["calendar"] = cal_df.iloc[:, 0].tolist()
    lin = save_kwargs.get("lineage")
    if lin is None:
        save_kwargs["lineage"] = PoolLineage(upstream=[{"name": src_path.name}])
    elif not lin.upstream:
        lin.upstream = [{"name": src_path.name}]
    return save_pool(df, name=name, root=root, **save_kwargs)


# ---------------------------------------------------------------------------
# 零依赖 Class-Based Pool 脚本契约（放 data/pool/<name>.py）
# ---------------------------------------------------------------------------


def _to_class_name(name: str) -> str:
    parts = [p for p in re.split(r"[^0-9A-Za-z]+", name) if p]
    camel = "".join(p[:1].upper() + p[1:] for p in parts) or "Custom"
    if camel[0].isdigit():
        camel = f"P{camel}"
    return camel if camel.endswith("Pool") else f"{camel}Pool"


class BasePool:
    """零依赖 Class-Based Pool 构建基类（供编写 ``data/pool/<name>.py``）。"""

    _IS_STANDALONE_POOL_CLASS: bool = True

    name: str = ""
    sources: Sequence[str] = ()
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    version: str = "v1"
    status: AssetStatus = "stable"
    description: str = ""
    constraints: Sequence[str] = ()
    single_file: bool = False

    format: PoolInputFormat = "auto"
    date_col: str | None = None
    symbol_col: str | None = None
    value_col: str | None = None
    entry_col: str | None = None
    exit_col: str | None = None
    normalize_symbols: bool = True
    owner: str | None = None
    strict_name: bool = True
    known_limitations: Sequence[str] = ()
    upstream: Sequence[dict[str, str]] = ()

    def build(self) -> pd.DataFrame:
        raise NotImplementedError(f"{type(self).__name__} 必须实现 build(self) -> pd.DataFrame")

    def calendar(self) -> Sequence[Any] | pd.DatetimeIndex | None:
        """可选：为 intervals 形态提供交易日历。"""
        return None

    def run(
        self,
        root: str | Path,
        *,
        allow_overwrite: bool = False,
        script_path: str = "",
    ) -> Path:
        if not self.name:
            raise ValueError(f"{type(self).__name__} 必须声明非空类属性 `name`")
        df = self.build()
        lin = PoolLineage(
            build_script=script_path,
            upstream=[dict(u) for u in self.upstream],
            known_limitations=list(self.known_limitations),
        )
        if self.owner:
            lin.owner = self.owner
        return save_pool(
            df,
            name=self.name,
            root=root,
            format=self.format,
            date_col=self.date_col,
            symbol_col=self.symbol_col,
            value_col=self.value_col,
            entry_col=self.entry_col,
            exit_col=self.exit_col,
            calendar=self.calendar(),
            normalize_symbols=self.normalize_symbols,
            sources=self.sources,
            region=self.region,
            asset_class=self.asset_class,
            variant=self.variant,
            constraints=self.constraints,
            lineage=lin,
            owner=self.owner,
            version=self.version,
            status=self.status,
            description=self.description,
            strict_name=self.strict_name,
            allow_overwrite=allow_overwrite,
            single_file=self.single_file,
        )


def _discover_pool_classes(script_path: Path) -> list[type[BasePool]]:
    skill_root = str(Path(__file__).resolve().parents[1])
    if skill_root not in sys.path:
        sys.path.insert(0, skill_root)
    mod_name = f"_standalone_pool_{script_path.stem}_{abs(hash(script_path.resolve()))}"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 pool 脚本: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    found: list[type[BasePool]] = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if obj.__module__ != mod_name or obj.__name__.startswith("_"):
            continue
        if getattr(obj, "_IS_STANDALONE_POOL_CLASS", False) and getattr(obj, "name", ""):
            found.append(obj)
    return found


def run_pool_script(
    script_path: str | Path,
    *,
    root: str | Path,
    name: str | None = None,
    allow_overwrite: bool = False,
) -> list[Path]:
    """执行 ``data/pool/*.py`` 中的全部（或指定 name）``BasePool`` 子类并写入 ``root``。"""
    p = Path(script_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"pool 脚本不存在: {p}")
    classes = _discover_pool_classes(p)
    if name is not None:
        classes = [c for c in classes if c.name == name]
    if not classes:
        raise ValueError(f"在 {p} 中未找到可执行的 BasePool 子类" + (f" (name={name!r})" if name else ""))
    return [cls().run(root=root, allow_overwrite=allow_overwrite, script_path=p.name) for cls in classes]


def scaffold_pool_script(
    name: str,
    *,
    output_dir: str | Path = "data/pool",
    sources: Sequence[str] = (),
    description: str = "",
    format: PoolInputFormat = "intervals",
    overwrite: bool = False,
) -> Path:
    """在 ``data/pool/<name>.py`` 生成独立可运行的 Class-Based Pool 模板脚本。"""
    validate_pool_name(name, strict=True)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    target = out_root / f"{name}.py"
    if target.exists() and not overwrite:
        raise FileExistsError(f"脚本已存在: {target}（如需覆盖请传 overwrite=True）")

    cls_name = _to_class_name(name)
    src_tuple = repr(tuple(sources)) if sources else "()"
    desc_repr = repr(description or f"{name} 标准化股票池（时间全历史覆盖）")
    code = f'''"""Class-Based Pool 构建脚本: {name}

独立运行（无需任何宿主框架）:
    python3 <POOL_SKILL_DIR>/scripts/cli.py run {target.as_posix()} --root <目标输出目录>
"""

from __future__ import annotations

import pandas as pd
from scripts import BasePool


class {cls_name}(BasePool):
    name = {name!r}
    sources = {src_tuple}
    region = "cn"
    asset_class = "eq_stock"
    description = {desc_repr}
    constraints = ()  # 若含额外收窄过滤规则，在此写明

    # 支持三种输入形态:
    # - "intervals": 返回含 symbol / entry_date / exit_date 的 PIT 进出区间表（可选覆写 calendar()）
    # - "long"     : 返回含 date / symbol / [in_pool] 的长表
    # - "wide"     : 返回 date × symbol 的布尔/0-1 宽表
    format = {format!r}
    symbol_col = "symbol"
    entry_col = "entry_date"
    exit_col = "exit_date"

    def build(self) -> pd.DataFrame:
        """从任意数据源读取成分变动或股票池掩码，时间范围应覆盖上游全历史。"""
        raise NotImplementedError("请在此实现股票池取数与构建逻辑，返回 DataFrame")
'''
    target.write_text(code, encoding="utf-8")
    return target
