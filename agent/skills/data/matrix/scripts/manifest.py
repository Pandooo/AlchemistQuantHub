"""标准数据资产 Manifest、两阶段原子落盘、目录扫盘与动态交集消费工具。

本模块对数据源零假设，适用于任何来源（本地文件、数据库查询、第三方 API、内存计算）
产出的 ``matrix`` / ``pool`` / ``feature`` 三类标准化资产：

1. **短小命名 + 结构化维度分工**：
   - 文件/目录名保持简短，仅强制 3 条通用底线：字符安全、禁轮次号（及可选禁用词）、
     涉及常见指数范围采用标准代码（如 ``000300``/``000905``，禁 ``hs300``/``zz500`` 别名）；
   - 完整维度（多源 ``sources`` / ``region`` / ``asset_class`` / ``variant`` / ``constraints``）
     作为结构化字段落盘至同目录 ``_manifest.json``，供 ``CATALOG.json`` 检索；
   - 默认证券代码风格统一为 Wind 格式（``.SH/.SZ/.BJ``），非 A 股代码原样透传。
2. **两阶段原子落盘**：
   - 先写隐藏临时目录 ``.tmp_<name>_<pid>/``，校验通过并生成 ``_manifest.json`` 与
     自动渲染 ``README.md`` 后，原子 ``os.rename`` 到目标路径；默认禁止原地覆盖。
3. **只读扫盘投影与动态交集消费**：
   - ``rebuild_asset_catalog`` 扫描 ``_manifest.json`` 生成 ``CATALOG.json`` / ``CATALOG.md``；
   - ``load_universe_mask`` 将基础 ``pool`` 与原子 ``matrix`` 过滤条件统一代码风格后动态求交集。
"""

from __future__ import annotations

import getpass
import json
import os
import re
import shutil
import subprocess
import warnings
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from . import store
from .symbols import CodeStyle, normalize_columns, normalize_symbol, translate_columns

UTC = timezone.utc

MANIFEST_SCHEMA_VERSION = "matrix-asset-manifest/v1"
MANIFEST_FILENAME = "_manifest.json"
PARQUET_MANIFEST_KEY = b"matrix_manifest"
_READ_PARQUET_MANIFEST_KEYS = (b"matrix_manifest",)

AssetLayer = Literal["matrix", "pool", "feature"]
AssetStatus = Literal["experimental", "stable", "deprecated"]
AdjMode = Literal["none", "backward", "factor", "n/a"]
MissingPolicy = Literal["nan", "explicit_mask", "n/a"]

VALID_REGIONS = frozenset({"cn", "hk", "us", "eu", "gb", "ea"})
VALID_ASSET_CLASSES = (
    "eq_stock",
    "eq_index",
    "fund",
    "fi_cb",
    "fi_bond",
    "edb",
)
VALID_VARIANTS = frozenset({"TTM", "QOQ", "YOY", "ttm", "qoq", "yoy"})

# 禁止出现的模糊指数别名（须改为 Wind 指数代码结构）
_FORBIDDEN_INDEX_ALIASES = {
    "hs300": "000300",
    "csi300": "000300",
    "zz500": "000905",
    "csi500": "000905",
    "zz800": "000906",
    "csi800": "000906",
    "zz1000": "000852",
    "csi1000": "000852",
    "zz2000": "932000",
    "csi2000": "932000",
    "sse50": "000016",
    "sz50": "000016",
}

# 禁止带研究轮次号 (r1, r2, r10 ...)
_ROUND_TOKEN_RE = re.compile(r"^r\d+$", re.IGNORECASE)

# 常用标准过滤原子基元语义约定（True = 命中异常状态，用于 exclude_true）
STANDARD_FILTER_ATOMS: dict[str, str] = {
    "is_st": "exclude_true (True=ST/*ST/退市整理期，需剔除)",
    "is_suspended": "exclude_true (True=当日停牌，需剔除)",
    "is_limit_up": "exclude_true (True=一字涨停不可买入，需剔除)",
    "is_limit_down": "exclude_true (True=一字跌停不可卖出，需剔除)",
    "ipo_days": "gt / ge (上市自然日或交易日数阈值，如 ('ipo_days', 'gt', 500))",
}

MAX_RECOMMENDED_NAME_LEN = 64


