"""Pool Skill 源无关只读查询与动态交集工具（零外部依赖）。"""

from __future__ import annotations

import os
import re
import shutil
import warnings
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from .manifest import MANIFEST_FILENAME, load_pool_manifest
from .symbols import (
    CodeStyle,
    normalize_columns,
    normalize_symbol,
    resolve_code_style,
    translate,
    translate_columns,
)

_PART_PQ_RE = re.compile(r"^(\d{4}|\d{4}-\d{2}-\d{2})\.parquet$")


def _read_dir_or_file_parquet(path: Path) -> pd.DataFrame:
    """兼容读取目录内 data.parquet、单文件 .parquet 以及年/日分区矩阵目录。"""
    if path.is_file():
        return pd.read_parquet(path)
    if path.is_dir():
        data_pq = path / "data.parquet"
        if data_pq.is_file():
            return pd.read_parquet(data_pq)
        part_files = sorted(
            p for p in path.iterdir()
            if p.is_file() and _PART_PQ_RE.match(p.name) and p.stem != "0000-00-00"
        )
        if part_files:
            # 若同年年块与日文件并存，优先年块
            years = {p.stem for p in part_files if len(p.stem) == 4}
            picked = [p for p in part_files if len(p.stem) == 4 or p.stem[:4] not in years]
            import pyarrow.dataset as pds
            import pyarrow.parquet as pq

            if len(picked) == 1:
                return pd.read_parquet(picked[0])
            schema = pq.read_schema(picked[-1])
            return pds.dataset([str(p) for p in picked], schema=schema, format="parquet").to_table().to_pandas()
    raise FileNotFoundError(f"无法从路径读取 parquet 数据: {path}")


def _pool_storage_path(root: Path, name: str) -> tuple[Path, str] | None:
    d = root / name
    if d.is_dir() and (d / "data.parquet").is_file():
        return d / "data.parquet", "dir"
    f = root / f"{name}.parquet"
    if f.is_file():
        return f, "single_file"
    if d.is_dir() and any(_PART_PQ_RE.match(p.name) for p in d.iterdir() if p.is_file()):
        return d, "partitioned_dir"
    return None


