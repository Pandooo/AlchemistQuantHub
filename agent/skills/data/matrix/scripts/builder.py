"""源无关的标准矩阵构建引擎 — 将任意来源数据转换为标准 PIT 矩阵。

不绑定、不预设任何特定数据源（无论是本地 CSV/Excel/Parquet、数据库查询返回的
DataFrame、第三方 API 响应还是内存衍生计算结果），统一完成：

1. **格式自适应成形**（长表 ``to_pit`` / 宽表 ``wide_to_pit`` / 已有双轴 PIT 校验）；
2. **证券代码归一化**（默认 Wind 风格 ``.SH/.SZ/.BJ``，非 A 股代码原样透传）；
3. **PIT 契约硬门校验**（双层 ``MultiIndex(ann_date, biz_date)``、无重复、无未来泄漏）；
4. **分区原子落盘 + 同位自描述元数据**（年块 + 水位年逐日 + ``_manifest.json`` + ``README.md``）。
"""

from __future__ import annotations

import importlib.util
import inspect
import re
import shutil
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal

import pandas as pd

from . import store
from .manifest import (
    AssetContract,
    AssetLineage,
    AssetStatus,
    DataAssetManifest,
    append_watermark,
    rebuild_asset_catalog,
    save_feature,
    save_pool,
    validate_asset_name,
    write_matrix_manifest,
)
from .pit import (
    PITContractError,
    is_pit_index,
    to_pit,
    validate_pit_frame,
    wide_to_pit,
)
from .symbols import (
    normalize_columns,
    normalize_symbol_series,
    parse_asset_cat,
)

InputFormat = Literal["auto", "long", "wide"]
WriteMode = Literal["full", "append"]

_DATE_COL_ALIASES = frozenset({
    "date",
    "trade_date",
    "tradingday",
    "trading_day",
    "datetime",
    "time",
    "ann_date",
    "biz_date",
    "enddate",
    "end_date",
    "report_date",
    "日期",
    "交易日期",
})
_SYMBOL_COL_ALIASES = frozenset({
    "symbol",
    "secucode",
    "code",
    "ts_code",
    "ticker",
    "stock",
    "instrument",
    "order_book_id",
    "代码",
    "证券代码",
})