def _resolve_owner(owner: str | None = None) -> str:
    if owner and owner.strip():
        return owner.strip()
    for env_key in ("MATRIX_OWNER", "USER"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    try:
        return getpass.getuser() or "unknown"
    except Exception:
        return "unknown"


def _now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _detect_git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
    except Exception:
        return ""


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise


def validate_asset_name(
    name: str,
    *,
    layer: AssetLayer,
    strict: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
) -> list[str]:
    """校验标准资产命名的 3 条硬底线（字符安全 / 禁轮次号与禁用词 / 指数用 Wind {code}）。

    完整分类维度（``sources`` / ``region`` / ``asset_class`` / ``variant`` / ``constraints``）
    由同位 ``_manifest.json`` 承载，不再强制要求文件名拼齐固定段数。
    超过 64 字符仅发软提示，不阻断落盘。
    """
    issues: list[str] = []
    extra_forbidden = {str(t).strip().lower() for t in (forbidden_tokens or ()) if str(t).strip()}

    if not name or not isinstance(name, str) or not name.strip():
        issues.append("资产名不能为空")
    else:
        clean = name.strip()
        if "/" in clean or "\\" in clean or any(ch.isspace() for ch in clean):
            issues.append(f"资产名禁止包含路径分隔符或空白字符: {name!r}")

        tokens = re.split(r"[_\-.]+", clean)
        low_tokens = [t.lower() for t in tokens if t]

        for tok in low_tokens:
            if _ROUND_TOKEN_RE.match(tok):
                issues.append(f"命名严禁包含研究轮次号 {tok!r}: {name!r}")
            if tok in extra_forbidden:
                issues.append(f"命名包含禁用项目/任务标识 {tok!r}: {name!r}")

        for tok in low_tokens:
            if tok in _FORBIDDEN_INDEX_ALIASES:
                suggested = _FORBIDDEN_INDEX_ALIASES[tok]
                issues.append(
                    f"指数范围禁止使用非标别名 {tok!r}，请采用 Wind 代码结构 {suggested!r}: {name!r}"
                )

        if not issues and len(clean) > MAX_RECOMMENDED_NAME_LEN:
            warnings.warn(
                f"资产名 {clean!r} 长度为 {len(clean)} (> {MAX_RECOMMENDED_NAME_LEN})，"
                "建议保持表名精简，将多源/复杂过滤细节写入 _manifest.json",
                stacklevel=2,
            )

    if strict and issues:
        raise ValueError("数据资产命名不合规:\n- " + "\n- ".join(issues))
    return issues


@dataclass
class AssetContract:
    """标准数据资产可机检规约。"""

    code_style: CodeStyle = "wind"
    calendar: str = "CN_SSE"
    tz: str = "Asia/Shanghai"
    bar_anchor: str = "close"
    adj_mode: str = "n/a"  # none | backward | factor | n/a（严禁 forward）
    unit: str = "n/a"
    missing_policy: str = "nan"  # nan | explicit_mask | n/a（严禁 zero_fill）
    dtype: str = "float32"
    constraints: list[str] = field(default_factory=list)
    narrowed_reason: str = ""

    def validate(self, *, layer: AssetLayer) -> None:
        if self.code_style not in ("wind", "ricequant", "secucode"):
            raise ValueError(f"不支持的 code_style={self.code_style!r}")
        if self.adj_mode.lower() in ("forward", "qfq", "前复权"):
            raise ValueError(
                "严禁在共享标准层落盘前复权价格 (adj_mode='forward')；请存名义价+独立复权因子或后复权"
            )
        if self.missing_policy.lower() in ("zero_fill", "fill0", "0"):
            raise ValueError(
                "严禁在标准层预填 0 掩盖缺失值 (missing_policy='zero_fill')；缺失须保持 NaN 或显式掩码"
            )
        if layer == "feature" and self.constraints and not self.narrowed_reason.strip():
            raise ValueError(
                "feature 若收窄范围 (constraints 非空)，必须在 narrowed_reason 中说明合法例外原因"
            )


@dataclass
class AssetState:
    """运行时客观状态（由写入器从实际数据自动统计，禁止手填）。"""

    date_min: str | None = None
    date_max: str | None = None
    n_dates: int = 0
    n_symbols: int = 0
    null_rate: float = 0.0
    file_count: int = 0
    total_bytes: int = 0
    partitions: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=_now_iso)


@dataclass
class AssetLineage:
    """血缘、可复现脚本与已知局限。"""

    owner: str = field(default_factory=_resolve_owner)
    build_script: str = ""
    git_commit: str = field(default_factory=_detect_git_commit)
    upstream: list[dict[str, str]] = field(default_factory=list)
    known_limitations: list[str] = field(default_factory=list)