class PoolReader:
    """源无关标准化股票池读取器（支持单根或优先级多根，如公共池优先 -> 个人池）。"""

    def __init__(
        self,
        pool_root: str | Path | Sequence[str | Path] | None = None,
        *,
        extra_roots: Sequence[str | Path] | None = None,
        code_style: CodeStyle | None = None,
    ) -> None:
        roots: list[Path] = []
        if pool_root is None:
            roots.append(Path(os.environ.get("POOL_ROOT") or "./pool_store"))
        elif isinstance(pool_root, (str, Path)):
            roots.append(Path(pool_root))
        else:
            roots.extend(Path(r) for r in pool_root)
        if extra_roots:
            roots.extend(Path(r) for r in extra_roots)

        dedup: list[Path] = []
        seen: set[Path] = set()
        for r in roots:
            if r not in seen:
                dedup.append(r)
                seen.add(r)
        self.pool_roots: tuple[Path, ...] = tuple(dedup or [Path("./pool_store")])
        self.pool_root: Path = self.pool_roots[0]
        self.code_style: CodeStyle = resolve_code_style(code_style)

    def resolve_source(self, name: str) -> dict[str, Any] | None:
        hits: list[tuple[Path, Path, str]] = []
        for root in self.pool_roots:
            found = _pool_storage_path(root, name)
            if found is not None:
                hits.append((root, found[0], found[1]))
        if not hits:
            return None
        win_root, win_path, layout = hits[0]
        return {
            "name": name,
            "root": str(win_root),
            "path": str(win_path),
            "layout": layout,
            "shadowed_roots": [str(r) for r, _, _ in hits[1:]],
        }

    def exists(self, name: str) -> bool:
        return self.resolve_source(name) is not None

    def list(self, *, prefix: str | None = None) -> list[str]:
        names: set[str] = set()
        for root in self.pool_roots:
            if not root.is_dir():
                continue
            for child in root.iterdir():
                if child.name.startswith((".", "_")):
                    continue
                if child.is_dir() and (
                    (child / "data.parquet").is_file()
                    or any(_PART_PQ_RE.match(p.name) for p in child.iterdir() if p.is_file())
                ):
                    names.add(child.name)
                elif child.is_file() and child.suffix == ".parquet":
                    names.add(child.stem)
        out = sorted(names)
        return [n for n in out if n.startswith(prefix)] if prefix else out

    def load(
        self,
        name: str,
        *,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
        symbols: Sequence[str] | None = None,
        code_style: CodeStyle | None = None,
    ) -> pd.DataFrame:
        """读取股票池布尔宽表（``DatetimeIndex × symbol``，默认 Wind 风格）。"""
        src = self.resolve_source(name)
        if src is None:
            searched = ", ".join(str(r) for r in self.pool_roots)
            raise FileNotFoundError(f"pool {name!r} 不存在（已搜索: {searched}）")
        df = _read_dir_or_file_parquet(Path(src["path"]))
        if isinstance(df.index, pd.MultiIndex):
            df = df.reset_index(level=0, drop=True).groupby(level=0).last()
        df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
        df = df.sort_index()
        if start is not None:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end is not None:
            df = df.loc[df.index <= pd.Timestamp(end)]
        df = normalize_columns(df).fillna(False).astype(bool)
        if symbols is not None:
            norm_syms = [normalize_symbol(str(s)) for s in symbols]
            df = df.reindex(columns=norm_syms, fill_value=False)
        target_style = resolve_code_style(code_style) if code_style is not None else self.code_style
        if target_style != "wind":
            df = translate_columns(df, target_style)
        return df

    def members_at(
        self,
        name: str,
        date: str | pd.Timestamp,
        *,
        code_style: CodeStyle | None = None,
    ) -> list[str]:
        """PIT 单日查询：返回截至 ``date`` 最近一期处于池内的全部标的代码（升序列表）。"""
        ts = pd.Timestamp(date).normalize()
        df = self.load(name, end=ts, code_style=code_style)
        if df.empty:
            return []
        row = df.iloc[-1]
        return sorted(str(sym) for sym, active in row.items() if bool(active))

    def coverage_stats(self, name: str) -> dict[str, Any]:
        df = self.load(name)
        if df.empty:
            return {"n_dates": 0, "n_symbols": 0, "min": 0, "median": 0.0, "mean": 0.0, "max": 0, "zero_days": 0}
        counts = df.sum(axis=1)
        return {
            "date_min": df.index.min().date().isoformat(),
            "date_max": df.index.max().date().isoformat(),
            "n_dates": int(len(df)),
            "n_symbols": int(df.shape[1]),
            "min": int(counts.min()),
            "median": round(float(counts.median()), 2),
            "mean": round(float(counts.mean()), 2),
            "max": int(counts.max()),
            "zero_days": int((counts == 0).sum()),
        }

    def inspect(self, name: str) -> dict[str, Any]:
        src = self.resolve_source(name)
        if src is None:
            raise FileNotFoundError(f"pool {name!r} 不存在")
        p = Path(src["path"])
        manifest_dict = None
        for cand in (p.parent if p.name == "data.parquet" else p,):
            try:
                manifest_dict = load_pool_manifest(cand).to_dict()
                break
            except Exception:
                continue
        stats = self.coverage_stats(name)
        return {
            "name": name,
            "root": src["root"],
            "path": src["path"],
            "layout": src["layout"],
            "coverage": stats,
            "manifest": manifest_dict,
        }

    def delete(self, name: str, *, confirm: bool = False) -> bool:
        if not confirm:
            raise ValueError("删除 pool 必须显式传 confirm=True")
        removed = False
        d = self.pool_root / name
        if d.is_dir():
            shutil.rmtree(d)
            removed = True
        for f in (
            self.pool_root / f"{name}.parquet",
            self.pool_root / f"{name}.manifest.json",
            self.pool_root / f"{name}.md",
        ):
            if f.is_file():
                f.unlink()
                removed = True
        return removed


