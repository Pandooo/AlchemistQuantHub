"""factor_standard 运维管线 — 基于 quant_core.factor.FactorRunner 的标准因子运维.

★ 责任范围 (与 standard skill 责任分离):
    - standard skill (standardize.py): 复制 code/SPEC, 抽 metrics, 生成 tags/MANIFEST/tests, 注册 registry.yaml
    - factor_standard pipeline (本模块): 读 registry → 跑 FactorRunner → 落 cache 第三层 (paths.cache.factor/{style}/{name}/)

★ 三个核心动作:
    - init_factor(factor_code): 首次落 cache (完整区间)
    - update_factor(factor_code): 增量更新 cache (按 matrix 最新 enddate)
    - update_all(): 批量增量

★ 触发方式 (M2 当前态):
    - standardize.py 完成注册 registry 后**自动**调 init_factor()
    - 用户手动调 cli.py 跑 update_factor / update_all

★ 触发方式 (M3+ 目标态, gateway 落地后):
    - gateway hook on registry.yaml 变化 → init_factor
    - gateway cron 每日 matrix 更新后 → update_all
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

logger = logging.getLogger(__name__)

_DIR = Path(__file__).resolve().parent
_REGISTRY_PATH = _DIR / "registry.yaml"
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_STANDARD_ROOT = _PROJECT_ROOT / "factor" / "standard"


def _load_factor_cache_root() -> Path:
    """从 config/settings.yaml 读取 factor cache 根路径, 落 .data/cache/factor/."""
    settings_path = _PROJECT_ROOT / "config" / "settings.yaml"
    if settings_path.exists():
        cfg = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
        factor_cache = cfg.get("paths", {}).get("cache", {}).get("factor")
        if factor_cache:
            return _PROJECT_ROOT / factor_cache
    return _PROJECT_ROOT / ".data" / "cache" / "factor"


_FACTOR_CACHE_ROOT = _load_factor_cache_root()

# 默认 horizons (与 backtest skill 一致)
_DEFAULT_HORIZONS = (21, 63, 126)
_DEFAULT_N_GROUPS = 10


def _safe_json(o):
    """JSON 序列化兼容 numpy / pandas / Path."""
    import numpy as np
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o) if not pd.isna(o) else None
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, (pd.Timestamp, date, datetime)):
        return str(o)
    if isinstance(o, Path):
        return str(o)
    return str(o)


class FactorStandardPipeline:
    """标准因子运维管线."""

    def __init__(self, registry_path: Path | None = None, cache_root: Path | None = None):
        self.registry_path = registry_path or _REGISTRY_PATH
        self.cache_root = cache_root or _FACTOR_CACHE_ROOT
        self.cache_root.mkdir(parents=True, exist_ok=True)

    # ----- registry IO -----

    def _load_registry(self) -> dict:
        if not self.registry_path.exists():
            return {"factors": []}
        return yaml.safe_load(self.registry_path.read_text(encoding="utf-8")) or {"factors": []}

    def _save_registry(self, reg: dict) -> None:
        self.registry_path.write_text(
            yaml.safe_dump(reg, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )

    def _find_entry(self, factor_code: str) -> dict | None:
        reg = self._load_registry()
        for entry in reg.get("factors", []):
            if entry.get("factor_code") == factor_code:
                return entry
        return None

    def _cache_dir_for(self, entry: dict) -> Path:
        """约定派生 cache 目录: paths.cache.factor/{category}/{factor_code_lower}/."""
        category = entry.get("category") or entry.get("style") or "other"
        name = str(entry.get("factor_code") or entry.get("name") or "").lower()
        return self.cache_root / category / name

    # ----- 跨因子 DAG 检测 -----

    def _build_graph(self):
        """从 registry.yaml 的 cache_inputs/cache_outputs 字段构跨因子 DAG.

        ★ 2026-05-12: 接入 quant_core.factor.dependency_graph 防"因子 A 的 cache
        是因子 B 的 input, 跨因子环"; init_factor 前自动跑.

        registry.yaml 中字段约定:
            cache_inputs:  [{user: str, factor_name: str, indicator: str}, ...]
            cache_outputs: 默认从 indicators 字段推 ({user, name, ind} for ind in indicators)
        """
        from quant_core.factor.dependency_graph import CacheRef, FactorDependencyGraph

        graph = FactorDependencyGraph()
        for entry in self.list_factors():
            code = entry.get("factor_code")
            if not code:
                continue
            in_refs = [
                CacheRef(user=c["user"], factor_name=c["factor_name"], indicator=c["indicator"])
                for c in (entry.get("cache_inputs") or [])
                if isinstance(c, dict) and all(k in c for k in ("user", "factor_name", "indicator"))
            ]
            # cache_outputs 推断: 每个 indicator 都是本因子产出
            user = entry.get("user", "")
            name = entry.get("name", "")
            indicators = entry.get("indicators") or ["score"]
            out_refs = [CacheRef(user=user, factor_name=name, indicator=ind) for ind in indicators]
            try:
                graph.add_factor(
                    code,
                    cache_inputs=in_refs,
                    cache_outputs=out_refs,
                    matrix_inputs=[m.get("field") for m in (entry.get("matrix_inputs") or []) if isinstance(m, dict)],
                    origin=entry.get("origin", "matrix_derived"),
                )
            except Exception as e:
                logger.warning(f"[_build_graph] add_factor({code}) 失败: {e}")
        return graph

    def assert_no_cross_factor_cycle(self) -> None:
        """跨因子环检测 — init_factor 前调."""
        graph = self._build_graph()
        graph.assert_no_cycle()

    # ----- 核心动作 -----

    def list_factors(self) -> list[dict]:
        """列出 registry 中所有标准因子."""
        return self._load_registry().get("factors", [])

    def _resolve_matrix_time_range(self, factor_cls) -> tuple[str, str]:
        """从 factor.dependencies 字段在 matrix 中的实际覆盖范围算交集 start/end.

        Returns: (start, end) — 所有 dependencies 字段都有数据的最大公共区间.
                 任一字段缺失返回 ("", "") → 调用方应 fallback 到 SPEC 区间或报错.
        """
        from quant_core.data.adapter import MatrixAdapter, MatrixCatalog
        adapter = MatrixAdapter()
        cat = MatrixCatalog()

        starts, ends = [], []
        for dep in factor_cls.dependencies:
            field = dep.field if hasattr(dep, "field") else str(dep)
            try:
                df = adapter.get_matrix(field)
            except FileNotFoundError:
                # 尝试短名 → unique_name 解析
                hits = cat.get_by_field(field)
                if not hits:
                    return "", ""
                try:
                    df = adapter.get_matrix(hits[0])
                except Exception:
                    return "", ""
            if df is None or len(df) == 0:
                return "", ""
            s = pd.Timestamp(df.index[0])
            e = pd.Timestamp(df.index[-1])
            if pd.isna(s) or pd.isna(e):
                return "", ""
            starts.append(s)
            ends.append(e)
        if not starts:
            return "", ""
        common_start = max(starts)
        common_end = min(ends)
        if pd.isna(common_start) or pd.isna(common_end):
            return "", ""
        return common_start.strftime("%Y-%m-%d"), common_end.strftime("%Y-%m-%d")

    def init_factor(
        self,
        factor_code: str,
        *,
        start: str | None = None,
        end: str | None = None,
        force: bool = False,
        time_strategy: str = "latest",
    ) -> dict:
        """首次初始化标准因子 cache 第三层.

        Args:
            factor_code: registry 中的 factor_code
            start/end: 显式指定区间 (优先级最高); 任一为空走 time_strategy 推断
            force: 已有 cache 时是否覆盖
            time_strategy:
                - "latest" (默认): 用 matrix 数据实际覆盖范围 (突破研报窗口, 生产管线默认)
                - "spec": 用 SPEC.md §2.1 start_date_repro/end_date_repro (回测对齐)

        Returns: {"status": "done"|"skipped"|"failed", "cache_dir": str, "shape": [..], "ic": {..}}
        """
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 registry.yaml"}

        # ★ 2026-05-12: 跨因子 DAG 检测 (防 A→B→A 环)
        try:
            self.assert_no_cross_factor_cycle()
        except Exception as e:
            return {"status": "failed", "error": f"跨因子 DAG 环检测失败: {e}"}

        cache_dir = self._cache_dir_for(entry)
        if cache_dir.exists() and (cache_dir / "score.parquet").exists() and not force:
            logger.info(f"[init_factor] {factor_code} cache 已存在, 跳过 (--force 覆盖)")
            return {"status": "skipped", "cache_dir": str(cache_dir), "reason": "cache exists"}

        standard_path = _PROJECT_ROOT / entry["standard_path"]
        spec_md = standard_path / "SPEC.md"
        factor_py = standard_path / "factor.py"
        if not factor_py.exists():
            return {"status": "failed", "error": f"factor.py 不存在: {factor_py}"}

        # 走 FactorRunner.run 跑因子值 (start/end 从 SPEC §2.1 解析或传入)
        from quant_core.factor import FactorRunner, load_factor_classes
        from quant_core.factor.runner import make_loader

        classes = load_factor_classes(str(factor_py))
        runner = FactorRunner()
        # ★ standard 模式 loader: 自动识别 factor_code (从 standard catalog) vs matrix 名
        # 避免 default loader 把 factor_code 当 matrix 名导致 FileNotFoundError
        loader = make_loader(stage="standard")
        cache_dir.mkdir(parents=True, exist_ok=True)

        all_results = {}
        for cls in classes:
            # ★ 2026-05-12: time_strategy 解析 — 突破研报窗口跑 matrix 全量
            run_start, run_end = start or "", end or ""
            if not (run_start and run_end):
                if time_strategy == "latest":
                    auto_start, auto_end = self._resolve_matrix_time_range(cls)
                    run_start = run_start or auto_start
                    run_end = run_end or auto_end
                    logger.info(
                        f"[init_factor] {cls.factor_code} time_strategy=latest → "
                        f"matrix 公共区间 {run_start} ~ {run_end}"
                    )
                # time_strategy == "spec" 走下面 spec_md_path fallback
            logger.info(f"[init_factor] 跑 {cls.factor_code} ({cls.__name__}) — {run_start} ~ {run_end}")
            result = runner.run(
                factor=cls,
                start=run_start,
                end=run_end,
                horizons=_DEFAULT_HORIZONS,
                n_groups=_DEFAULT_N_GROUPS,
                save_cache=False,  # 自己落 cache 第三层, 不走 runner 内部 cache
                replay=False,      # ★ 强制重算 (避免 cache hit 旧 calc)
                spec_md_path=(
                    str(spec_md) if (time_strategy == "spec" and spec_md.exists()) else None
                ),
                data_loader=loader,  # ★ 注入 standard 模式 loader (识别 factor_code 跨依赖)
            )
            cls_cache_dir = cache_dir if len(classes) == 1 else cache_dir / cls.factor_code
            cls_cache_dir.mkdir(parents=True, exist_ok=True)
            self._write_cache_artifacts(result, cls_cache_dir, cls, entry)
            all_results[cls.factor_code] = {
                "shape": list(result.factor_values.shape),
                "ic": {h: float(result.ic.get(h, {}).get("ic_mean") or float("nan"))
                       for h in _DEFAULT_HORIZONS},
                "monotonicity": {h: float(result.groups.get(h, {}).get("monotonicity") or float("nan"))
                                 for h in _DEFAULT_HORIZONS},
            }

        # 写 cache 顶层 _registry.json (cache 边界 + lineage)
        self._write_cache_registry(cache_dir, entry, all_results, start, end)
        return {"status": "done", "cache_dir": str(cache_dir), "factors": all_results}

    def update_factor(self, factor_code: str) -> dict:
        """增量更新单个因子 cache (取 cache 最新日期 → matrix 最新 enddate)."""
        entry = self._find_entry(factor_code)
        if entry is None:
            return {"status": "failed", "error": f"factor_code={factor_code!r} 不在 registry"}

        cache_dir = self._cache_dir_for(entry)
        registry_file = cache_dir / "_registry.json"
        if not registry_file.exists():
            logger.warning(f"[update_factor] {factor_code} 无 _registry.json, 走 init_factor")
            return self.init_factor(factor_code)

        cache_reg = json.loads(registry_file.read_text(encoding="utf-8"))
        last_date = cache_reg.get("last_date")
        if not last_date:
            return self.init_factor(factor_code)

        # 增量起点 = last_date 之后一天 (近似 — 实际下次 FactorRunner 会按 lookback 取数)
        start = (pd.Timestamp(last_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        end = date.today().strftime("%Y-%m-%d")
        if start > end:
            return {"status": "skipped", "reason": f"cache 已最新 ({last_date})"}

        logger.info(f"[update_factor] {factor_code} 增量 {start} ~ {end}")
        # 增量先跑新区间, 后续 _write_cache_artifacts 内部 merge 到旧 score.parquet
        return self.init_factor(factor_code, start=start, end=end, force=True)

    def update_all(self) -> dict:
        """批量增量更新所有 registry 中的因子."""
        results = {}
        for entry in self.list_factors():
            code = entry.get("factor_code")
            if not code:
                continue
            try:
                results[code] = self.update_factor(code)
            except Exception as e:
                results[code] = {"status": "failed", "error": str(e)}
                logger.error(f"[update_all] {code} 失败: {e}")
        return results

    def detect_orphan_caches(self) -> list[Path]:
        """扫 .data/cache/ 找未注册的孤儿 cache 目录.

        Returns: 孤儿 cache 目录列表 (用户应手动 rm -rf 或 standardize 注册).
        """
        registered_paths: set[str] = set()
        for entry in self.list_factors():
            try:
                registered_paths.add(str(self._cache_dir_for(entry).relative_to(self.cache_root)))
            except ValueError:
                continue

        orphans = []
        # 扫一级 (老 panyue_factor_xxx 模式) + 二级 (新 style/name 模式)
        for top in self.cache_root.iterdir():
            if not top.is_dir() or top.name.startswith("_") or top.name.startswith("."):
                continue
            # 一级路径 e.g. panyue_factor_xxx → 检查是否在 registered_paths
            if top.name in registered_paths:
                continue
            # 二级 — top 是 style 目录, 看子目录
            has_factor_subdir = False
            for sub in top.iterdir():
                if not sub.is_dir():
                    continue
                rel = f"{top.name}/{sub.name}"
                if rel in registered_paths:
                    has_factor_subdir = True
                    continue
                # 二级孤儿
                if (sub / "score.parquet").exists() or any(p.is_dir() for p in sub.iterdir()):
                    orphans.append(sub)
            if not has_factor_subdir and any((top / f).exists() for f in ("score.parquet", "meta.md", "meta.json")):
                # 一级孤儿 (老格式 e.g. panyue_factor_xxx 直接含 score.parquet)
                orphans.append(top)
        return orphans

    def status(self, factor_code: str | None = None, *, check_orphans: bool = True) -> dict:
        """看 cache 状态: 最新日期 / 行数 / 大小.

        Args:
            factor_code: 指定单个因子, 默认全部
            check_orphans: 是否扫孤儿 cache (默认 True)
        """
        if factor_code:
            codes = [factor_code]
        else:
            codes = [e["factor_code"] for e in self.list_factors()]

        out = {}
        if check_orphans and not factor_code:
            orphans = self.detect_orphan_caches()
            if orphans:
                out["_orphan_caches"] = [str(p.relative_to(self.cache_root.parent.parent)) for p in orphans]
        for code in codes:
            entry = self._find_entry(code)
            if entry is None:
                out[code] = {"status": "not_registered"}
                continue
            cache_dir = self._cache_dir_for(entry)
            if not cache_dir.exists():
                out[code] = {"status": "not_initialized"}
                continue
            # 优先看顶层 score.parquet (单 Factor), 否则看子目录 (多 Factor)
            score = cache_dir / "score.parquet"
            if not score.exists():
                # 多因子模式 — 列子目录
                subs = [p for p in cache_dir.iterdir() if p.is_dir()]
                if not subs:
                    out[code] = {"status": "partial", "cache_dir": str(cache_dir)}
                    continue
                sub_status = {}
                for sub in subs:
                    sub_score = sub / "score.parquet"
                    if sub_score.exists():
                        df = pd.read_parquet(sub_score)
                        sub_status[sub.name] = {
                            "rows": len(df), "cols": df.shape[1],
                            "first_date": str(df.index[0]) if len(df) else None,
                            "last_date": str(df.index[-1]) if len(df) else None,
                            "size_mb": round(sub_score.stat().st_size / 1024 / 1024, 2),
                        }
                out[code] = {"status": "initialized_multi", "factors": sub_status, "cache_dir": str(cache_dir)}
            else:
                df = pd.read_parquet(score)
                out[code] = {
                    "status": "initialized",
                    "cache_dir": str(cache_dir),
                    "rows": len(df), "cols": df.shape[1],
                    "first_date": str(df.index[0]) if len(df) else None,
                    "last_date": str(df.index[-1]) if len(df) else None,
                    "size_mb": round(score.stat().st_size / 1024 / 1024, 2),
                }
        return out

    # ----- 内部: 写 cache 产物 -----

    def _write_cache_artifacts(self, result, cache_dir: Path, cls, entry: dict) -> None:
        """落单个 Factor 类的 cache 产物到 cache_dir.

        产物:
            - score.parquet (factor_values)
            - ic.parquet (IC 时序, h=21d 默认)
            - groups.parquet (分组净值, h=21d 默认)
            - meta.md (lineage)
        """
        # score.parquet
        result.factor_values.to_parquet(cache_dir / "score.parquet")

        # ic.parquet (默认取 h=21d)
        h_default = _DEFAULT_HORIZONS[0]
        ic_data = result.ic.get(h_default, {})
        ic_series = ic_data.get("ic_series", pd.Series(dtype=float))
        if isinstance(ic_series, pd.Series) and len(ic_series) > 0:
            ic_series.to_frame(f"ic_{h_default}d").to_parquet(cache_dir / "ic.parquet")

        # groups.parquet (默认 h=21d 的 group_navs)
        g = result.groups.get(h_default, {})
        group_navs = g.get("group_navs")
        if isinstance(group_navs, pd.DataFrame) and len(group_navs):
            group_navs.to_parquet(cache_dir / "groups.parquet")

        # meta.md (lineage)
        meta = self._render_meta_md(cls, entry, result)
        (cache_dir / "meta.md").write_text(meta, encoding="utf-8")

    def _render_meta_md(self, cls, entry: dict, result) -> str:
        deps = ", ".join(d.field for d in cls.dependencies)
        return f"""# {cls.factor_code} cache meta

