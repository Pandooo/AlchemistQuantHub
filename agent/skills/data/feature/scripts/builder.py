"""Feature Skill 源无关构建引擎 — 支持 Parquet 特征面板 + DL 离线张量包 (.npy)。

特点:
- 零外部项目依赖、无数据源预设；
- 双落盘形态：
  1. ``parquet_panel``: 宽表 ``date × symbol`` 或多层索引 ``MultiIndex(date, symbol) × features``；
  2. ``numpy_tensor_pack``: 连续 ``float32`` 张量字典（如 ``{"X": (T, N, F), "y": (T, N)}``）+ ``dates.npy`` + Wind ``symbols.npy`` + ``feature_names.json``；
- 内置 ``build_tensor_pack_from_frames()`` 一键将多张 ``date × symbol`` 特征面板堆叠对齐为 ``(T, N, F)`` 离线张量包；
- 零依赖 Class-Based 脚本基类 ``BaseFeature``，支持同事在 ``data/feature/<name>.py`` 编写并执行。
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import re
import shutil
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from .manifest import (
    MANIFEST_FILENAME,
    AssetStatus,
    FeatureContract,
    FeatureLineage,
    FeatureManifest,
    FeatureState,
    atomic_write_text,
    dir_size_and_files,
    validate_feature_name,
    write_parquet_with_manifest,
)
from .symbols import normalize_columns, normalize_symbol, normalize_symbol_series

PanelLayout = Literal["auto", "wide", "multiindex"]


@dataclass
class FeatureTensorBuild:
    """DL 离线张量包构建载体（供 ``BaseFeature.build()`` 或 ``save_feature()`` 使用）。"""

    arrays: dict[str, np.ndarray]
    dates: list[str]
    symbols: list[str]
    feature_names: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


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
    raise ValueError(f"不支持的表格格式 {ext!r}")


def build_tensor_pack_from_frames(
    feature_frames: Mapping[str, pd.DataFrame],
    *,
    dtype: str | np.dtype = "float32",
    calendar: Sequence[Any] | pd.DatetimeIndex | None = None,
    symbols: Sequence[str] | None = None,
    extra_arrays: Mapping[str, np.ndarray] | None = None,
    array_key: str = "X",
) -> FeatureTensorBuild:
    """将多张 ``date × symbol`` 特征宽表对齐并堆叠为 ``(T, N, F)`` 连续张量包。

    自动将全部列名归一化为 Wind 代码风格，日期与标的默认取各表并集（保留缺失为 NaN，绝不填 0）。
    """
    if not feature_frames:
        raise ValueError("feature_frames 不能为空")

    norm_frames: dict[str, pd.DataFrame] = {}
    all_dates: set[pd.Timestamp] = set()
    all_syms: set[str] = set()
    for fname, raw_df in feature_frames.items():
        df = raw_df.copy()
        if isinstance(df.index, pd.MultiIndex):
            df = df.reset_index(level=0, drop=True).groupby(level=0).last()
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
        df = normalize_columns(df).sort_index()
        if df.columns.duplicated().any():
            df = df.T.groupby(level=0).last().T
        norm_frames[str(fname)] = df
        all_dates.update(df.index)
        all_syms.update(df.columns)

    if calendar is not None:
        date_idx = pd.DatetimeIndex(pd.to_datetime(list(calendar))).normalize().drop_duplicates().sort_values()
    else:
        date_idx = pd.DatetimeIndex(sorted(all_dates))

    if symbols is not None:
        sym_list = sorted({normalize_symbol(str(s)) for s in symbols})
    else:
        sym_list = sorted(all_syms)

    feat_names = list(norm_frames.keys())
    T, N, F = len(date_idx), len(sym_list), len(feat_names)
    X = np.full((T, N, F), np.nan, dtype=dtype)
    for k, fname in enumerate(feat_names):
        aligned = norm_frames[fname].reindex(index=date_idx, columns=sym_list)
        X[:, :, k] = aligned.to_numpy(dtype=dtype, copy=False)

    arrays: dict[str, np.ndarray] = {array_key: np.ascontiguousarray(X)}
    if extra_arrays:
        for k, arr in extra_arrays.items():
            arrays[str(k)] = np.ascontiguousarray(arr)

    return FeatureTensorBuild(
        arrays=arrays,
        dates=[d.date().isoformat() for d in date_idx],
        symbols=sym_list,
        feature_names=feat_names,
    )


def _prepare_panel_frame(
    df: pd.DataFrame,
    *,
    panel_layout: PanelLayout = "auto",
    date_col: str | None = None,
    symbol_col: str | None = None,
    normalize_symbols: bool = True,
) -> tuple[pd.DataFrame, str, list[str], tuple[str | None, str | None, int, int, float], dict[str, Any]]:
    """规范化 Parquet 特征面板（支持 wide ``date×symbol`` 与 multiindex ``(date, symbol)×features``）。"""
    if df.empty:
        raise ValueError("feature DataFrame 为空，拒绝落盘")

    work = df.copy()
    low_map = {str(c).lower(): str(c) for c in work.columns}
    layout = panel_layout
    if layout == "auto":
        if isinstance(work.index, pd.MultiIndex) and work.index.nlevels == 2:
            layout = "multiindex"
        elif date_col is not None and symbol_col is not None:
            layout = "multiindex"
        elif symbol_col is not None and any(a in low_map for a in ("date", "trade_date", "tradingday")):
            layout = "multiindex"
        else:
            layout = "wide"

    if layout == "multiindex":
        if not isinstance(work.index, pd.MultiIndex):
            dt_c = date_col or next((low_map[a] for a in ("date", "trade_date", "tradingday") if a in low_map), None)
            sym_c = symbol_col or next((low_map[a] for a in ("symbol", "secucode", "code", "ts_code") if a in low_map), None)
            if not dt_c or not sym_c:
                raise ValueError(f"multiindex 特征面板需要 date_col 与 symbol_col；当前列: {list(work.columns)[:12]}")
            work[dt_c] = pd.to_datetime(work[dt_c], errors="coerce").dt.normalize()
            if normalize_symbols:
                work[sym_c] = normalize_symbol_series(work[sym_c])
            work = work.set_index([dt_c, sym_c])
        else:
            d_lvl = pd.DatetimeIndex(pd.to_datetime(work.index.get_level_values(0), errors="coerce")).normalize()
            s_lvl = work.index.get_level_values(1).astype(str)
            if normalize_symbols:
                s_lvl = pd.Index([normalize_symbol(s) for s in s_lvl])
            work.index = pd.MultiIndex.from_arrays([d_lvl, s_lvl], names=["date", "symbol"])
        work.index.names = ["date", "symbol"]
        work = work.sort_index()
        dates = work.index.get_level_values(0).dropna()
        syms = work.index.get_level_values(1).dropna()
        dmin = pd.Timestamp(dates.min()).date().isoformat() if len(dates) else None
        dmax = pd.Timestamp(dates.max()).date().isoformat() if len(dates) else None
        n_dates = int(pd.Index(dates).nunique())
        n_symbols = int(pd.Index(syms).nunique())
        feat_names = [str(c) for c in work.columns]
    else:
        if date_col is not None and date_col in work.columns:
            work = work.set_index(date_col)
        elif not isinstance(work.index, pd.DatetimeIndex) and len(work.columns) >= 2 and str(work.columns[0]).lower() in ("date", "trade_date", "tradingday"):
            work = work.set_index(work.columns[0])
        work.index = pd.DatetimeIndex(pd.to_datetime(work.index, errors="coerce")).normalize()
        work.index.name = "date"
        if normalize_symbols:
            work = normalize_columns(work)
        work = work.sort_index().sort_index(axis=1)
        dates = work.index.dropna()
        dmin = pd.Timestamp(dates.min()).date().isoformat() if len(dates) else None
        dmax = pd.Timestamp(dates.max()).date().isoformat() if len(dates) else None
        n_dates = int(len(dates))
        n_symbols = int(work.shape[1])
        feat_names = []

    total_cells = int(work.shape[0] * work.shape[1])
    null_rate = float(work.isna().sum().sum() / total_cells) if total_cells > 0 else 0.0
    num_df = work.select_dtypes(include=[np.number])
    inf_count = int(np.isinf(num_df.to_numpy(dtype="float64", copy=False)).sum()) if not num_df.empty else 0
    all_nan_cols = [str(c) for c in work.columns if work[c].isna().all()]
    quality = {
        "panel_layout": layout,
        "inf_count": inf_count,
        "all_nan_col_count": len(all_nan_cols),
    }
    return work, layout, feat_names, (dmin, dmax, n_dates, n_symbols, null_rate), quality


def save_feature(
    data: pd.DataFrame | FeatureTensorBuild | dict[str, np.ndarray],
    *,
    name: str,
    root: str | Path,
    sources: Sequence[str] | None = None,
    region: str = "cn",
    asset_class: str = "eq_stock",
    variant: str = "",
    contract: FeatureContract | None = None,
    lineage: FeatureLineage | None = None,
    owner: str | None = None,
    version: str = "v1",
    status: AssetStatus = "stable",
    description: str = "",
    dates: Sequence[Any] | None = None,
    symbols: Sequence[str] | None = None,
    feature_names: Sequence[str] | None = None,
    panel_layout: PanelLayout = "auto",
    date_col: str | None = None,
    symbol_col: str | None = None,
    normalize_symbols: bool = True,
    strict_name: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
    allow_overwrite: bool = False,
) -> Path:
    """两阶段原子落盘特征面板 (Parquet) 或离线张量包 (``.npy`` 字典 / ``FeatureTensorBuild``)。"""
    validate_feature_name(name, strict=strict_name, forbidden_tokens=forbidden_tokens)
    c = contract or FeatureContract()
    c.validate()
    lin = lineage or FeatureLineage()
    if owner:
        lin.owner = owner

    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    target_dir = root_path / name
    if target_dir.exists() and not allow_overwrite:
        raise FileExistsError(
            f"目标 feature 目录已存在且默认禁止原地覆盖 (防并发读/GPU缓存失效): {target_dir}；请升版本号写入新路径"
        )

    tmp_dir = root_path / f".tmp_{name}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)

    try:
        tmp_dir.mkdir(parents=True, exist_ok=False)
        extra: dict[str, Any] = {}

        if isinstance(data, FeatureTensorBuild):
            tensor_dict = data.arrays
            dates = dates if dates is not None else data.dates
            symbols = symbols if symbols is not None else data.symbols
            feature_names = feature_names if feature_names is not None else data.feature_names
            extra.update(data.extra)
            data_obj: pd.DataFrame | dict[str, np.ndarray] = tensor_dict
        else:
            data_obj = data

        if isinstance(data_obj, pd.DataFrame):
            norm_df, layout, detected_feats, (dmin, dmax, n_dates, n_symbols, null_rate), quality = _prepare_panel_frame(
                data_obj,
                panel_layout=panel_layout,
                date_col=date_col,
                symbol_col=symbol_col,
                normalize_symbols=normalize_symbols,
            )
            extra["storage_format"] = "parquet_panel"
            extra["panel_layout"] = layout
            extra["quality"] = quality
            resolved_fnames = list(feature_names) if feature_names is not None else detected_feats
            if resolved_fnames:
                extra["feature_names"] = resolved_fnames
            manifest = FeatureManifest(
                name=name,
                version=version,
                status=status,
                sources=list(sources or []),
                region=region,
                asset_class=asset_class,
                variant=variant,
                description=description,
                contract=c,
                state=FeatureState(
                    date_min=dmin,
                    date_max=dmax,
                    n_dates=n_dates,
                    n_symbols=n_symbols,
                    null_rate=null_rate,
                ),
                lineage=lin,
                extra=extra,
            )
            data_pq = tmp_dir / "data.parquet"
            write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
            fcount, tbytes, parts = dir_size_and_files(tmp_dir)
            manifest.state.file_count = fcount
            manifest.state.total_bytes = tbytes
            manifest.state.partitions = parts
            write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
        elif isinstance(data_obj, dict):
            if not data_obj:
                raise ValueError(f"feature 张量字典为空，拒绝落盘: {name}")
            norm_dates = [pd.Timestamp(d).date().isoformat() for d in dates] if dates is not None else []
            norm_symbols = (
                [normalize_symbol(str(s)) if normalize_symbols else str(s) for s in symbols]
                if symbols is not None
                else []
            )
            if norm_dates:
                np.save(tmp_dir / "dates.npy", np.asarray(norm_dates, dtype="U16"))
            if norm_symbols:
                np.save(tmp_dir / "symbols.npy", np.asarray(norm_symbols, dtype="U16"))
            if feature_names is not None:
                atomic_write_text(
                    tmp_dir / "feature_names.json",
                    json.dumps(list(feature_names), ensure_ascii=False, indent=2) + "\n",
                )
                extra["feature_names"] = list(feature_names)

            total_elems = 0
            nan_elems = 0
            inf_elems = 0
            shapes: dict[str, list[int]] = {}
            for key, arr in data_obj.items():
                a = np.ascontiguousarray(arr)
                if a.size == 0:
                    raise ValueError(f"feature 张量 {key!r} 为空，拒绝落盘")
                np.save(tmp_dir / f"{key}.npy", a)
                shapes[str(key)] = list(a.shape)
                if np.issubdtype(a.dtype, np.floating):
                    total_elems += int(a.size)
                    nan_elems += int(np.isnan(a).sum())
                    inf_elems += int(np.isinf(a).sum())

            extra["storage_format"] = "numpy_tensor_pack"
            extra["tensor_shapes"] = shapes
            extra["quality"] = {"inf_count": inf_elems}
            null_rate = float(nan_elems / total_elems) if total_elems > 0 else 0.0
            fcount, tbytes, parts = dir_size_and_files(tmp_dir)
            manifest = FeatureManifest(
                name=name,
                version=version,
                status=status,
                sources=list(sources or []),
                region=region,
                asset_class=asset_class,
                variant=variant,
                description=description,
                contract=c,
                state=FeatureState(
                    date_min=min(norm_dates) if norm_dates else None,
                    date_max=max(norm_dates) if norm_dates else None,
                    n_dates=len(norm_dates),
                    n_symbols=len(norm_symbols),
                    null_rate=null_rate,
                    file_count=fcount,
                    total_bytes=tbytes,
                    partitions=parts,
                ),
                lineage=lin,
                extra=extra,
            )
        else:
            raise TypeError(f"不支持的 feature 数据类型: {type(data)!r}")

        atomic_write_text(tmp_dir / MANIFEST_FILENAME, manifest.to_json())
        atomic_write_text(tmp_dir / "README.md", manifest.render_readme())
        if target_dir.exists():
            shutil.rmtree(target_dir)
        os.rename(tmp_dir, target_dir)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return target_dir


def ingest_feature(
    path: str | Path,
    *,
    name: str,
    root: str | Path,
    sheet_name: str | int = 0,
    read_kwargs: dict[str, Any] | None = None,
    **save_kwargs: Any,
) -> Path:
    """一步将本地表格文件或 ``.npz`` 离线张量归档落盘为标准特征集。"""
    src = Path(path)
    if not src.is_file():
        raise FileNotFoundError(f"输入文件不存在: {src}")
    lin = save_kwargs.get("lineage")
    if lin is None:
        save_kwargs["lineage"] = FeatureLineage(upstream=[{"name": src.name}])
    elif not lin.upstream:
        lin.upstream = [{"name": src.name}]

    if src.suffix.lower() == ".npz":
        with np.load(src, allow_pickle=False) as npz:
            arrays = {k: npz[k] for k in npz.files if k not in ("dates", "symbols", "feature_names")}
            if "dates" in npz.files and save_kwargs.get("dates") is None:
                save_kwargs["dates"] = [str(x) for x in npz["dates"].tolist()]
            if "symbols" in npz.files and save_kwargs.get("symbols") is None:
                save_kwargs["symbols"] = [str(x) for x in npz["symbols"].tolist()]
            if "feature_names" in npz.files and save_kwargs.get("feature_names") is None:
                save_kwargs["feature_names"] = [str(x) for x in npz["feature_names"].tolist()]
        return save_feature(arrays, name=name, root=root, **save_kwargs)

    df = read_tabular(src, sheet_name=sheet_name, **(read_kwargs or {}))
    return save_feature(df, name=name, root=root, **save_kwargs)


# ---------------------------------------------------------------------------
# 零依赖 Class-Based Feature 脚本契约（放 data/feature/<name>.py）
# ---------------------------------------------------------------------------


def _to_class_name(name: str) -> str:
    parts = [p for p in re.split(r"[^0-9A-Za-z]+", name) if p]
    camel = "".join(p[:1].upper() + p[1:] for p in parts) or "Custom"
    if camel[0].isdigit():
        camel = f"F{camel}"
    return camel if camel.endswith("Feature") else f"{camel}Feature"


class BaseFeature:
    """零依赖 Class-Based Feature 构建基类（供编写 ``data/feature/<name>.py``）。

    ``build()`` 可返回：
    - ``pd.DataFrame``（宽表 ``date×symbol`` 或多层索引 ``(date, symbol)×features``）
    - ``FeatureTensorBuild``（含 ``arrays`` / ``dates`` / ``symbols`` / ``feature_names``）
    """

    _IS_STANDALONE_FEATURE_CLASS: bool = True

    name: str = ""
    sources: Sequence[str] = ()
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    version: str = "v1"
    status: AssetStatus = "stable"
    description: str = ""

    # 规约属性
    calendar: str = "CN_SSE"
    tz: str = "Asia/Shanghai"
    bar_anchor: str = "close"
    adj_mode: str = "backward"
    unit: str = "n/a"
    missing_policy: str = "nan"
    dtype: str = "float32"
    constraints: Sequence[str] = ()
    narrowed_reason: str = ""

    panel_layout: PanelLayout = "auto"
    date_col: str | None = None
    symbol_col: str | None = None
    feature_names: Sequence[str] | None = None
    normalize_symbols: bool = True
    owner: str | None = None
    strict_name: bool = True
    known_limitations: Sequence[str] = ()
    upstream: Sequence[dict[str, str]] = ()

    def build(self) -> pd.DataFrame | FeatureTensorBuild | dict[str, np.ndarray]:
        raise NotImplementedError(f"{type(self).__name__} 必须实现 build(self)")

    def run(
        self,
        root: str | Path,
        *,
        allow_overwrite: bool = False,
        script_path: str = "",
    ) -> Path:
        if not self.name:
            raise ValueError(f"{type(self).__name__} 必须声明非空类属性 `name`")
        result = self.build()
        contract = FeatureContract(
            code_style="wind",
            calendar=self.calendar,
            tz=self.tz,
            bar_anchor=self.bar_anchor,
            adj_mode=self.adj_mode,
            unit=self.unit,
            missing_policy=self.missing_policy,
            dtype=self.dtype,
            constraints=list(self.constraints),
            narrowed_reason=self.narrowed_reason,
        )
        lin = FeatureLineage(
            build_script=script_path,
            upstream=[dict(u) for u in self.upstream],
            known_limitations=list(self.known_limitations),
        )
        if self.owner:
            lin.owner = self.owner
        return save_feature(
            result,
            name=self.name,
            root=root,
            sources=self.sources,
            region=self.region,
            asset_class=self.asset_class,
            variant=self.variant,
            contract=contract,
            lineage=lin,
            owner=self.owner,
            version=self.version,
            status=self.status,
            description=self.description,
            feature_names=self.feature_names,
            panel_layout=self.panel_layout,
            date_col=self.date_col,
            symbol_col=self.symbol_col,
            normalize_symbols=self.normalize_symbols,
            strict_name=self.strict_name,
            allow_overwrite=allow_overwrite,
        )


def _discover_feature_classes(script_path: Path) -> list[type[BaseFeature]]:
    skill_root = str(Path(__file__).resolve().parents[1])
    if skill_root not in sys.path:
        sys.path.insert(0, skill_root)
    mod_name = f"_standalone_feature_{script_path.stem}_{abs(hash(script_path.resolve()))}"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 feature 脚本: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    found: list[type[BaseFeature]] = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if obj.__module__ != mod_name or obj.__name__.startswith("_"):
            continue
        if getattr(obj, "_IS_STANDALONE_FEATURE_CLASS", False) and getattr(obj, "name", ""):
            found.append(obj)
    return found


def run_feature_script(
    script_path: str | Path,
    *,
    root: str | Path,
    name: str | None = None,
    allow_overwrite: bool = False,
) -> list[Path]:
    """执行 ``data/feature/*.py`` 中的全部（或指定 name）``BaseFeature`` 子类并写入 ``root``。"""
    p = Path(script_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"feature 脚本不存在: {p}")
    classes = _discover_feature_classes(p)
    if name is not None:
        classes = [c for c in classes if c.name == name]
    if not classes:
        raise ValueError(
            f"在 {p} 中未找到可执行的 BaseFeature 子类" + (f" (name={name!r})" if name else "")
        )
    return [cls().run(root=root, allow_overwrite=allow_overwrite, script_path=p.name) for cls in classes]


def scaffold_feature_script(
    name: str,
    *,
    output_dir: str | Path = "data/feature",
    sources: Sequence[str] = (),
    description: str = "",
    storage_mode: Literal["panel", "tensor"] = "panel",
    overwrite: bool = False,
) -> Path:
    """在 ``data/feature/<name>.py`` 生成独立可运行的 Class-Based Feature 模板脚本。"""
    validate_feature_name(name, strict=True)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    target = out_root / f"{name}.py"
    if target.exists() and not overwrite:
        raise FileExistsError(f"脚本已存在: {target}（如需覆盖请传 overwrite=True）")

    cls_name = _to_class_name(name)
    src_tuple = repr(tuple(sources)) if sources else "()"
    desc_repr = repr(description or f"{name} 全市场全历史特征集")

    if storage_mode == "tensor":
        imports = "from scripts import BaseFeature, FeatureTensorBuild, build_tensor_pack_from_frames"
        body = '''    def build(self) -> FeatureTensorBuild:
        """构建多张 date × symbol 特征宽表并堆叠为 (T, N, F) 离线张量包（默认全市场全历史）。"""
        # 示例:
        # return build_tensor_pack_from_frames({"ret_1d": ret_df, "vol_20d": vol_df}, dtype="float32")
        raise NotImplementedError("请在此实现特征计算并返回 FeatureTensorBuild")'''
    else:
        imports = "from scripts import BaseFeature"
        body = '''    def build(self) -> pd.DataFrame:
        """构建特征面板 DataFrame（宽表 date×symbol 或 MultiIndex(date, symbol)×features，默认全市场全历史）。"""
        raise NotImplementedError("请在此实现特征计算并返回 DataFrame")'''

    code = f'''"""Class-Based Feature 构建脚本: {name}

独立运行（无需任何宿主框架）:
    python3 <FEATURE_SKILL_DIR>/scripts/cli.py run {target.as_posix()} --root <目标输出目录>
"""

from __future__ import annotations

import pandas as pd
{imports}


class {cls_name}(BaseFeature):
    name = {name!r}
    sources = {src_tuple}
    region = "cn"
    asset_class = "eq_stock"
    version = "v1"
    description = {desc_repr}

    adj_mode = "backward"      # 严禁 "forward"
    missing_policy = "nan"     # 严禁 "zero_fill"
    constraints = ()           # 默认全市场全历史；若收窄必须同步填写 narrowed_reason
    narrowed_reason = ""

{body}
'''
    target.write_text(code, encoding="utf-8")
    return target