@dataclass
class DataAssetManifest:
    """标准数据资产唯一机器事实源（``_manifest.json``）。"""

    name: str
    layer: AssetLayer
    version: str = "v1"
    status: AssetStatus = "stable"
    sources: list[str] = field(default_factory=list)
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    deprecated_reason: str = ""
    replaced_by: str = ""
    description: str = ""
    contract: AssetContract = field(default_factory=AssetContract)
    state: AssetState = field(default_factory=AssetState)
    lineage: AssetLineage = field(default_factory=AssetLineage)
    extra: dict[str, Any] = field(default_factory=dict)
    schema_version: str = MANIFEST_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "identity": {
                "name": self.name,
                "layer": self.layer,
                "version": self.version,
                "status": self.status,
                "sources": list(self.sources),
                "region": self.region,
                "asset_class": self.asset_class,
                "variant": self.variant,
                "deprecated_reason": self.deprecated_reason,
                "replaced_by": self.replaced_by,
                "description": self.description,
            },
            "contract": asdict(self.contract),
            "state": asdict(self.state),
            "lineage": asdict(self.lineage),
            "extra": self.extra,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DataAssetManifest:
        ident = data.get("identity", {})
        return cls(
            name=ident["name"],
            layer=ident["layer"],
            version=ident.get("version", "v1"),
            status=ident.get("status", "stable"),
            sources=list(ident.get("sources") or []),
            region=ident.get("region", "cn"),
            asset_class=ident.get("asset_class", "eq_stock"),
            variant=ident.get("variant", ""),
            deprecated_reason=ident.get("deprecated_reason", ""),
            replaced_by=ident.get("replaced_by", ""),
            description=ident.get("description", ""),
            contract=AssetContract(**data.get("contract", {})),
            state=AssetState(**data.get("state", {})),
            lineage=AssetLineage(**data.get("lineage", {})),
            extra=data.get("extra", {}),
            schema_version=data.get("schema_version", MANIFEST_SCHEMA_VERSION),
        )

    def render_readme(self) -> str:
        """由 ``_manifest.json`` 确定性渲染人读 ``README.md``。"""
        c = self.contract
        s = self.state
        l = self.lineage
        lines = [
            f"# {self.name}",
            "",
            f"> 本文档由 `{MANIFEST_FILENAME}` 自动渲染（唯一机器事实源，请勿手工修改本文件）。",
            "",
        ]
        if self.status == "deprecated":
            lines.append(
                f"> **DEPRECATED**: {self.deprecated_reason or '已废弃'}"
                + (f" -> 请迁移至 `{self.replaced_by}`" if self.replaced_by else "")
            )
            lines.append("")
        if self.description:
            lines.extend([self.description, ""])

        lines.extend([
            "## 1. 身份与状态",
            "",
            "| 字段 | 值 |",
            "|---|---|",
            f"| 资产层 | `{self.layer}` |",
            f"| 数据源 (`sources`) | `{', '.join(self.sources) if self.sources else '-'}` |",
            f"| 地区 / 资产分类 / 变种 | `{self.region}` / `{self.asset_class}` / `{self.variant or '-'}` |",
            f"| 版本 | `{self.version}` |",
            f"| 状态 | `{self.status}` |",
            f"| 时间覆盖（水位） | `{s.date_min or '-'} ~ {s.date_max or '-'}` |",
            f"| 日期数 × 标的数量 | `{s.n_dates} × {s.n_symbols}` |",
            f"| 缺失率 | `{s.null_rate:.4%}` |",
            f"| 体积 / 文件数 | `{s.total_bytes:,} bytes` / `{s.file_count}` |",
            f"| 最后更新 (UTC) | `{s.updated_at}` |",
            "",
            "## 2. 数据规约（Contract）",
            "",
            "| 字段 | 约定 |",
            "|---|---|",
            f"| 证券代码风格 (`code_style`) | `{c.code_style}` |",
            f"| 日历 / 时区 / 锚点 | `{c.calendar}` / `{c.tz}` / `{c.bar_anchor}` |",
            f"| 复权口径 (`adj_mode`) | `{c.adj_mode}` |",
            f"| 单位量纲 (`unit`) | `{c.unit}` |",
            f"| 缺失策略 (`missing_policy`) | `{c.missing_policy}` |",
            f"| 数据类型 (`dtype`) | `{c.dtype}` |",
            f"| 范围约束 (`constraints`) | `{', '.join(c.constraints) if c.constraints else '无（全市场）'}` |",
        ])
        if c.narrowed_reason:
            lines.append(f"| 收窄理由 | {c.narrowed_reason} |")

        lines.extend([
            "",
            "## 3. 血缘与已知局限（Lineage）",
            "",
            f"- **维护人**：`{l.owner}`",
            f"- **构建脚本**：`{l.build_script or '-'}`（commit: `{l.git_commit or '-'}`）",
        ])
        if l.upstream:
            lines.append("- **上游依赖**：")
            for u in l.upstream:
                uname = u.get("name", "-")
                uver = u.get("version", "")
                uwm = u.get("watermark", "")
                extra_s = " ".join(p for p in [uver, uwm] if p)
                lines.append(f"  - `{uname}`" + (f" ({extra_s})" if extra_s else ""))
        else:
            lines.append("- **上游依赖**：无记录")

        if l.known_limitations:
            lines.append("- **已知局限**：")
            for lim in l.known_limitations:
                lines.append(f"  - {lim}")
        else:
            lines.append("- **已知局限**：无")
        lines.append("")
        return "\n".join(lines)


def _compute_df_state(df: pd.DataFrame) -> tuple[str | None, str | None, int, int, float]:
    if df.empty:
        return None, None, 0, 0, 1.0
    if isinstance(df.index, pd.MultiIndex):
        dates = pd.to_datetime(df.index.get_level_values(0), errors="coerce").dropna()
    else:
        dates = pd.to_datetime(df.index, errors="coerce").dropna()
    if len(dates) > 0:
        dmin = pd.Timestamp(dates.min()).date().isoformat()
        dmax = pd.Timestamp(dates.max()).date().isoformat()
        n_dates = int(pd.Index(dates).nunique())
    else:
        dmin, dmax, n_dates = None, None, len(df.index)
    n_symbols = int(len(df.columns))
    total_cells = int(df.shape[0] * df.shape[1])
    null_rate = float(df.isna().sum().sum() / total_cells) if total_cells > 0 else 0.0
    return dmin, dmax, n_dates, n_symbols, null_rate


