"""Feature Skill 源无关只读查询引擎 — 支持 Parquet 面板 / 零拷贝 mmap 张量包与动态 Pool 掩码叠加。"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .manifest import MANIFEST_FILENAME, load_feature_manifest
from .symbols import (
    CodeStyle,
    normalize_columns,
    normalize_symbol,
    resolve_code_style,
    translate,
    translate_columns,
)


@dataclass
class TensorPack:
    """离线张量包读取结果（支持 mmap 零拷贝与动态对齐后的 ``pool_mask``）。"""

    name: str
    arrays: dict[str, np.ndarray]
    dates: list[str]
    symbols: list[str]
    feature_names: list[str]
    pool_mask: np.ndarray | None = None  # 若消费时传入 pool_mask，自动对齐为 (T, N) bool ndarray
    manifest: dict[str, Any] | None = None


def _load_pool_mask_frame(pool_mask: pd.DataFrame | str | Path) -> pd.DataFrame:
    if isinstance(pool_mask, pd.DataFrame):
        df = pool_mask.copy()
    else:
        p = Path(pool_mask)
        pq_path = (p / "data.parquet") if p.is_dir() else p
        if not pq_path.is_file():
            raise FileNotFoundError(f"无法读取 pool_mask 文件: {pq_path}")
        df = pd.read_parquet(pq_path)
    if isinstance(df.index, pd.MultiIndex):
        df = df.reset_index(level=0, drop=True).groupby(level=0).last()
    df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
    df = normalize_columns(df).fillna(False).astype(bool).sort_index()
    return df


class FeatureReader:
    """源无关特征集读取器（支持单根或优先级多根，如公共特征优先 -> 个人特征）。"""

    def __init__(
        self,
        feature_root: str | Path | Sequence[str | Path] | None = None,
        *,
        extra_roots: Sequence[str | Path] | None = None,
        code_style: CodeStyle | None = None,
    ) -> None:
        roots: list[Path] = []
        if feature_root is None:
            roots.append(Path(os.environ.get("FEATURE_ROOT") or "./feature_store"))
        elif isinstance(feature_root, (str, Path)):
            roots.append(Path(feature_root))
        else:
            roots.extend(Path(r) for r in feature_root)
        if extra_roots:
            roots.extend(Path(r) for r in extra_roots)

        dedup: list[Path] = []
        seen: set[Path] = set()
        for r in roots:
            if r not in seen:
                dedup.append(r)
                seen.add(r)
        self.feature_roots: tuple[Path, ...] = tuple(dedup or [Path("./feature_store")])
        self.feature_root: Path = self.feature_roots[0]
        self.code_style: CodeStyle = resolve_code_style(code_style)

    def resolve_source(self, name: str) -> dict[str, Any] | None:
        hits: list[tuple[Path, Path, str]] = []
        for root in self.feature_roots:
            d = root / name
            if d.is_dir():
                if (d / "data.parquet").is_file():
                    hits.append((root, d, "parquet_panel"))
                elif any(p.suffix == ".npy" for p in d.iterdir() if p.is_file()):
                    hits.append((root, d, "numpy_tensor_pack"))
            elif (root / f"{name}.parquet").is_file():
                hits.append((root, root / f"{name}.parquet", "single_parquet"))
        if not hits:
            return None
        win_root, win_path, fmt = hits[0]
        return {
            "name": name,
            "root": str(win_root),
            "path": str(win_path),
            "storage_format": fmt,
            "shadowed_roots": [str(r) for r, _, _ in hits[1:]],
        }

    def exists(self, name: str) -> bool:
        return self.resolve_source(name) is not None

    def list(self, *, prefix: str | None = None) -> list[str]:
        names: set[str] = set()
        for root in self.feature_roots:
            if not root.is_dir():
                continue
            for child in root.iterdir():
                if child.name.startswith((".", "_")):
                    continue
                if child.is_dir() and (
                    (child / MANIFEST_FILENAME).is_file()
                    or (child / "data.parquet").is_file()
                    or any(p.suffix == ".npy" for p in child.iterdir() if p.is_file())
                ):
                    names.add(child.name)
                elif child.is_file() and child.suffix == ".parquet":
                    names.add(child.stem)
        out = sorted(names)
        return [n for n in out if n.startswith(prefix)] if prefix else out

    def inspect(self, name: str) -> dict[str, Any]:
        src = self.resolve_source(name)
        if src is None:
            searched = ", ".join(str(r) for r in self.feature_roots)
            raise FileNotFoundError(f"feature {name!r} 不存在（已搜索: {searched}）")
        p = Path(src["path"])
        manifest_dict = None
        try:
            manifest_dict = load_feature_manifest(p).to_dict()
        except Exception:
            pass
        return {
            "name": name,
            "root": src["root"],
            "path": src["path"],
            "storage_format": (manifest_dict or {}).get("extra", {}).get("storage_format", src["storage_format"]),
            "feature_names": (manifest_dict or {}).get("extra", {}).get("feature_names", []),
            "tensor_shapes": (manifest_dict or {}).get("extra", {}).get("tensor_shapes", {}),
            "state": (manifest_dict or {}).get("state"),
            "manifest": manifest_dict,
        }

    def load_panel(
        self,
        name: str,
        *,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
        symbols: Sequence[str] | None = None,
        features: Sequence[str] | None = None,
        pool_mask: pd.DataFrame | str | Path | None = None,
        code_style: CodeStyle | None = None,
    ) -> pd.DataFrame:
        """读取 Parquet 特征面板，并支持在消费时动态叠加 ``pool_mask``（不预裁源特征）。"""
        src = self.resolve_source(name)
        if src is None:
            raise FileNotFoundError(f"feature {name!r} 不存在")
        p = Path(src["path"])
        pq_file = (p / "data.parquet") if p.is_dir() else p
        if not pq_file.is_file():
            raise ValueError(f"feature {name!r} 不是 Parquet 面板，请使用 load_tensor_pack()")

        df = pd.read_parquet(pq_file)
        target_style = resolve_code_style(code_style) if code_style is not None else self.code_style

        if isinstance(df.index, pd.MultiIndex) and df.index.nlevels == 2:
            d_lvl = pd.DatetimeIndex(pd.to_datetime(df.index.get_level_values(0))).normalize()
            s_lvl = pd.Index([normalize_symbol(str(s)) for s in df.index.get_level_values(1)])
            df.index = pd.MultiIndex.from_arrays([d_lvl, s_lvl], names=["date", "symbol"])
            df = df.sort_index()
            keep = pd.Series(True, index=df.index)
            if start is not None:
                keep &= df.index.get_level_values(0) >= pd.Timestamp(start)
            if end is not None:
                keep &= df.index.get_level_values(0) <= pd.Timestamp(end)
            if symbols is not None:
                norm_s = {normalize_symbol(str(s)) for s in symbols}
                keep &= df.index.get_level_values(1).isin(norm_s)
            df = df.loc[keep.to_numpy()]
            if features is not None:
                df = df[[f for f in features if f in df.columns]]
            if pool_mask is not None:
                pm = _load_pool_mask_frame(pool_mask)
                pm_long = pm.stack(future_stack=True)
                pm_long.index.names = ["date", "symbol"]
                active_idx = pm_long[pm_long].index
                df = df.loc[df.index.isin(active_idx)]
            if target_style != "wind":
                new_s = pd.Index([translate(str(s), target_style) for s in df.index.get_level_values(1)])
                df = df.copy(deep=False)
                df.index = pd.MultiIndex.from_arrays([df.index.get_level_values(0), new_s], names=["date", "symbol"])
            return df

        df.index = pd.DatetimeIndex(pd.to_datetime(df.index)).normalize()
        df = normalize_columns(df).sort_index()
        if start is not None:
            df = df.loc[df.index >= pd.Timestamp(start)]
        if end is not None:
            df = df.loc[df.index <= pd.Timestamp(end)]
        if symbols is not None:
            norm_s = [normalize_symbol(str(s)) for s in symbols]
            df = df.reindex(columns=norm_s)
        if pool_mask is not None:
            pm = _load_pool_mask_frame(pool_mask).reindex(index=df.index, columns=df.columns, fill_value=False)
            df = df.where(pm)
        if target_style != "wind":
            df = translate_columns(df, target_style)
        return df

    def load_tensor_pack(
        self,
        name: str,
        *,
        keys: Sequence[str] | None = None,
        mmap: bool = True,
        start: str | pd.Timestamp | None = None,
        end: str | pd.Timestamp | None = None,
        symbols: Sequence[str] | None = None,
        pool_mask: pd.DataFrame | str | Path | None = None,
        code_style: CodeStyle | None = None,
    ) -> TensorPack:
        """读取深度学习离线张量包（默认 ``mmap_mode='r'`` 零拷贝），并按需动态对齐 ``pool_mask``。"""
        src = self.resolve_source(name)
        if src is None:
            raise FileNotFoundError(f"feature {name!r} 不存在")
        fdir = Path(src["path"])
        if not fdir.is_dir():
            raise ValueError(f"feature {name!r} 不是张量包目录")

        dates_path = fdir / "dates.npy"
        syms_path = fdir / "symbols.npy"
        fnames_path = fdir / "feature_names.json"

        dates = [str(x) for x in np.load(dates_path).tolist()] if dates_path.is_file() else []
        wind_syms = [normalize_symbol(str(x)) for x in np.load(syms_path).tolist()] if syms_path.is_file() else []
        fnames = json.loads(fnames_path.read_text(encoding="utf-8")) if fnames_path.is_file() else []

        # 计算日期与标的切片索引
        t_idx: np.ndarray | None = None
        if dates and (start is not None or end is not None):
            d_ts = pd.DatetimeIndex(pd.to_datetime(dates))
            t_mask = np.ones(len(d_ts), dtype=bool)
            if start is not None:
                t_mask &= d_ts >= pd.Timestamp(start)
            if end is not None:
                t_mask &= d_ts <= pd.Timestamp(end)
            t_idx = np.flatnonzero(t_mask)
            dates = [dates[i] for i in t_idx]

        s_idx: np.ndarray | None = None
        if wind_syms and symbols is not None:
            sym_pos = {s: i for i, s in enumerate(wind_syms)}
            picked = [sym_pos[normalize_symbol(str(s))] for s in symbols if normalize_symbol(str(s)) in sym_pos]
            s_idx = np.asarray(picked, dtype=np.int64)
            wind_syms = [wind_syms[i] for i in picked]

        reserved = {"dates.npy", "symbols.npy"}
        npy_files = sorted(p for p in fdir.iterdir() if p.is_file() and p.suffix == ".npy" and p.name not in reserved)
        wanted = set(keys) if keys is not None else None
        arrays: dict[str, np.ndarray] = {}
        mmap_mode = "r" if mmap else None
        for p in npy_files:
            k = p.stem
            if wanted is not None and k not in wanted:
                continue
            arr = np.load(p, mmap_mode=mmap_mode)
            if t_idx is not None and arr.ndim >= 1:
                arr = arr[t_idx]
            if s_idx is not None and arr.ndim >= 2:
                arr = arr[:, s_idx]
            arrays[k] = arr

        aligned_mask: np.ndarray | None = None
        if pool_mask is not None and dates and wind_syms:
            pm = _load_pool_mask_frame(pool_mask)
            d_idx = pd.DatetimeIndex(pd.to_datetime(dates))
            aligned_mask = pm.reindex(index=d_idx, columns=wind_syms, fill_value=False).to_numpy(dtype=bool)

        target_style = resolve_code_style(code_style) if code_style is not None else self.code_style
        out_syms = [translate(s, target_style) for s in wind_syms] if target_style != "wind" else wind_syms

        manifest_dict = None
        try:
            manifest_dict = load_feature_manifest(fdir).to_dict()
        except Exception:
            pass

        return TensorPack(
            name=name,
            arrays=arrays,
            dates=dates,
            symbols=out_syms,
            feature_names=fnames,
            pool_mask=aligned_mask,
            manifest=manifest_dict,
        )

    def load(self, name: str, **kwargs: Any) -> pd.DataFrame | TensorPack:
        """自动按存储形态分派 ``load_panel`` 或 ``load_tensor_pack``。"""
        info = self.inspect(name)
        if info["storage_format"] == "numpy_tensor_pack":
            return self.load_tensor_pack(name, **kwargs)
        return self.load_panel(name, **kwargs)

    def delete(self, name: str, *, confirm: bool = False) -> bool:
        if not confirm:
            raise ValueError("删除 feature 必须显式传 confirm=True")
        target = self.feature_root / name
        if target.is_dir():
            shutil.rmtree(target)
            return True
        single = self.feature_root / f"{name}.parquet"
        if single.is_file():
            single.unlink()
            return True
        return False
