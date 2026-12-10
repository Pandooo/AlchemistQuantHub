"""Feature Skill 资产 Manifest、命名/数值硬门与扫盘投影工具（自包含，零外部依赖）。"""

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
    for env_key in ("FEATURE_OWNER", "MATRIX_OWNER", "USER"):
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


def validate_feature_name(
    name: str,
    *,
    strict: bool = True,
    forbidden_tokens: Iterable[str] | None = None,
) -> list[str]:
    """校验特征集命名 3 条硬底线：字符安全 / 禁研究轮次号 / 指数采用 Wind {code}。"""
    issues: list[str] = []
    extra = {str(t).strip().lower() for t in (forbidden_tokens or ()) if str(t).strip()}

    if not name or not isinstance(name, str) or not name.strip():
        issues.append("特征集名称不能为空")
    else:
        clean = name.strip()
        if "/" in clean or "\\" in clean or any(ch.isspace() for ch in clean):
            issues.append(f"特征集名禁止包含路径分隔符或空白字符: {name!r}")

        low_tokens = [t.lower() for t in re.split(r"[_\-.]+", clean) if t]
        for tok in low_tokens:
            if _ROUND_TOKEN_RE.match(tok):
                issues.append(f"特征集命名严禁包含研究轮次号 {tok!r}: {name!r}")
            if tok in extra:
                issues.append(f"特征集命名包含禁用标识 {tok!r}: {name!r}")
            if tok in _FORBIDDEN_INDEX_ALIASES:
                suggested = _FORBIDDEN_INDEX_ALIASES[tok]
                issues.append(
                    f"特征集命名涉及指数时禁止非标别名 {tok!r}，请采用 Wind 代码结构 {suggested!r}: {name!r}"
                )

        if not issues and len(clean) > MAX_RECOMMENDED_NAME_LEN:
            warnings.warn(
                f"特征集名 {clean!r} 长度为 {len(clean)} (> {MAX_RECOMMENDED_NAME_LEN})，"
                "建议保持短名，将多源与收窄细节写入 _manifest.json",
                stacklevel=2,
            )

    if strict and issues:
        raise ValueError("特征集命名不合规:\n- " + "\n- ".join(issues))
    return issues


@dataclass
class FeatureContract:
    """特征集可机检硬规约（禁前复权、禁预填 0、收窄必写理由）。"""

    code_style: CodeStyle = "wind"
    calendar: str = "CN_SSE"
    tz: str = "Asia/Shanghai"
    bar_anchor: str = "close"
    adj_mode: str = "backward"  # none | backward | factor | n/a（严禁 forward）
    unit: str = "n/a"
    missing_policy: str = "nan"  # nan | explicit_mask | n/a（严禁 zero_fill）
    dtype: str = "float32"
    constraints: list[str] = field(default_factory=list)
    narrowed_reason: str = ""

    def validate(self) -> None:
        if self.code_style not in ("wind", "ricequant", "secucode"):
            raise ValueError(f"不支持的 code_style={self.code_style!r}")
        if self.adj_mode.lower() in ("forward", "qfq", "前复权"):
            raise ValueError(
                "严禁在共享特征层落盘前复权价格派生 (adj_mode='forward')；请用后复权或名义价+复权因子"
            )
        if self.missing_policy.lower() in ("zero_fill", "fill0", "0"):
            raise ValueError(
                "严禁在特征层预填 0 掩盖缺失值 (missing_policy='zero_fill')；缺失须保持 NaN 或显式掩码"
            )
        if self.constraints and not self.narrowed_reason.strip():
            raise ValueError(
                "特征集默认遵循全市场全历史最大化适用原则；若收窄范围 (constraints 非空)，"
                "必须在 narrowed_reason 中写明客观例外理由（如截面强依赖或体量限制）"
            )


@dataclass
class FeatureState:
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
class FeatureLineage:
    owner: str = field(default_factory=resolve_owner)
    build_script: str = ""
    git_commit: str = field(default_factory=detect_git_commit)
    upstream: list[dict[str, str]] = field(default_factory=list)
    known_limitations: list[str] = field(default_factory=list)