def _write_parquet_with_manifest(df: pd.DataFrame, path: Path, manifest_json: str) -> None:
    table = pa.Table.from_pandas(df)
    existing_meta = dict(table.schema.metadata or {})
    existing_meta[PARQUET_MANIFEST_KEY] = manifest_json.encode("utf-8")
    table = table.replace_schema_metadata(existing_meta)
    pq.write_table(table, path, compression="zstd")


def _dir_size_and_files(directory: Path) -> tuple[int, int, list[str]]:
    files = sorted(
        p
        for p in directory.rglob("*")
        if p.is_file()
        and not p.name.startswith(".")
        and p.name not in (MANIFEST_FILENAME, "README.md")
    )
    total_bytes = sum(p.stat().st_size for p in files)
    rel_parts = [str(p.relative_to(directory)) for p in files[:200]]
    return len(files), total_bytes, rel_parts


def _normalize_frame_symbols_wind(df: pd.DataFrame, asset_cat: str = "stock") -> pd.DataFrame:
    out = normalize_columns(df, asset_cat=asset_cat)
    if not isinstance(out.index, pd.MultiIndex):
        try:
            idx = pd.to_datetime(out.index)
            if not idx.is_monotonic_increasing:
                out = out.copy()
                out.index = idx
                out = out.sort_index()
            elif not out.index.equals(idx):
                out = out.copy()
                out.index = idx
        except Exception:
            pass
    return out


def save_pool(
    df: pd.DataFrame,
    *,
    name: str,
    root: str | Path,
    sources: Sequence[str] | None = None,
    region: str = "cn",
    asset_class: str = "eq_stock",
    variant: str = "",
    contract: AssetContract | None = None,
    lineage: AssetLineage | None = None,
    version: str = "v1",
    status: AssetStatus = "stable",
    description: str = "",
    strict_name: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
    allow_overwrite: bool = False,
    single_file: bool = False,
) -> Path:
    """两阶段原子落盘标准化股票池（统一 Wind 代码 + ``_manifest.json`` + ``README.md``）。"""
    validate_asset_name(name, layer="pool", strict=strict_name, forbidden_tokens=forbidden_tokens)
    if df.empty:
        raise ValueError(f"pool DataFrame 为空，拒绝落盘: {name}")

    c = contract or AssetContract(
        code_style="wind",
        adj_mode="n/a",
        missing_policy="explicit_mask",
        dtype=str(df.dtypes.iloc[0]),
    )
    c.validate(layer="pool")
    lin = lineage or AssetLineage()

    norm_df = _normalize_frame_symbols_wind(df, asset_cat="stock")
    if norm_df.columns.duplicated().any():
        raise ValueError(f"pool {name!r} 归一化 Wind 代码后出现重复列，请检查上游 symbol 映射")

    dmin, dmax, n_dates, n_symbols, null_rate = _compute_df_state(norm_df)
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)

    manifest = DataAssetManifest(
        name=name,
        layer="pool",
        version=version,
        status=status,
        sources=list(sources or []),
        region=region,
        asset_class=asset_class,
        variant=variant,
        description=description,
        contract=c,
        state=AssetState(
            date_min=dmin,
            date_max=dmax,
            n_dates=n_dates,
            n_symbols=n_symbols,
            null_rate=null_rate,
        ),
        lineage=lin,
    )

    if single_file:
        target_pq = root_path / f"{name}.parquet"
        if target_pq.exists() and not allow_overwrite:
            raise FileExistsError(
                f"目标 pool 已存在且禁止原地覆盖 (防并发读缓存失效): {target_pq}；请升版本号写入新路径"
            )
        tmp_pq = root_path / f".tmp_{name}_{os.getpid()}.parquet"
        try:
            _write_parquet_with_manifest(norm_df, tmp_pq, manifest.to_json())
            manifest.state.file_count = 1
            manifest.state.total_bytes = tmp_pq.stat().st_size
            manifest.state.partitions = [target_pq.name]
            _write_parquet_with_manifest(norm_df, tmp_pq, manifest.to_json())
            _atomic_write_text(root_path / f"{name}.manifest.json", manifest.to_json())
            _atomic_write_text(root_path / f"{name}.md", manifest.render_readme())
            os.replace(tmp_pq, target_pq)
        except Exception:
            tmp_pq.unlink(missing_ok=True)
            raise
        return target_pq

    target_dir = root_path / name
    if target_dir.exists() and not allow_overwrite:
        raise FileExistsError(
            f"目标 pool 目录已存在且禁止原地覆盖 (防并发读缓存失效): {target_dir}；请升版本号写入新路径"
        )
    tmp_dir = root_path / f".tmp_{name}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    try:
        tmp_dir.mkdir(parents=True, exist_ok=False)
        data_pq = tmp_dir / "data.parquet"
        _write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
        fcount, tbytes, parts = _dir_size_and_files(tmp_dir)
        manifest.state.file_count = fcount
        manifest.state.total_bytes = tbytes
        manifest.state.partitions = parts
        _write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
        _atomic_write_text(tmp_dir / MANIFEST_FILENAME, manifest.to_json())
        _atomic_write_text(tmp_dir / "README.md", manifest.render_readme())
        if target_dir.exists():
            shutil.rmtree(target_dir)
        os.rename(tmp_dir, target_dir)
    except Exception:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return target_dir


