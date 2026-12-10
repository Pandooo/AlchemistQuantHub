"""Pool Skill 资产 Manifest、命名守卫与扫盘投影工具（自包含，零外部依赖）。"""

from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
import warnings
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

import pyarrow as pa
import pyarrow.parquet as pq

from .symbols import CodeStyle

UTC = timezone.utc

MANIFEST_SCHEMA_VERSION = "matrix-asset-manifest/v1"
MANIFEST_FILENAME = "_manifest.json"
PARQUET_MANIFEST_KEY = b"matrix_manifest"
_READ_PARQUET_MANIFEST_KEYS = (b"matrix_manifest",)

AssetStatus = Literal["experimental", "stable", "deprecated"]
MAX_RECOMMENDED_NAME_LEN = 64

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
_ROUND_TOKEN_RE = re.compile(r"^r\d+$", re.IGNORECASE)


def resolve_owner(owner: str | None = None) -> str:
    if owner and owner.strip():
        return owner.strip()
    for env_key in ("POOL_OWNER", "MATRIX_OWNER", "USER"):
        val = os.environ.get(env_key, "").strip()
        if val:
            return val
    try:
        return getpass.getuser() or "unknown"
    except Exception:
        return "unknown"


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def detect_git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        ).strip()
    except Exception:
        return ""


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    try:
        with tmp.open("w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def validate_pool_name(
    name: str,
    *,
    strict: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
) -> list[str]:
    """校验股票池命名 3 条硬底线：字符安全 / 禁研究轮次号 / 指数采用 Wind {code}。"""
    issues: list[str] = []
    extra = {str(t).strip().lower() for t in (forbidden_tokens or ()) if str(t).strip()}

    if not name or not isinstance(name, str) or not name.strip():
        issues.append("股票池名称不能为空")
    else:
        clean = name.strip()
        if "/" in clean or "\\" in clean or any(ch.isspace() for ch in clean):
            issues.append(f"股票池名禁止包含路径分隔符或空白字符: {name!r}")

        low_tokens = [t.lower() for t in re.split(r"[_\-.]+", clean) if t]
        for tok in low_tokens:
            if _ROUND_TOKEN_RE.match(tok):
                issues.append(f"股票池命名严禁包含研究轮次号 {tok!r}: {name!r}")
            if tok in extra:
                issues.append(f"股票池命名包含禁用标识 {tok!r}: {name!r}")
            if tok in _FORBIDDEN_INDEX_ALIASES:
                suggested = _FORBIDDEN_INDEX_ALIASES[tok]
                issues.append(
                    f"指数股票池禁止使用非标别名 {tok!r}，请采用 Wind 代码结构 {suggested!r}: {name!r}"
                )

        if not issues and len(clean) > MAX_RECOMMENDED_NAME_LEN:
            warnings.warn(
                f"股票池名 {clean!r} 长度为 {len(clean)} (> {MAX_RECOMMENDED_NAME_LEN})，"
                "建议保持短名，将详细过滤规则写入 _manifest.json",
                stacklevel=2,
            )

    if strict and issues:
        raise ValueError("股票池命名不合规:\n- " + "\n- ".join(issues))
    return issues


@dataclass
class PoolContract:
    code_style: CodeStyle = "wind"
    calendar: str = "CN_SSE"
    tz: str = "Asia/Shanghai"
    bar_anchor: str = "close"
    adj_mode: str = "n/a"
    unit: str = "bool"
    missing_policy: str = "explicit_mask"
    dtype: str = "bool"
    constraints: list[str] = field(default_factory=list)
    narrowed_reason: str = ""

    def validate(self) -> None:
        if self.code_style not in ("wind", "ricequant", "secucode"):
            raise ValueError(f"不支持的 code_style={self.code_style!r}")


@dataclass
class PoolState:
    date_min: str | None = None
    date_max: str | None = None
    n_dates: int = 0
    n_symbols: int = 0
    null_rate: float = 0.0
    file_count: int = 0
    total_bytes: int = 0
    partitions: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=now_iso)


@dataclass
class PoolLineage:
    owner: str = field(default_factory=resolve_owner)
    build_script: str = ""
    git_commit: str = field(default_factory=detect_git_commit)
    upstream: list[dict[str, str]] = field(default_factory=list)
    known_limitations: list[str] = field(default_factory=list)