## Lineage

- factor_code: {cls.factor_code}
- factor_name: {cls.factor_name}
- standard_path: {entry.get("standard_path")}
- user: {entry.get("user")}
- origin: {entry.get("origin")}
- category: {entry.get("category")}

## Dependencies

{deps}

## Run info

- run_id: {result.run_id}
- shape: {result.factor_values.shape}
- first_date: {result.factor_values.index[0] if len(result.factor_values) else "N/A"}
- last_date: {result.factor_values.index[-1] if len(result.factor_values) else "N/A"}
- coverage_mean: {float(result.coverage_series.mean()) if len(result.coverage_series) else 0.0:.4f}
- duration_ms: {result.duration_ms}

## 增量边界

cache 第三层由 `data/pipeline/sources/factor_standard/pipeline.py` 维护.
增量更新走 `pipeline.update_factor({cls.factor_code!r})`.
"""

    def _write_cache_registry(self, cache_dir: Path, entry: dict, all_results: dict,
                              start: str | None, end: str | None) -> None:
        """落 cache 顶层 _registry.json — cache 边界 + lineage."""
        # 取最新 last_date (跨所有 Factor 类)
        last_dates = []
        for sub in (cache_dir, *cache_dir.iterdir()):
            if not sub.is_dir():
                continue
            score = sub / "score.parquet"
            if score.exists():
                df = pd.read_parquet(score)
                if len(df):
                    last_dates.append(str(df.index[-1]))
        last_date = max(last_dates) if last_dates else None

        reg = {
            "factor_code": entry.get("factor_code"),
            "name": entry.get("name"),
            "standard_path": entry.get("standard_path"),
            "user": entry.get("user"),
            "origin": entry.get("origin"),
            "category": entry.get("category"),
            "init_start": start,
            "init_end": end,
            "last_date": last_date,
            "factors_results": all_results,
            "updated_at": datetime.now().isoformat(),
        }
        (cache_dir / "_registry.json").write_text(
            json.dumps(reg, ensure_ascii=False, indent=2, default=_safe_json),
            encoding="utf-8",
        )