@dataclass
class FeatureManifest:
    """特征集唯一同位机器事实源（格式与 matrix/pool 跨层完全兼容）。"""

    name: str
    layer: str = "feature"
    version: str = "v1"
    status: AssetStatus = "stable"
    sources: list[str] = field(default_factory=list)
    region: str = "cn"
    asset_class: str = "eq_stock"
    variant: str = ""
    deprecated_reason: str = ""
    replaced_by: str = ""
    description: str = ""
    contract: FeatureContract = field(default_factory=FeatureContract)
    state: FeatureState = field(default_factory=FeatureState)
    lineage: FeatureLineage = field(default_factory=FeatureLineage)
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
    def from_dict(cls, data: dict[str, Any]) -> FeatureManifest:
        ident = data.get("identity", {})
        return cls(
            name=ident["name"],
            layer=ident.get("layer", "feature"),
            version=ident.get("version", "v1"),
            status=ident.get("status", "stable"),
            sources=list(ident.get("sources") or []),
            region=ident.get("region", "cn"),
            asset_class=ident.get("asset_class", "eq_stock"),
            variant=ident.get("variant", ""),
            deprecated_reason=ident.get("deprecated_reason", ""),
            replaced_by=ident.get("replaced_by", ""),
            description=ident.get("description", ""),
            contract=FeatureContract(**data.get("contract", {})),
            state=FeatureState(**data.get("state", {})),
            lineage=FeatureLineage(**data.get("lineage", {})),
            extra=data.get("extra", {}),
            schema_version=data.get("schema_version", MANIFEST_SCHEMA_VERSION),
        )

    def render_readme(self) -> str:
        c, s, l = self.contract, self.state, self.lineage
        fmt = self.extra.get("storage_format", "-")
        fnames = self.extra.get("feature_names") or []
        shapes = self.extra.get("tensor_shapes") or {}
        lines = [
            f"# {self.name} (Feature)",
            "",
            f"> 本文档由 `{MANIFEST_FILENAME}` 自动渲染（唯一机器事实源，请勿手工修改）。",
            "",
        ]
        if self.description:
            lines.extend([self.description, ""])
        lines.extend([
            "## 1. 身份与形态",
            "",
            "| 字段 | 值 |",
            "|---|---|",
            f"| 存储形态 | `{fmt}` |",
            f"| 数据源 (`sources`) | `{', '.join(self.sources) if self.sources else '-'}` |",
            f"| 地区 / 资产分类 / 变种 | `{self.region}` / `{self.asset_class}` / `{self.variant or '-'}` |",
            f"| 版本 / 状态 | `{self.version}` / `{self.status}` |",
            f"| 时间覆盖（水位） | `{s.date_min or '-'} ~ {s.date_max or '-'}` |",
            f"| 日期数 × 标的数 | `{s.n_dates} × {s.n_symbols}` |",
            f"| 特征数 / 张量形状 | `{len(fnames) if fnames else '-'}` / `{shapes if shapes else '-'}` |",
            f"| 缺失率 | `{s.null_rate:.4%}` |",
            f"| 体积 / 文件数 | `{s.total_bytes:,} bytes` / `{s.file_count}` |",
            f"| 最后更新 (UTC) | `{s.updated_at}` |",
            "",
            "## 2. 规约与血缘",
            "",
            f"- **代码风格 / 复权 / 缺失策略**: `{c.code_style}` / `{c.adj_mode}` / `{c.missing_policy}`",
            f"- **日历 / 时区 / 锚点**: `{c.calendar}` / `{c.tz}` / `{c.bar_anchor}`",
            f"- **范围约束**: `{', '.join(c.constraints) if c.constraints else '全市场全历史（推荐消费时叠加 pool）'}`",
        ])
        if c.narrowed_reason:
            lines.append(f"- **收窄理由**: {c.narrowed_reason}")
        lines.extend([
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


def load_feature_manifest(path: str | Path) -> FeatureManifest:
    p = Path(path)
    if p.is_dir():
        mp = p / MANIFEST_FILENAME
        if mp.is_file():
            return FeatureManifest.from_dict(json.loads(mp.read_text(encoding="utf-8")))
        raise FileNotFoundError(f"feature 目录缺少 {MANIFEST_FILENAME}: {p}")
    if p.suffix == ".json":
        return FeatureManifest.from_dict(json.loads(p.read_text(encoding="utf-8")))
    if p.suffix == ".parquet":
        meta = pq.read_schema(p).metadata or {}
        for key in _READ_PARQUET_MANIFEST_KEYS:
            if key in meta:
                return FeatureManifest.from_dict(json.loads(meta[key].decode("utf-8")))
        raise FileNotFoundError(f"parquet 缺少 manifest 元数据: {p}")
    raise FileNotFoundError(f"无法识别的 feature manifest 路径: {p}")


def append_watermark(
    feature_dir: str | Path,
    *,
    new_date_max: str,
    n_dates: int | None = None,
    n_symbols: int | None = None,
) -> FeatureManifest:
    adir = Path(feature_dir)
    mpath = adir / MANIFEST_FILENAME
    manifest = load_feature_manifest(mpath)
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


def scan_feature_manifests(root: str | Path) -> list[tuple[Path, FeatureManifest]]:
    r = Path(root)
    if not r.exists():
        return []
    found: list[tuple[Path, FeatureManifest]] = []
    for mp in sorted(r.rglob(MANIFEST_FILENAME)):
        if any(part.startswith(".tmp_") for part in mp.parts):
            continue
        try:
            m = load_feature_manifest(mp)
        except Exception:
            continue
        if m.layer != "feature":
            continue
        found.append((mp.parent, m))
    found.sort(key=lambda item: (item[1].name, item[1].version))
    return found


def rebuild_feature_catalog(
    root: str | Path,
    *,
    output_json: str | Path | None = None,
    output_md: str | Path | None = None,
) -> list[dict[str, Any]]:
    r = Path(root)
    records: list[dict[str, Any]] = []
    for asset_path, m in scan_feature_manifests(r):
        rel = str(asset_path.relative_to(r)) if asset_path.is_relative_to(r) else str(asset_path)
        records.append({
            "name": m.name,
            "layer": m.layer,
            "storage_format": m.extra.get("storage_format", "-"),
            "sources": m.sources,
            "region": m.region,
            "asset_class": m.asset_class,
            "variant": m.variant,
            "version": m.version,
            "status": m.status,
            "path": rel,
            "adj_mode": m.contract.adj_mode,
            "date_min": m.state.date_min,
            "date_max": m.state.date_max,
            "n_dates": m.state.n_dates,
            "n_symbols": m.state.n_symbols,
            "n_features": len(m.extra.get("feature_names") or []),
            "null_rate": round(m.state.null_rate, 6),
            "constraints": m.contract.constraints,
            "owner": m.lineage.owner,
            "description": m.description,
        })

    if output_json is not None:
        atomic_write_text(
            Path(output_json),
            json.dumps(
                {"generated_at": now_iso(), "root": str(r), "count": len(records), "features": records},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
        )
    if output_md is not None:
        lines = [
            f"# Feature Catalog (`{r.name}`)",
            "",
            f"> 自动扫盘生成（UTC `{now_iso()}`），共 `{len(records)}` 个特征集。",
            "",
            "| Name | Format | Sources | Coverage | Shape (T×N) | Features | Null Rate | Owner |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for rec in records:
            cov_s = f"{rec['date_min'] or '-'} ~ {rec['date_max'] or '-'}"
            shp = f"{rec['n_dates']}×{rec['n_symbols']}"
            srcs = ",".join(rec["sources"]) or "-"
            lines.append(
                f"| `{rec['name']}` | `{rec['storage_format']}` | `{srcs}` | `{cov_s}` | "
                f"`{shp}` | `{rec['n_features']}` | `{rec['null_rate']:.2%}` | `{rec['owner']}` |"
            )
        lines.append("")
        atomic_write_text(Path(output_md), "\n".join(lines))
    return records