@dataclass
class PoolManifest:
    """股票池唯一同位机器事实源（格式与 matrix/feature 跨层完全兼容）。"""

    name: str
    layer: str = "pool"
    version: str = "v1"
    status: AssetStatus = "stable"
    sources: list[str] = field(default_factory=list)
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    deprecated_reason: str = ""
    replaced_by: str = ""
    description: str = ""
    contract: PoolContract = field(default_factory=PoolContract)
    state: PoolState = field(default_factory=PoolState)
    lineage: PoolLineage = field(default_factory=PoolLineage)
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
    def from_dict(cls, data: dict[str, Any]) -> PoolManifest:
        ident = data.get("identity", {})
        return cls(
            name=ident["name"],
            layer=ident.get("layer", "pool"),
            version=ident.get("version", "v1"),
            status=ident.get("status", "stable"),
            sources=list(ident.get("sources") or []),
            region=ident.get("region", "cn"),
            asset_class=ident.get("asset_class", "eq_stock"),
            variant=ident.get("variant", ""),
            deprecated_reason=ident.get("deprecated_reason", ""),
            replaced_by=ident.get("replaced_by", ""),
            description=ident.get("description", ""),
            contract=PoolContract(**data.get("contract", {})),
            state=PoolState(**data.get("state", {})),
            lineage=PoolLineage(**data.get("lineage", {})),
            extra=data.get("extra", {}),
            schema_version=data.get("schema_version", MANIFEST_SCHEMA_VERSION),
        )

    def render_readme(self) -> str:
        c, s, l = self.contract, self.state, self.lineage
        cov_stats = self.extra.get("daily_members") or {}
        lines = [
            f"# {self.name} (Pool)",
            "",
            f"> 本文档由 `{MANIFEST_FILENAME}` 自动渲染（唯一机器事实源，请勿手工修改）。",
            "",
        ]
        if self.description:
            lines.extend([self.description, ""])
        lines.extend([
            "## 1. 身份与覆盖统计",
            "",
            "| 字段 | 值 |",
            "|---|---|",
            f"| 资产层 | `{self.layer}` |",
            f"| 数据源 (`sources`) | `{', '.join(self.sources) if self.sources else '-'}` |",
            f"| 地区 / 资产分类 | `{self.region}` / `{self.asset_class}` |",
            f"| 版本 / 状态 | `{self.version}` / `{self.status}` |",
            f"| 时间覆盖（水位） | `{s.date_min or '-'} ~ {s.date_max or '-'}` |",
            f"| 交易日数 × 标的全集 | `{s.n_dates} × {s.n_symbols}` |",
            f"| 日均 / 最小 / 最大成分数 | `{cov_stats.get('mean', '-')} / {cov_stats.get('min', '-')} / {cov_stats.get('max', '-')}` |",
            f"| 体积 / 文件数 | `{s.total_bytes:,} bytes` / `{s.file_count}` |",
            f"| 最后更新 (UTC) | `{s.updated_at}` |",
            "",
            "## 2. 规约与约束",
            "",
            f"- **代码风格**: `{c.code_style}`（物理层统一 Wind 格式）",
            f"- **范围约束 (`constraints`)**: `{', '.join(c.constraints) if c.constraints else '基础成分/全市场'}`",
            f"- **维护人 / 脚本**: `{l.owner}` / `{l.build_script or '-'}`（commit: `{l.git_commit or '-'}`）",
            "",
        ])
        return "\n".join(lines)


def write_parquet_with_manifest(df: Any, path: Path, manifest_json: str) -> None:
    table = pa.Table.from_pandas(df)
    meta = dict(table.schema.metadata or {})
    meta[PARQUET_MANIFEST_KEY] = manifest_json.encode("utf-8")
    table = table.replace_schema_metadata(meta)
    pq.write_table(table, path, compression="zstd")


def dir_size_and_files(directory: Path) -> tuple[int, int, list[str]]:
    files = sorted(
        p
        for p in directory.rglob("*")
        if p.is_file()
        and not p.name.startswith(".")
        and p.name not in (MANIFEST_FILENAME, "README.md")
    )
    return len(files), sum(p.stat().st_size for p in files), [str(p.relative_to(directory)) for p in files[:200]]


def load_pool_manifest(path: str | Path) -> PoolManifest:
    p = Path(path)
    if p.is_dir():
        mp = p / MANIFEST_FILENAME
        if mp.is_file():
            return PoolManifest.from_dict(json.loads(mp.read_text(encoding="utf-8")))
        raise FileNotFoundError(f"pool 目录缺少 {MANIFEST_FILENAME}: {p}")
    if p.suffix == ".json":
        return PoolManifest.from_dict(json.loads(p.read_text(encoding="utf-8")))
    if p.suffix == ".parquet":
        sidecar = p.with_suffix(".manifest.json")
        if sidecar.is_file():
            return PoolManifest.from_dict(json.loads(sidecar.read_text(encoding="utf-8")))
        meta = pq.read_schema(p).metadata or {}
        for key in _READ_PARQUET_MANIFEST_KEYS:
            if key in meta:
                return PoolManifest.from_dict(json.loads(meta[key].decode("utf-8")))
        raise FileNotFoundError(f"parquet 缺少 manifest 元数据: {p}")
    raise FileNotFoundError(f"无法识别的 pool manifest 路径: {p}")