def _load_any_panel(
    source: pd.DataFrame | str | Path,
    *,
    matrix_root: str | Path | Sequence[str | Path] | None = None,
    start: str | None = None,
    end: str | None = None,
    code_style: CodeStyle = "wind",
) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if p.exists():
            df = _read_dir_or_file_parquet(p)
        elif matrix_root is not None:
            roots = [Path(matrix_root)] if isinstance(matrix_root, (str, Path)) else [Path(r) for r in matrix_root]
            found_path = None
            for r in roots:
                hit = _pool_storage_path(r, str(source))
                if hit is not None:
                    found_path = hit[0]
                    break
            if found_path is None:
                raise FileNotFoundError(f"在 matrix_root 中未找到过滤表 {source!r}")
            df = _read_dir_or_file_parquet(found_path)
        else:
            raise FileNotFoundError(f"无法读取数据表 {source!r}（路径不存在且未提供 matrix_root）")

    if isinstance(df.index, pd.MultiIndex):
        df = df.reset_index(level=0, drop=True).groupby(level=0).last()
    df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
    df = df.sort_index()
    if start is not None:
        df = df.loc[df.index >= pd.Timestamp(start)]
    if end is not None:
        df = df.loc[df.index <= pd.Timestamp(end)]
    df = normalize_columns(df)
    if code_style != "wind":
        df = translate_columns(df, code_style)
    return df


def load_universe_mask(
    pool: pd.DataFrame | str | Path,
    *,
    filters: Iterable[tuple[Any, ...]] | None = None,
    start: str | None = None,
    end: str | None = None,
    pool_root: str | Path | Sequence[str | Path] | None = None,
    matrix_root: str | Path | Sequence[str | Path] | None = None,
    code_style: CodeStyle = "wind",
    min_daily_count: int = 1,
    warn_drop_ratio: float = 0.5,
) -> pd.DataFrame:
    """最佳实践动态交集：基础 ``pool`` + 任意原子过滤矩阵 -> 可交易布尔掩码。

    ``filters`` 每项为 ``(source, op)`` 或 ``(source, op, threshold)``：
    - ``exclude_true`` / ``include_true``
    - ``gt`` / ``ge`` / ``lt`` / ``le``
    """
    if isinstance(pool, str) and not Path(pool).exists() and pool_root is not None:
        base_df = PoolReader(pool_root, code_style=code_style).load(pool, start=start, end=end)
    else:
        base_df = _load_any_panel(pool, start=start, end=end, code_style=code_style)

    mask = base_df.fillna(False).astype(bool)
    if mask.empty:
        warnings.warn("load_universe_mask: 基础 pool 切片为空", stacklevel=2)
        return mask

    base_mean = float(mask.sum(axis=1).mean())
    for idx, spec in enumerate(filters or []):
        if len(spec) == 2:
            src, op = spec
            threshold = None
        elif len(spec) == 3:
            src, op, threshold = spec
        else:
            raise ValueError(f"filter[{idx}] 应为 (source, op[, threshold])，收到 {spec!r}")

        fdf = _load_any_panel(src, matrix_root=matrix_root, start=start, end=end, code_style=code_style)
        aligned = fdf.reindex(index=mask.index, columns=mask.columns)

        if op == "exclude_true":
            cond = ~aligned.fillna(False).astype(bool)
        elif op == "include_true":
            cond = aligned.fillna(False).astype(bool)
        elif op == "gt":
            cond = aligned.gt(threshold).fillna(False)
        elif op == "ge":
            cond = aligned.ge(threshold).fillna(False)
        elif op == "lt":
            cond = aligned.lt(threshold).fillna(False)
        elif op == "le":
            cond = aligned.le(threshold).fillna(False)
        else:
            raise ValueError(f"不支持的过滤操作符: {op!r}")

        prev_mean = float(mask.sum(axis=1).mean())
        mask = mask & cond
        curr_mean = float(mask.sum(axis=1).mean())
        if prev_mean > 0 and (prev_mean - curr_mean) / prev_mean > warn_drop_ratio:
            warnings.warn(
                f"load_universe_mask: 过滤项 {src} ({op}) 使日均有效标的从 {prev_mean:.1f} 骤降至 {curr_mean:.1f}",
                stacklevel=2,
            )

    daily = mask.sum(axis=1)
    low_days = daily[daily < min_daily_count]
    if len(low_days) > 0:
        warnings.warn(
            f"load_universe_mask: {len(low_days)}/{len(daily)} 日有效标的数 < {min_daily_count} (基础日均 {base_mean:.1f})",
            stacklevel=2,
        )
    return mask