def save_feature(
    data: pd.DataFrame | dict[str, np.ndarray],
    *,
    name: str,
    root: str | Path,
    sources: Sequence[str] | None = None,
    region: str = "cn",
    asset_class: str = "eq_stock",
    variant: str = "",
    contract: AssetContract | None = None,
    lineage: AssetLineage | None = None,
    version: str = "v1",
    status: AssetStatus = "stable",
    description: str = "",
    dates: Sequence[Any] | None = None,
    symbols: Sequence[str] | None = None,
    feature_names: Sequence[str] | None = None,
    strict_name: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
    allow_overwrite: bool = False,
) -> Path:
    """两阶段原子落盘特征面板 (DataFrame) 或离线张量包 (dict[str, ndarray])。"""
    validate_asset_name(name, layer="feature", strict=strict_name, forbidden_tokens=forbidden_tokens)
    c = contract or AssetContract(
        code_style="wind",
        adj_mode="backward",
        missing_policy="nan",
        dtype="float32",
    )
    c.validate(layer="feature")
    lin = lineage or AssetLineage()

    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    target_dir = root_path / name
    if target_dir.exists() and not allow_overwrite:
        raise FileExistsError(
            f"目标 feature 目录已存在且禁止原地覆盖 (防并发读缓存失效): {target_dir}；请升版本号写入新路径"
        )

    tmp_dir = root_path / f".tmp_{name}_{os.getpid()}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)

    try:
        tmp_dir.mkdir(parents=True, exist_ok=False)
        extra: dict[str, Any] = {}

        if isinstance(data, pd.DataFrame):
            if data.empty:
                raise ValueError(f"feature DataFrame 为空，拒绝落盘: {name}")
            norm_df = _normalize_frame_symbols_wind(data, asset_cat="stock")
            dmin, dmax, n_dates, n_symbols, null_rate = _compute_df_state(norm_df)
            extra["storage_format"] = "parquet_panel"
            if feature_names:
                extra["feature_names"] = list(feature_names)
            manifest = DataAssetManifest(
                name=name,
                layer="feature",
                version=version,
                status=status,
                sources=list(sources or []),
                region=region,
                asset_class=asset_class,
                variant=variant,
                description=description,
                contract=c,
                state=AssetState(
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
            _write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
            fcount, tbytes, parts = _dir_size_and_files(tmp_dir)
            manifest.state.file_count = fcount
            manifest.state.total_bytes = tbytes
            manifest.state.partitions = parts
            _write_parquet_with_manifest(norm_df, data_pq, manifest.to_json())
        elif isinstance(data, dict):
            if not data:
                raise ValueError(f"feature 张量字典为空，拒绝落盘: {name}")
            norm_dates = (
                [pd.Timestamp(d).date().isoformat() for d in dates] if dates is not None else []
            )
            norm_symbols = (
                [normalize_symbol(str(s), asset_cat="stock") for s in symbols]
                if symbols is not None
                else []
            )
            if norm_dates:
                np.save(tmp_dir / "dates.npy", np.asarray(norm_dates, dtype="U16"))
            if norm_symbols:
                np.save(tmp_dir / "symbols.npy", np.asarray(norm_symbols, dtype="U16"))
            if feature_names is not None:
                _atomic_write_text(
                    tmp_dir / "feature_names.json",
                    json.dumps(list(feature_names), ensure_ascii=False, indent=2) + "\n",
                )
                extra["feature_names"] = list(feature_names)

            total_elems = 0
            nan_elems = 0
            shapes: dict[str, list[int]] = {}
            for key, arr in data.items():
                a = np.ascontiguousarray(arr)
                if a.size == 0:
                    raise ValueError(f"feature 张量 {key!r} 为空，拒绝落盘")
                np.save(tmp_dir / f"{key}.npy", a)
                shapes[key] = list(a.shape)
                if np.issubdtype(a.dtype, np.floating):
                    total_elems += int(a.size)
                    nan_elems += int(np.isnan(a).sum())

            extra["storage_format"] = "numpy_tensor_pack"
            extra["tensor_shapes"] = shapes
            null_rate = float(nan_elems / total_elems) if total_elems > 0 else 0.0
            fcount, tbytes, parts = _dir_size_and_files(tmp_dir)
            manifest = DataAssetManifest(
                name=name,
                layer="feature",
                version=version,
                status=status,
                sources=list(sources or []),
                region=region,
                asset_class=asset_class,
                variant=variant,
                description=description,
                contract=c,
                state=AssetState(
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

        _atomic_write_text(tmp_dir / MANIFEST_FILENAME, manifest.to_json())
        _atomic_write_text(tmp_dir / "README.md", manifest.render_readme())
        if target_dir.exists():
            shutil.rmtree(target_dir)
        os.rename(tmp_dir, target_dir)
    except Exception:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return target_dir


def _infer_taxonomy_from_name(name: str) -> tuple[list[str], str, str]:
    tokens = [t for t in name.split("_") if t]
    sources = [tokens[0]] if tokens else []
    region = tokens[1].lower() if len(tokens) >= 2 and tokens[1].lower() in VALID_REGIONS else "cn"
    low = name.lower()
    asset_class = "eq_stock"
    for cls_name in sorted(VALID_ASSET_CLASSES, key=len, reverse=True):
        if cls_name in low:
            asset_class = cls_name
            break
    else:
        if "_index_" in low or low.endswith("_index"):
            asset_class = "eq_index"
        elif "_fund_" in low:
            asset_class = "fund"
        elif "_cb_" in low:
            asset_class = "fi_cb"
        elif "_bond_" in low:
            asset_class = "fi_bond"
    return sources, region, asset_class


def write_matrix_manifest(
    matrix_dir: str | Path,
    *,
    matrix_name: str,
    matrix_df: pd.DataFrame | None = None,
    md_meta: dict[str, Any] | None = None,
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
    strict_name: bool = False,
    forbidden_tokens: Iterable[str] | None = None,
    write_readme: bool = True,
    extra: dict[str, Any] | None = None,
) -> Path:
    """在 matrix 目录内原子写入 ``_manifest.json``（默认同步渲染目录内 ``README.md``）。"""
    resolved_owner = _resolve_owner(owner)
    mdir = Path(matrix_dir)
    mdir.mkdir(parents=True, exist_ok=True)
    if strict_name:
        validate_asset_name(
            matrix_name,
            layer="matrix",
            strict=True,
            forbidden_tokens=forbidden_tokens,
        )

    meta = md_meta or {}
    inferred_sources, inferred_region, inferred_cls = _infer_taxonomy_from_name(matrix_name)
    resolved_sources = list(sources) if sources is not None else inferred_sources
    resolved_region = region or str(meta.get("region") or inferred_region)
    resolved_cls = asset_class or str(meta.get("asset_class") or inferred_cls)

    if contract is not None:
        resolved_contract = contract
    else:
        adj_raw = str(meta.get("adjusted", "n/a")).lower()
        if "后复权" in adj_raw or "backward" in adj_raw:
            adj_mode = "backward"
        elif "因子" in adj_raw or "factor" in adj_raw:
            adj_mode = "factor"
        elif "不复权" in adj_raw or "名义" in adj_raw or "none" in adj_raw:
            adj_mode = "none"
        else:
            adj_mode = "n/a"

        resolved_contract = AssetContract(
            code_style="wind",
            adj_mode=adj_mode,
            unit=str(meta.get("unit", "n/a")),
            missing_policy="nan",
            dtype=(
                str(matrix_df.dtypes.iloc[0])
                if (matrix_df is not None and not matrix_df.empty)
                else "float64"
            ),
        )
    resolved_contract.validate(layer="matrix")

    if matrix_df is not None and not matrix_df.empty:
        dmin, dmax, n_dates, n_symbols, null_rate = _compute_df_state(matrix_df)
    else:
        dmin, dmax, n_dates, n_symbols, null_rate = None, None, 0, 0, 0.0
        tr = str(meta.get("time_range", ""))
        if " - " in tr:
            parts_tr = [p.strip() for p in tr.split(" - ", 1)]
            dmin, dmax = parts_tr[0] or None, parts_tr[1] or None

    fcount, tbytes, parts = _dir_size_and_files(mdir)

    if lineage is not None:
        resolved_lineage = lineage
    else:
        upstream_list = [{"name": str(u)} for u in (meta.get("upstream_matrices") or [])]
        if meta.get("raw_path"):
            upstream_list.insert(0, {"name": str(meta["raw_path"])})
        resolved_lineage = AssetLineage(
            owner=resolved_owner,
            build_script=str(meta.get("rebuild_hint", "")),
            upstream=upstream_list,
            known_limitations=list(meta.get("known_limitations") or []),
        )

    manifest = DataAssetManifest(
        name=matrix_name,
        layer="matrix",
        version=version,
        status=status,
        sources=resolved_sources,
        region=resolved_region,
        asset_class=resolved_cls,
        variant=variant,
        description=description or str(meta.get("transform_desc", "")),
        contract=resolved_contract,
        state=AssetState(
            date_min=dmin,
            date_max=dmax,
            n_dates=n_dates,
            n_symbols=n_symbols,
            null_rate=null_rate,
            file_count=fcount,
            total_bytes=tbytes,
            partitions=parts,
        ),
        lineage=resolved_lineage,
        extra=dict(extra or {}),
    )
    out_path = mdir / MANIFEST_FILENAME
    _atomic_write_text(out_path, manifest.to_json())
    if write_readme:
        _atomic_write_text(mdir / "README.md", manifest.render_readme())
    return out_path


def append_watermark(
    asset_dir: str | Path,
    *,
    new_date_max: str,
    n_dates: int | None = None,
    n_symbols: int | None = None,
) -> DataAssetManifest:
    """纯时间追加后原子推进 ``_manifest.json`` 水位并同步刷新 ``README.md``。"""
    adir = Path(asset_dir)
    mpath = adir / MANIFEST_FILENAME
    manifest = load_asset_manifest(mpath)
    if manifest.state.date_max and new_date_max < manifest.state.date_max:
        raise ValueError(
            f"新水位 {new_date_max!r} 早于当前水位 {manifest.state.date_max!r}，拒绝倒退"
        )
    manifest.state.date_max = new_date_max
    if n_dates is not None:
        manifest.state.n_dates = int(n_dates)
    if n_symbols is not None:
        manifest.state.n_symbols = int(n_symbols)
    fcount, tbytes, parts = _dir_size_and_files(adir)
    manifest.state.file_count = fcount
    manifest.state.total_bytes = tbytes
    manifest.state.partitions = parts
    manifest.state.updated_at = _now_iso()
    _atomic_write_text(mpath, manifest.to_json())
    if (adir / "README.md").exists():
        _atomic_write_text(adir / "README.md", manifest.render_readme())
    return manifest


def load_asset_manifest(path: str | Path) -> DataAssetManifest:
    """从目录 ``_manifest.json``、边车 ``.manifest.json`` 或 ``.parquet`` Footer 读取 Manifest。"""
    p = Path(path)
    if p.is_dir():
        mp = p / MANIFEST_FILENAME
        if mp.exists():
            return DataAssetManifest.from_dict(json.loads(mp.read_text(encoding="utf-8")))
        raise FileNotFoundError(f"目录缺少 {MANIFEST_FILENAME}: {p}")
    if p.suffix == ".json":
        return DataAssetManifest.from_dict(json.loads(p.read_text(encoding="utf-8")))
    if p.suffix == ".parquet":
        sidecar = p.with_suffix(".manifest.json")
        if sidecar.exists():
            return DataAssetManifest.from_dict(json.loads(sidecar.read_text(encoding="utf-8")))
        schema = pq.read_schema(p)
        meta = schema.metadata or {}
        for key in _READ_PARQUET_MANIFEST_KEYS:
            raw = meta.get(key)
            if raw:
                return DataAssetManifest.from_dict(json.loads(raw.decode("utf-8")))
        raise FileNotFoundError(
            f"parquet 缺少 {PARQUET_MANIFEST_KEY.decode()} 元数据且无边车 manifest: {p}"
        )
    raise FileNotFoundError(f"无法识别的 manifest 路径: {p}")


def scan_asset_manifests(
    root: str | Path,
    *,
    layer: AssetLayer | None = None,
) -> list[tuple[Path, DataAssetManifest]]:
    """只读扫描目录下所有 ``_manifest.json`` 与 ``*.manifest.json``（忽略 ``.tmp_*``）。"""
    r = Path(root)
    if not r.exists():
        return []
    found: list[tuple[Path, DataAssetManifest]] = []
    candidates = sorted(
        list(r.rglob(MANIFEST_FILENAME)) + list(r.rglob("*.manifest.json"))
    )
    for mp in candidates:
        if any(part.startswith(".tmp_") for part in mp.parts):
            continue
        try:
            m = load_asset_manifest(mp)
        except Exception:
            continue
        if layer is not None and m.layer != layer:
            continue
        asset_path = (
            mp.parent
            if mp.name == MANIFEST_FILENAME
            else mp.with_suffix("").with_suffix(".parquet")
        )
        found.append((asset_path, m))
    found.sort(key=lambda item: (item[1].layer, item[1].name, item[1].version))
    return found


def rebuild_asset_catalog(
    root: str | Path,
    *,
    output_json: str | Path | None = None,
    output_md: str | Path | None = None,
) -> list[dict[str, Any]]:
    """只读扫盘投影生成轻量 ``CATALOG.json`` 与 ``CATALOG.md``（随时可重建）。"""
    r = Path(root)
    items = scan_asset_manifests(r)
    records: list[dict[str, Any]] = []
    for asset_path, m in items:
        rel = str(asset_path.relative_to(r)) if asset_path.is_relative_to(r) else str(asset_path)
        records.append({
            "name": m.name,
            "layer": m.layer,
            "sources": m.sources,
            "region": m.region,
            "asset_class": m.asset_class,
            "variant": m.variant,
            "version": m.version,
            "status": m.status,
            "path": rel,
            "code_style": m.contract.code_style,
            "adj_mode": m.contract.adj_mode,
            "date_min": m.state.date_min,
            "date_max": m.state.date_max,
            "n_dates": m.state.n_dates,
            "n_symbols": m.state.n_symbols,
            "null_rate": round(m.state.null_rate, 6),
            "owner": m.lineage.owner,
            "constraints": m.contract.constraints,
            "description": m.description,
        })

    if output_json is not None:
        _atomic_write_text(
            Path(output_json),
            json.dumps(
                {
                    "generated_at": _now_iso(),
                    "root": str(r),
                    "count": len(records),
                    "assets": records,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    if output_md is not None:
        md_lines = [
            f"# Data Asset Catalog (`{r.name}`)",
            "",
            f"> 自动扫盘生成（UTC `{_now_iso()}`），共 `{len(records)}` 项资产；真相以各目录内 `{MANIFEST_FILENAME}` 为准。",
            "",
            "| Layer | Name | Sources | Region/Class | Status | Coverage | Shape (T×N) | Owner |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for rec in records:
            cov = f"{rec['date_min'] or '-'} ~ {rec['date_max'] or '-'}"
            shp = f"{rec['n_dates']}×{rec['n_symbols']}"
            srcs = ",".join(rec["sources"]) or "-"
            rc = f"{rec['region']}/{rec['asset_class']}"
            md_lines.append(
                f"| `{rec['layer']}` | `{rec['name']}` | `{srcs}` | `{rc}` | `{rec['status']}` | "
                f"`{cov}` | `{shp}` | `{rec['owner']}` |"
            )
        md_lines.append("")
        _atomic_write_text(Path(output_md), "\n".join(md_lines))
    return records


def _load_frame_any(
    source: pd.DataFrame | str | Path,
    *,
    adapter: Any | None = None,
    start: str | None = None,
    end: str | None = None,
    code_style: CodeStyle = "wind",
) -> pd.DataFrame:
    if isinstance(source, pd.DataFrame):
        df = source.copy()
    else:
        p = Path(source)
        if p.exists():
            if p.is_dir():
                if store.exists(p):
                    df = store.read_all(p)
                elif (p / "data.parquet").is_file():
                    df = pd.read_parquet(p / "data.parquet")
                else:
                    raise FileNotFoundError(f"目录内无可读 matrix 或 data.parquet: {p}")
            else:
                df = pd.read_parquet(p)
        elif adapter is not None:
            try:
                df = adapter.get_matrix(str(source), start=start, end=end, warn_stale=False)
            except TypeError:
                df = adapter.get_matrix(str(source), start=start, end=end)
        else:
            raise FileNotFoundError(f"无法读取数据表 {source!r}（路径不存在且未提供 MatrixAdapter）")

    if isinstance(df.index, pd.MultiIndex):
        df = df.reset_index(level=0, drop=True).groupby(level=0).last()
    df.index = pd.to_datetime(df.index)
    df = df.sort_index()
    if start is not None:
        df = df.loc[df.index >= pd.Timestamp(start)]
    if end is not None:
        df = df.loc[df.index <= pd.Timestamp(end)]
    df = normalize_columns(df, asset_cat="stock")
    if code_style != "wind":
        df = translate_columns(df, code_style)
    return df


def load_universe_mask(
    pool: pd.DataFrame | str | Path,
    *,
    filters: Iterable[tuple[Any, ...]] | None = None,
    start: str | None = None,
    end: str | None = None,
    adapter: Any | None = None,
    code_style: CodeStyle = "wind",
    min_daily_count: int = 1,
    warn_drop_ratio: float = 0.5,
) -> pd.DataFrame:
    """最佳实践动态交集工具：基础 ``pool`` + 原子 ``matrix`` 过滤条件 -> 布尔可交易域掩码。"""
    base_df = _load_frame_any(pool, adapter=adapter, start=start, end=end, code_style=code_style)
    mask = base_df.fillna(False).astype(bool)
    if mask.empty:
        warnings.warn("load_universe_mask: 基础 pool 切片结果为空", stacklevel=2)
        return mask

    base_mean = float(mask.sum(axis=1).mean())
    for idx, spec in enumerate(filters or []):
        if len(spec) == 2:
            src, op = spec
            threshold = None
        elif len(spec) == 3:
            src, op, threshold = spec
        else:
            raise ValueError(f"filter[{idx}] 格式应为 (source, op[, threshold])，收到: {spec!r}")

        fdf = _load_frame_any(src, adapter=adapter, start=start, end=end, code_style=code_style)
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

        label = str(src) if isinstance(src, (str, Path)) else f"filter[{idx}]"
        if prev_mean > 0 and (prev_mean - curr_mean) / prev_mean > warn_drop_ratio:
            warnings.warn(
                f"load_universe_mask: 过滤项 {label} ({op}) 使日均有效标的从 {prev_mean:.1f} 骤降至 {curr_mean:.1f} "
                f"(降幅 {(prev_mean - curr_mean) / prev_mean:.1%})，请核对日期覆盖、代码风格或布尔方向",
                stacklevel=2,
            )

    daily_counts = mask.sum(axis=1)
    low_days = daily_counts[daily_counts < min_daily_count]
    if len(low_days) > 0:
        warnings.warn(
            f"load_universe_mask: 共 {len(low_days)}/{len(daily_counts)} 个交易日有效标的数 < {min_daily_count} "
            f"(基础池日均 {base_mean:.1f}，首异常日 {low_days.index[0].date()})",
            stacklevel=2,
        )
    return mask