def append_watermark(
    pool_dir: str | Path,
    *,
    new_date_max: str,
    n_dates: int | None = None,
    n_symbols: int | None = None,
) -> PoolManifest:
    adir = Path(pool_dir)
    mpath = adir / MANIFEST_FILENAME
    manifest = load_pool_manifest(mpath)
    if manifest.state.date_max and new_date_max < manifest.state.date_max:
        raise ValueError(f"新水位 {new_date_max!r} 早于当前水位 {manifest.state.date_max!r}，拒绝倒退")
    manifest.state.date_max = new_date_max
    if n_dates is not None:
        manifest.state.n_dates = int(n_dates)
    if n_symbols is not None:
        manifest.state.n_symbols = int(n_symbols)
    fcount, tbytes, parts = dir_size_and_files(adir)
    manifest.state.file_count = fcount
    manifest.state.total_bytes = tbytes
    manifest.state.partitions = parts
    manifest.state.updated_at = now_iso()
    atomic_write_text(mpath, manifest.to_json())
    if (adir / "README.md").exists():
        atomic_write_text(adir / "README.md", manifest.render_readme())
    return manifest


def scan_pool_manifests(root: str | Path) -> list[tuple[Path, PoolManifest]]:
    r = Path(root)
    if not r.exists():
        return []
    found: list[tuple[Path, PoolManifest]] = []
    candidates = sorted(list(r.rglob(MANIFEST_FILENAME)) + list(r.rglob("*.manifest.json")))
    for mp in candidates:
        if any(part.startswith(".tmp_") for part in mp.parts):
            continue
        try:
            m = load_pool_manifest(mp)
        except Exception:
            continue
        if m.layer != "pool":
            continue
        asset_path = mp.parent if mp.name == MANIFEST_FILENAME else mp.with_suffix("").with_suffix(".parquet")
        found.append((asset_path, m))
    found.sort(key=lambda item: (item[1].name, item[1].version))
    return found


def rebuild_pool_catalog(
    root: str | Path,
    *,
    output_json: str | Path | None = None,
    output_md: str | Path | None = None,
) -> list[dict[str, Any]]:
    r = Path(root)
    records: list[dict[str, Any]] = []
    for asset_path, m in scan_pool_manifests(r):
        rel = str(asset_path.relative_to(r)) if asset_path.is_relative_to(r) else str(asset_path)
        cov = m.extra.get("daily_members") or {}
        records.append({
            "name": m.name,
            "layer": m.layer,
            "sources": m.sources,
            "region": m.region,
            "asset_class": m.asset_class,
            "version": m.version,
            "status": m.status,
            "path": rel,
            "date_min": m.state.date_min,
            "date_max": m.state.date_max,
            "n_dates": m.state.n_dates,
            "n_symbols": m.state.n_symbols,
            "daily_mean_members": cov.get("mean"),
            "constraints": m.contract.constraints,
            "owner": m.lineage.owner,
            "description": m.description,
        })

    if output_json is not None:
        atomic_write_text(
            Path(output_json),
            json.dumps(
                {"generated_at": now_iso(), "root": str(r), "count": len(records), "pools": records},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    if output_md is not None:
        lines = [
            f"# Pool Catalog (`{r.name}`)",
            "",
            f"> 自动扫盘生成（UTC `{now_iso()}`），共 `{len(records)}` 个股票池。",
            "",
            "| Name | Sources | Coverage | Shape (T×N) | Daily Mean | Owner |",
            "|---|---|---|---|---|---|",
        ]
        for rec in records:
            cov_s = f"{rec['date_min'] or '-'} ~ {rec['date_max'] or '-'}"
            shp = f"{rec['n_dates']}×{rec['n_symbols']}"
            srcs = ",".join(rec["sources"]) or "-"
            mean_m = rec["daily_mean_members"] if rec["daily_mean_members"] is not None else "-"
            lines.append(f"| `{rec['name']}` | `{srcs}` | `{cov_s}` | `{shp}` | `{mean_m}` | `{rec['owner']}` |")
        lines.append("")
        atomic_write_text(Path(output_md), "\n".join(lines))
    return records