def read_tabular(
    path: str | Path,
    *,
    sheet_name: str | int = 0,
    **read_kwargs: Any,
) -> pd.DataFrame:
    """读取任意常见表格文件（Parquet / CSV / TSV / Excel / JSON / JSONL / Feather）。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"输入文件不存在: {p}")

    ext = p.suffix.lower()
    if ext in (".parquet", ".pq"):
        return pd.read_parquet(p, **read_kwargs)
    if ext == ".csv":
        return pd.read_csv(p, **read_kwargs)
    if ext == ".tsv":
        kw = {"sep": "\t", **read_kwargs}
        return pd.read_csv(p, **kw)
    if ext in (".xlsx", ".xls", ".xlsm"):
        try:
            return pd.read_excel(p, sheet_name=sheet_name, **read_kwargs)
        except ImportError as exc:
            raise ImportError(
                f"读取 Excel 文件 {p.name} 需要 openpyxl（.xlsx）或 xlrd（.xls）: {exc}"
            ) from exc
    if ext in (".jsonl", ".ndjson"):
        kw = {"lines": True, **read_kwargs}
        return pd.read_json(p, **kw)
    if ext == ".json":
        return pd.read_json(p, **read_kwargs)
    if ext == ".feather":
        return pd.read_feather(p, **read_kwargs)
    raise ValueError(
        f"不支持的输入文件格式 {ext!r}；支持: .parquet/.csv/.tsv/.xlsx/.xls/.json/.jsonl/.feather"
    )


def _detect_format(
    df: pd.DataFrame,
    *,
    format: InputFormat,
    symbol_col: str | None,
    ann_date_col: str | None,
    biz_date_col: str | None,
    value_col: str | None,
    date_col: str | None,
) -> tuple[Literal["long", "wide"], dict[str, str | None]]:
    """根据显式参数或表结构推断长表/宽表及关键列名。"""
    if format == "long" or any(c is not None for c in (symbol_col, ann_date_col, biz_date_col, value_col)):
        resolved_sym = symbol_col
        resolved_ann = ann_date_col or date_col
        resolved_biz = biz_date_col
        resolved_val = value_col

        low_map = {str(c).lower(): str(c) for c in df.columns}
        if resolved_sym is None:
            for alias in _SYMBOL_COL_ALIASES:
                if alias in low_map:
                    resolved_sym = low_map[alias]
                    break
        if resolved_ann is None:
            for alias in ("ann_date", "infopubldate", "pub_date", "date", "trade_date", "tradingday", "日期", "交易日期"):
                if alias in low_map:
                    resolved_ann = low_map[alias]
                    break
        if resolved_val is None:
            used = {c for c in (resolved_sym, resolved_ann, resolved_biz) if c is not None}
            rem = [str(c) for c in df.columns if str(c) not in used]
            if len(rem) == 1:
                resolved_val = rem[0]

        missing = [
            k
            for k, v in (("symbol_col", resolved_sym), ("ann_date_col", resolved_ann), ("value_col", resolved_val))
            if v is None
        ]
        if missing:
            raise PITContractError(
                f"长表模式缺少必需列映射 {missing}；当前列: {list(df.columns)[:12]}"
            )
        return "long", {
            "symbol_col": resolved_sym,
            "ann_date_col": resolved_ann,
            "biz_date_col": resolved_biz,
            "value_col": resolved_val,
            "date_col": None,
        }

    if format == "wide":
        resolved_date = date_col
        if resolved_date is None and not is_pit_index(df.index) and not isinstance(df.index, pd.DatetimeIndex):
            first_col = str(df.columns[0]) if len(df.columns) > 0 else ""
            if first_col.lower() in _DATE_COL_ALIASES:
                resolved_date = first_col
        return "wide", {"date_col": resolved_date}

    # format == "auto"
    if is_pit_index(df.index) or isinstance(df.index, pd.DatetimeIndex):
        return "wide", {"date_col": None}

    if date_col is not None:
        return "wide", {"date_col": date_col}

    low_map = {str(c).lower(): str(c) for c in df.columns}
    has_sym = next((low_map[a] for a in _SYMBOL_COL_ALIASES if a in low_map), None)
    has_date = next((low_map[a] for a in _DATE_COL_ALIASES if a in low_map), None)

    if has_sym is not None and has_date is not None and 3 <= len(df.columns) <= 4:
        used = {has_sym, has_date}
        biz_cand = None
        for b_alias in ("biz_date", "enddate", "end_date", "report_date"):
            if b_alias in low_map and low_map[b_alias] not in used:
                biz_cand = low_map[b_alias]
                used.add(biz_cand)
                break
        rem = [str(c) for c in df.columns if str(c) not in used]
        if len(rem) == 1:
            return "long", {
                "symbol_col": has_sym,
                "ann_date_col": has_date,
                "biz_date_col": biz_cand,
                "value_col": rem[0],
                "date_col": None,
            }

    if len(df.columns) >= 2 and str(df.columns[0]).lower() in _DATE_COL_ALIASES:
        return "wide", {"date_col": str(df.columns[0])}

    raise PITContractError(
        "无法自动判定输入表为长表还是宽表；请显式指定 format='long' (+ symbol_col/ann_date_col/value_col) "
        f"或 format='wide' (+ date_col)。当前列: {list(df.columns)[:12]}"
    )


def prepare_pit_frame(
    df: pd.DataFrame,
    *,
    format: InputFormat = "auto",
    symbol_col: str | None = None,
    ann_date_col: str | None = None,
    biz_date_col: str | None = None,
    value_col: str | None = None,
    date_col: str | None = None,
    agg: str = "last",
    normalize_symbols: bool = True,
    asset_cat: str | None = None,
    dtype: str | None = None,
    allow_nat_ann: bool = False,
    check_ann_ge_biz: bool = True,
    matrix_name: str = "",
) -> pd.DataFrame:
    """将任意长表/宽表 DataFrame 清洗、归一化并校验为标准 PIT 矩阵 DataFrame。"""
    if not isinstance(df, pd.DataFrame):
        raise PITContractError(f"输入必须是 pandas.DataFrame，收到 {type(df).__name__}")
    if df.empty:
        raise PITContractError(f"{matrix_name or 'input'}: 输入 DataFrame 为空")

    resolved_cat = asset_cat or (parse_asset_cat(matrix_name) if matrix_name else "stock")
    detected_fmt, cols = _detect_format(
        df,
        format=format,
        symbol_col=symbol_col,
        ann_date_col=ann_date_col,
        biz_date_col=biz_date_col,
        value_col=value_col,
        date_col=date_col,
    )

    if detected_fmt == "long":
        sym_c = cols["symbol_col"]
        ann_c = cols["ann_date_col"]
        biz_c = cols["biz_date_col"]
        val_c = cols["value_col"]
        assert sym_c and ann_c and val_c
        work = df.copy()
        if normalize_symbols:
            work[sym_c] = normalize_symbol_series(work[sym_c], asset_cat=resolved_cat)
        pit_df = to_pit(
            work,
            symbol=sym_c,
            value=val_c,
            ann_date=ann_c,
            biz_date=biz_c,
            agg=agg,
        )
    else:
        pit_df = wide_to_pit(df, date_col=cols["date_col"])
        if normalize_symbols:
            pit_df = normalize_columns(pit_df, asset_cat=resolved_cat)
            if pit_df.columns.duplicated().any():
                # 同一物理标的在宽表中有多种写法时按最后一个非空值归并
                pit_df = pit_df.T.groupby(level=0).last().T

    if dtype is not None:
        pit_df = pit_df.astype(dtype)

    pit_df = pit_df.sort_index()
    try:
        if not pit_df.columns.is_monotonic_increasing:
            pit_df = pit_df.sort_index(axis=1)
    except TypeError:
        pass

    validate_pit_frame(
        pit_df,
        matrix_name=matrix_name,
        allow_nat_ann=allow_nat_ann,
        check_ann_ge_biz=check_ann_ge_biz,
    )
    return pit_df


def matrixify(
    df: pd.DataFrame,
    *,
    name: str,
    root: str | Path,
    format: InputFormat = "auto",
    symbol_col: str | None = None,
    ann_date_col: str | None = None,
    biz_date_col: str | None = None,
    value_col: str | None = None,
    date_col: str | None = None,
    agg: str = "last",
    normalize_symbols: bool = True,
    asset_cat: str | None = None,
    dtype: str | None = None,
    allow_nat_ann: bool = False,
    check_ann_ge_biz: bool = True,
    mode: WriteMode = "full",
    since: str | pd.Timestamp | None = None,
    compact: bool = True,
    allow_overwrite: bool = False,
    sources: Sequence[str] | None = None,
    region: str | None = None,
    asset_class: str | None = None,
    variant: str = "",
    version: str = "v1",
    status: AssetStatus = "stable",
    description: str = "",
    contract: AssetContract | None = None,
    lineage: AssetLineage | None = None,
    owner: str | None = None,
    strict_name: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
    write_readme: bool = True,
    extra: dict[str, Any] | None = None,
) -> Path:
    """核心入口：把任意 DataFrame 转为标准 PIT 矩阵并原子落盘至 ``<root>/<name>/``。"""
    validate_asset_name(
        name,
        layer="matrix",
        strict=strict_name,
        forbidden_tokens=forbidden_tokens,
    )
    pit_df = prepare_pit_frame(
        df,
        format=format,
        symbol_col=symbol_col,
        ann_date_col=ann_date_col,
        biz_date_col=biz_date_col,
        value_col=value_col,
        date_col=date_col,
        agg=agg,
        normalize_symbols=normalize_symbols,
        asset_cat=asset_cat,
        dtype=dtype,
        allow_nat_ann=allow_nat_ann,
        check_ann_ge_biz=check_ann_ge_biz,
        matrix_name=name,
    )

    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    target_dir = store.matrix_dir(root_path, name)

    if mode == "full":
        if target_dir.exists() and not allow_overwrite:
            raise FileExistsError(
                f"目标 matrix 目录已存在且默认禁止原地覆盖: {target_dir}；"
                "如需增量追加请传 mode='append'，或显式传 allow_overwrite=True / 升版本号写新路径"
            )
        store.write_full(target_dir, pit_df)
        write_matrix_manifest(
            target_dir,
            matrix_name=name,
            matrix_df=pit_df,
            sources=sources,
            region=region,
            asset_class=asset_class,
            variant=variant,
            version=version,
            status=status,
            description=description,
            contract=contract,
            lineage=lineage,
            owner=owner,
            strict_name=False,
            write_readme=write_readme,
            extra=extra,
        )
        return target_dir

    if mode == "append":
        if not store.exists(target_dir):
            store.write_full(target_dir, pit_df)
            write_matrix_manifest(
                target_dir,
                matrix_name=name,
                matrix_df=pit_df,
                sources=sources,
                region=region,
                asset_class=asset_class,
                variant=variant,
                version=version,
                status=status,
                description=description,
                contract=contract,
                lineage=lineage,
                owner=owner,
                strict_name=False,
                write_readme=write_readme,
                extra=extra,
            )
            return target_dir

        store.append_days(target_dir, pit_df, since=since)
        if compact:
            store.compact_years(target_dir)
        wm = store.watermark(target_dir)
        cols_n = len(store.last_file_columns(target_dir))
        if (target_dir / "_manifest.json").is_file() and wm is not None:
            append_watermark(
                target_dir,
                new_date_max=wm.date().isoformat(),
                n_symbols=cols_n,
            )
        else:
            full_df = store.read_all(target_dir)
            write_matrix_manifest(
                target_dir,
                matrix_name=name,
                matrix_df=full_df,
                sources=sources,
                region=region,
                asset_class=asset_class,
                variant=variant,
                version=version,
                status=status,
                description=description,
                contract=contract,
                lineage=lineage,
                owner=owner,
                strict_name=False,
                write_readme=write_readme,
                extra=extra,
            )
        return target_dir

    raise ValueError(f"不支持的写入模式 mode={mode!r}，应为 'full' 或 'append'")


def ingest_file(
    path: str | Path,
    *,
    name: str,
    root: str | Path,
    sheet_name: str | int = 0,
    read_kwargs: dict[str, Any] | None = None,
    **matrixify_kwargs: Any,
) -> Path:
    """一步将任意本地表格文件（Excel/CSV/TSV/Parquet/JSON）转为标准 PIT 矩阵。"""
    src_path = Path(path)
    df = read_tabular(src_path, sheet_name=sheet_name, **(read_kwargs or {}))
    lineage = matrixify_kwargs.get("lineage")
    if lineage is None:
        matrixify_kwargs["lineage"] = AssetLineage(
            upstream=[{"name": src_path.name}],
        )
    elif not lineage.upstream:
        lineage.upstream = [{"name": src_path.name}]
    return matrixify(df, name=name, root=root, **matrixify_kwargs)


class MatrixBuilder:
    """源无关矩阵资产构建器（面向单目录根的便捷封装）。"""

    def __init__(self, root: str | Path = "./matrix_store") -> None:
        self.root = Path(root)

    def route(self, name: str) -> Path:
        return store.matrix_dir(self.root, name)

    def write(self, name: str, df: pd.DataFrame, **kwargs: Any) -> Path:
        kwargs.setdefault("mode", "full")
        return matrixify(df, name=name, root=self.root, **kwargs)

    def append(self, name: str, df: pd.DataFrame, **kwargs: Any) -> Path:
        kwargs["mode"] = "append"
        return matrixify(df, name=name, root=self.root, **kwargs)

    def ingest_file(self, path: str | Path, *, name: str, **kwargs: Any) -> Path:
        return ingest_file(path, name=name, root=self.root, **kwargs)

    def save_pool(self, name: str, df: pd.DataFrame, **kwargs: Any) -> Path:
        return save_pool(df, name=name, root=self.root, **kwargs)

    def save_feature(self, name: str, data: Any, **kwargs: Any) -> Path:
        return save_feature(data, name=name, root=self.root, **kwargs)

    def delete(self, name: str, *, confirm: bool = False) -> bool:
        if not confirm:
            raise ValueError("删除 matrix 必须显式传 confirm=True")
        target = self.route(name)
        removed = False
        if target.is_dir():
            shutil.rmtree(target)
            removed = True
        single = self.root / f"{name}.parquet"
        if single.is_file():
            single.unlink()
            removed = True
        for sidecar in (
            self.root / f"{name}.manifest.json",
            self.root / f"{name}.md",
        ):
            if sidecar.is_file():
                sidecar.unlink()
        return removed

    def catalog(
        self,
        *,
        output_json: str | Path | None = None,
        output_md: str | Path | None = None,
    ) -> list[dict[str, Any]]:
        return rebuild_asset_catalog(
            self.root,
            output_json=output_json,
            output_md=output_md,
        )


# ---------------------------------------------------------------------------
# 零依赖 Class-Based 脚本契约（供同事在 data/matrix/<name>.py 独立编写与执行）
# ---------------------------------------------------------------------------


def _to_class_name(name: str, suffix: str = "Matrix") -> str:
    parts = [p for p in re.split(r"[^0-9A-Za-z]+", name) if p]
    camel = "".join(p[:1].upper() + p[1:] for p in parts) or "Custom"
    if camel[0].isdigit():
        camel = f"M{camel}"
    return camel if camel.endswith(suffix) else f"{camel}{suffix}"


class BaseMatrix:
    """零外部依赖的 Class-Based Matrix 脚本基类。

    同事在 ``data/matrix/<name>.py`` 继承本类并覆写 ``build()`` 返回任意长表/宽表
    ``pd.DataFrame``，即可经 ``cli.py run <script.py> --root <target_dir>``
    一键落盘至目标目录（本地路径或云上私有矩阵目录）。
    """

    _IS_STANDALONE_MATRIX_CLASS: bool = True

    name: str = ""
    sources: Sequence[str] = ()
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    version: str = "v1"
    status: AssetStatus = "stable"
    description: str = ""

    # 成形参数（默认 auto 自动识别长表/宽表）
    format: InputFormat = "auto"
    symbol_col: str | None = None
    ann_date_col: str | None = None
    biz_date_col: str | None = None
    value_col: str | None = None
    date_col: str | None = None
    agg: str = "last"
    normalize_symbols: bool = True
    asset_cat: str | None = None
    dtype: str | None = None
    allow_nat_ann: bool = False
    check_ann_ge_biz: bool = True
    contract: AssetContract | None = None
    owner: str | None = None
    strict_name: bool = True
    known_limitations: Sequence[str] = ()
    upstream: Sequence[dict[str, str]] = ()

    def build(self) -> pd.DataFrame:
        raise NotImplementedError(f"{type(self).__name__} 必须实现 build(self) -> pd.DataFrame")

    def run(
        self,
        root: str | Path,
        *,
        mode: WriteMode = "full",
        allow_overwrite: bool = False,
        script_path: str = "",
    ) -> Path:
        if not self.name:
            raise ValueError(f"{type(self).__name__} 必须声明非空类属性 `name`")
        df = self.build()
        lineage = AssetLineage(
            build_script=script_path,
            upstream=[dict(u) for u in self.upstream],
            known_limitations=list(self.known_limitations),
        )
        if self.owner:
            lineage.owner = self.owner
        return matrixify(
            df,
            name=self.name,
            root=root,
            format=self.format,
            symbol_col=self.symbol_col,
            ann_date_col=self.ann_date_col,
            biz_date_col=self.biz_date_col,
            value_col=self.value_col,
            date_col=self.date_col,
            agg=self.agg,
            normalize_symbols=self.normalize_symbols,
            asset_cat=self.asset_cat,
            dtype=self.dtype,
            allow_nat_ann=self.allow_nat_ann,
            check_ann_ge_biz=self.check_ann_ge_biz,
            mode=mode,
            allow_overwrite=allow_overwrite,
            sources=self.sources,
            region=self.region,
            asset_class=self.asset_class,
            variant=self.variant,
            version=self.version,
            status=self.status,
            description=self.description,
            contract=self.contract,
            lineage=lineage,
            owner=self.owner,
            strict_name=self.strict_name,
        )


def _discover_matrix_classes(script_path: Path) -> list[type[BaseMatrix]]:
    skill_root = str(Path(__file__).resolve().parents[1])
    if skill_root not in sys.path:
        sys.path.insert(0, skill_root)
    mod_name = f"_standalone_matrix_{script_path.stem}_{abs(hash(script_path.resolve()))}"
    spec = importlib.util.spec_from_file_location(mod_name, script_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载 matrix 脚本: {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    found: list[type[BaseMatrix]] = []
    for _, obj in inspect.getmembers(module, inspect.isclass):
        if obj.__module__ != mod_name:
            continue
        if obj.__name__.startswith("_"):
            continue
        if not getattr(obj, "_IS_STANDALONE_MATRIX_CLASS", False):
            continue
        if getattr(obj, "name", ""):
            found.append(obj)
    return found


def run_matrix_script(
    script_path: str | Path,
    *,
    root: str | Path,
    name: str | None = None,
    mode: WriteMode = "full",
    allow_overwrite: bool = False,
) -> list[Path]:
    """加载并执行 ``data/matrix/*.py`` 中的全部（或指定名称）``BaseMatrix`` 子类。"""
    p = Path(script_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"matrix 脚本不存在: {p}")
    classes = _discover_matrix_classes(p)
    if name is not None:
        classes = [c for c in classes if c.name == name]
    if not classes:
        raise ValueError(
            f"在 {p} 中未找到可执行的 BaseMatrix 子类"
            + (f" (name={name!r})" if name else "")
        )
    outputs: list[Path] = []
    for cls in classes:
        out_dir = cls().run(
            root=root,
            mode=mode,
            allow_overwrite=allow_overwrite,
            script_path=p.name,
        )
        outputs.append(out_dir)
    return outputs


def scaffold_matrix_script(
    name: str,
    *,
    output_dir: str | Path = "data/matrix",
    sources: Sequence[str] = (),
    description: str = "",
    overwrite: bool = False,
) -> Path:
    """在 ``data/matrix/<name>.py`` 生成独立可运行的 Class-Based Matrix 脚本模板。"""
    validate_asset_name(name, layer="matrix", strict=True)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    target = out_root / f"{name}.py"
    if target.exists() and not overwrite:
        raise FileExistsError(f"脚本已存在: {target}（如需覆盖请传 overwrite=True）")

    cls_name = _to_class_name(name, suffix="Matrix")
    src_tuple = repr(tuple(sources)) if sources else "()"
    desc_repr = repr(description or f"{name} 标准 PIT 矩阵")
    code = f'''"""Class-Based Matrix 构建脚本: {name}

独立运行（无需任何宿主框架）:
    python3 <MATRIX_SKILL_DIR>/scripts/cli.py run {target.as_posix()} --root <目标输出目录>
"""

from __future__ import annotations

import pandas as pd
from scripts import BaseMatrix


class {cls_name}(BaseMatrix):
    name = {name!r}
    sources = {src_tuple}
    region = "cn"
    asset_class = "eq_stock"
    description = {desc_repr}

    # 若 build() 返回长表，取消下面注释并填写列名；若返回宽表（日期索引或首列为日期）保持 None 即可
    # format = "long"
    # symbol_col = "secucode"
    # ann_date_col = "tradingday"
    # biz_date_col = None  # 财报类可填 "enddate"
    # value_col = "closeprice"

    def build(self) -> pd.DataFrame:
        """从任意数据源（Excel/CSV/Parquet/数据库/API）取数并返回 DataFrame。"""
        raise NotImplementedError("请在此实现取数与矢量计算逻辑，返回 DataFrame")
'''
    target.write_text(code, encoding="utf-8")
    return target
