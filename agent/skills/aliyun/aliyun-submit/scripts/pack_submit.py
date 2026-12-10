#!/usr/bin/env python3
"""aliyun-submit 人工交付打包与离线预检脚本（对齐 /lakebase/public/docs/SUBMISSION_SPEC.md）。

支持两类交付：
  1. 研究代码类 (factors / strategies / models):
     - 打包 SPEC.md、code/ (standalone 检查 + 禁私人路径/凭据)、requirements.lock、evidence/
  2. 共享标准数据类 (features / matrix / pools):
     - 强制同时打包 已建成数据成品 (data/) + 可复现构建脚本 (code/) + 元数据 .md + SPEC/说明

自动计算全量普通文件字节数与 SHA-256，生成 `aqh-manual-review/v1` MANIFEST.json，
做体积/文件数/凭据/软链离线预检，并输出人工交付申请文本与远端 validate_submission.py 校验命令。

用法示例：
  python3 scripts/pack_submit.py \
    --category factors --name my_factor --version v1 \
    --code factor/my_factor/exploration/factor.py \
    --spec factor/my_factor/SPEC.md \
    --data-start 2020-01-01 --data-end 2026-12-03 --as-of 2026-12-03 \
    --out-root /tmp/submit_staging
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import platform
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

def _resolve_workspace_root() -> Path:
    for env_key in ("AQH_WORKSPACE_ROOT", "AQH_PROJECT_ROOT"):
        val = (os.environ.get(env_key) or "").strip()
        if val:
            return Path(val).expanduser().resolve()
    here = Path(__file__).resolve().parent
    for base in (Path.cwd().resolve(), here):
        for cand in (base, *base.parents):
            if (cand / "config" / "settings.yaml").is_file() or (cand / ".git").exists():
                return cand
    return Path.cwd().resolve()


ROOT = _resolve_workspace_root()
CATEGORIES = ("factors", "strategies", "models", "features", "matrix", "pools")
SHARED_DATA_CATEGORIES = {"features", "matrix", "pools"}
_USER_PLACEHOLDERS = {"", "<user>", "<用户名>", "<本人cpu用户名>"}


def _default_author() -> str:
    """Resolve default submit author from env, config/settings.yaml#project.user, or OS user."""
    for env_key in ("AQH__PROJECT__USER", "AQH_USER"):
        val = (os.environ.get(env_key) or "").strip()
        if val and val.lower() not in _USER_PLACEHOLDERS:
            return val
    try:
        import yaml  # type: ignore[import-not-found]
        for cfg_name in ("settings.yaml", "settings.example.yaml"):
            cfg_path = ROOT / "config" / cfg_name
            if not cfg_path.is_file():
                continue
            cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
            val = str(((cfg.get("project") or {}).get("user") or "")).strip()
            if val and val.lower() not in _USER_PLACEHOLDERS:
                return val
    except Exception:
        pass
    try:
        return getpass.getuser()
    except Exception:
        return ""

MAX_FILES = 10_000
MAX_SINGLE_BYTES = 1024 ** 3          # 1 GiB
MAX_TOTAL_BYTES = 10 * (1024 ** 3)    # 10 GiB

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("secret_assign", re.compile(r"(?i)\b(?:password|passwd|api_key|secret_key|access_key|token)\s*[:=]\s*['\"][^'\"$\s]{6,}['\"]")),
)
_PRIVATE_PATH_RE = re.compile(r"(?:/Users/[^/\s'\"]+|/Volumes/[^/\s'\"]+|/lakebase/(?!public\b)[a-zA-Z0-9_-]+/)")
_RESEARCH_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+(?:factor|strategy)\.[A-Za-z0-9_]+", re.MULTILINE)
_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_VERSION_RE = re.compile(r"^v\d+(?:\.\d+)*$")
_SKIP_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_entry(src: Path, dst_dir: Path) -> list[Path]:
    copied: list[Path] = []
    dst_dir.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        raise ValueError(f"交付包禁止包含软链: {src}")
    if src.is_file():
        dst = dst_dir / src.name
        shutil.copy2(src, dst)
        copied.append(dst)
        return copied
    if src.is_dir():
        target = dst_dir / src.name
        for p in sorted(src.rglob("*")):
            if any(part in _SKIP_NAMES for part in p.parts):
                continue
            if p.is_symlink():
                raise ValueError(f"交付包禁止包含软链: {p}")
            if p.is_file():
                rel = p.relative_to(src)
                out = target / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, out)
                copied.append(out)
        return copied
    raise FileNotFoundError(f"路径不存在: {src}")


def _scan_text_file(path: Path, rel: str, *, check_research_import: bool) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    if path.suffix.lower() not in {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".sh", ".toml", ".sql", ".lock"}:
        return errors, warnings
    text = path.read_text(encoding="utf-8", errors="ignore")
    for label, pat in _SECRET_PATTERNS:
        if pat.search(text):
            errors.append(f"疑似包含明文凭据 ({label}): {rel}")
    if _PRIVATE_PATH_RE.search(text):
        warnings.append(f"疑似包含本机或私人绝对路径: {rel}")
    if check_research_import and path.suffix.lower() == ".py" and _RESEARCH_IMPORT_RE.search(text):
        errors.append(f"违反 P5 standalone 铁律（存在 research 内部 import）: {rel}")
    return errors, warnings


def build_submission_bundle(
    *,
    category: str,
    name: str,
    version: str,
    author: str,
    description: str,
    code_paths: list[Path],
    data_paths: list[Path],
    spec_path: Path | None,
    evidence_paths: list[Path],
    requirements_path: Path | None,
    dependencies: list[dict[str, str]],
    data_start: str,
    data_end: str,
    as_of: str,
    entrypoint: list[str],
    out_root: Path,
    strict_private_paths: bool = False,
) -> dict[str, Any]:
    if category not in CATEGORIES:
        raise ValueError(f"非法 category={category!r}，允许 {CATEGORIES}")
    if not _NAME_RE.match(name):
        raise ValueError(f"非法 name={name!r}，仅允许字母、数字、下划线、连字符")
    if not _VERSION_RE.match(version):
        raise ValueError(f"非法 version={version!r}，须形如 v1 / v2")
    if not code_paths:
        raise ValueError("必须至少提供一个 --code（共享标准数据须提供构建脚本）")
    if category in SHARED_DATA_CATEGORIES and not data_paths:
        raise ValueError(f"共享标准数据 ({category}) 必须同时提供 --data（成品）与 --code（构建脚本）")

    bundle_dir = out_root / category / name / version
    if bundle_dir.exists():
        raise FileExistsError(f"版本目录已存在（禁止覆盖已交付版本，请升版本号）: {bundle_dir}")

    try:
        bundle_dir.mkdir(parents=True, exist_ok=False)
        for cp in code_paths:
            _copy_entry(cp, bundle_dir / "code")
        for dp in data_paths:
            _copy_entry(dp, bundle_dir / "data")
        if spec_path is not None:
            if not spec_path.is_file():
                raise FileNotFoundError(f"SPEC 文件不存在: {spec_path}")
            shutil.copy2(spec_path, bundle_dir / "SPEC.md")
        else:
            (bundle_dir / "SPEC.md").write_text(
                f"# {name} ({category} / {version})\n\n- 作者: `{author}`\n- 描述: {description}\n"
                f"- 区间: `{data_start}` .. `{data_end}` (as_of=`{as_of}`)\n",
                encoding="utf-8",
            )

        if requirements_path is not None and requirements_path.is_file():
            shutil.copy2(requirements_path, bundle_dir / "requirements.lock")
        else:
            (bundle_dir / "requirements.lock").write_text(
                f"# Generated minimal lock snapshot by pack_submit.py\n# python=={platform.python_version()}\n",
                encoding="utf-8",
            )

        ev_rels: list[str] = []
        if evidence_paths:
            for ep in evidence_paths:
                for copied in _copy_entry(ep, bundle_dir / "evidence"):
                    ev_rels.append(copied.relative_to(bundle_dir).as_posix())
        else:
            ev_file = bundle_dir / "evidence" / "acceptance.json"
            ev_file.parent.mkdir(parents=True, exist_ok=True)
            ev_file.write_text(
                json.dumps(
                    {
                        "name": name,
                        "category": category,
                        "version": version,
                        "data_range": {"start": data_start, "end": data_end, "as_of": as_of},
                        "note": "pack_submit.py 离线预检生成，请按需补充真实回测/验收指标",
                    },
                    ensure_ascii=False,
                    indent=2,
                ) + "\n",
                encoding="utf-8",
            )
            ev_rels.append("evidence/acceptance.json")

        # 扫描并计算全量文件 SHA-256
        files_meta: list[dict[str, Any]] = []
        errors: list[str] = []
        warnings: list[str] = []
        total_bytes = 0
        check_standalone = category in {"factors", "strategies"}

        for f in sorted(bundle_dir.rglob("*")):
            if f.is_symlink():
                errors.append(f"检测到禁止的软链: {f.relative_to(bundle_dir).as_posix()}")
                continue
            if not f.is_file():
                continue
            rel = f.relative_to(bundle_dir).as_posix()
            if rel == "MANIFEST.json":
                continue
            size = f.stat().st_size
            total_bytes += size
            if size > MAX_SINGLE_BYTES:
                errors.append(f"单文件超过 1 GiB 上限 ({size} bytes): {rel}")
            e, w = _scan_text_file(f, rel, check_research_import=check_standalone)
            errors.extend(e)
            warnings.extend(w)
            files_meta.append({"path": rel, "size": size, "sha256": _sha256_file(f)})

        if len(files_meta) > MAX_FILES:
            errors.append(f"文件总数 {len(files_meta)} 超过 {MAX_FILES} 上限")
        if total_bytes > MAX_TOTAL_BYTES:
            errors.append(f"总体积 {total_bytes} bytes 超过 10 GiB 上限")
        if strict_private_paths and warnings:
            errors.extend(warnings)

        if errors:
            raise ValueError("离线预检未通过:\n  - " + "\n  - ".join(errors))

        manifest = {
            "schema_version": "aqh-manual-review/v1",
            "author": author,
            "category": category,
            "name": name,
            "version": version,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "description": description,
            "dependencies": dependencies,
            "data_range": {"start": data_start, "end": data_end, "as_of": as_of},
            "environment": {"python": platform.python_version(), "requirements": "requirements.lock"},
            "entrypoint": entrypoint or ["python", f"code/{code_paths[0].name}"],
            "evidence": ev_rels,
            "files": files_meta,
        }
        manifest_path = bundle_dir / "MANIFEST.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        manifest_sha = _sha256_file(manifest_path)

        cloud_dir = f"/lakebase/{author}/submit/{category}/{name}/{version}"
        notice = (
            "AQH 人工交付申请（未自动登记）\n"
            f"作者/本人CPU账号：{author}\n"
            f"类别、名称、版本：{category} / {name} / {version}\n"
            f"版本目录：{cloud_dir}\n"
            f"MANIFEST SHA-256：{manifest_sha}\n"
            f"依赖版本、业务区间、as-of：{data_start}..{data_end} (as_of={as_of})\n"
            f"验收证据与运行预算：{', '.join(ev_rels)}（共 {len(files_meta)} 文件，{total_bytes} bytes）\n"
            "请求：请授权审核此版本；未授权执行、发布或重建历史"
        )
        return {
            "status": "PACKED_AND_PRECHECK_PASS",
            "bundle_dir": str(bundle_dir),
            "cloud_target_dir": cloud_dir,
            "manifest_sha256": manifest_sha,
            "file_count": len(files_meta),
            "total_bytes": total_bytes,
            "warnings": warnings,
            "remote_validate_cmd": (
                f"/lakebase/public/envs/cpu-python/bin/python3.13 "
                f"/lakebase/public/docs/validate_submission.py {cloud_dir}"
            ),
            "notice_text": notice,
        }
    except Exception:
        if bundle_dir.exists():
            shutil.rmtree(bundle_dir)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="aliyun-submit 人工交付打包与离线预检工具")
    parser.add_argument("--category", required=True, choices=CATEGORIES)
    parser.add_argument("--name", required=True)
    parser.add_argument("--version", default="v1")
    parser.add_argument("--author", default=_default_author(), help="作者/本人 CPU 账号（默认读取 AQH__PROJECT__USER / config/settings.yaml#project.user）")
    parser.add_argument("--description", default="AQH 定版人工交付包")
    parser.add_argument("--code", action="append", default=[], help="代码文件或目录（共享数据时传构建脚本）")
    parser.add_argument("--data", action="append", default=[], help="共享标准数据成品文件或目录（features/matrix/pools 必填）")
    parser.add_argument("--spec", default="", help="SPEC.md 路径")
    parser.add_argument("--evidence", action="append", default=[], help="验收证据文件或目录")
    parser.add_argument("--requirements", default="", help="requirements.lock 路径")
    parser.add_argument("--dep", action="append", default=[], help="依赖声明 id:version:availability（可重复）")
    parser.add_argument("--data-start", required=True)
    parser.add_argument("--data-end", required=True)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--entrypoint", nargs="*", default=[])
    parser.add_argument("--out-root", required=True, help="本地 staging 或远端 /lakebase/<user>/submit 根目录")
    parser.add_argument("--strict-private-paths", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    deps = []
    for raw in args.dep:
        parts = raw.split(":", 2)
        deps.append({
            "id": parts[0],
            "version": parts[1] if len(parts) > 1 else "unspecified",
            "availability": parts[2] if len(parts) > 2 else "PIT checked",
        })

    result = build_submission_bundle(
        category=args.category,
        name=args.name,
        version=args.version,
        author=args.author,
        description=args.description,
        code_paths=[Path(p) for p in args.code],
        data_paths=[Path(p) for p in args.data],
        spec_path=Path(args.spec) if args.spec else None,
        evidence_paths=[Path(p) for p in args.evidence],
        requirements_path=Path(args.requirements) if args.requirements else None,
        dependencies=deps,
        data_start=args.data_start,
        data_end=args.data_end,
        as_of=args.as_of,
        entrypoint=list(args.entrypoint),
        out_root=Path(args.out_root),
        strict_private_paths=args.strict_private_paths,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] {result['status']}: {result['bundle_dir']}")
        print(f"  MANIFEST SHA-256: {result['manifest_sha256']} ({result['file_count']} files, {result['total_bytes']} bytes)")
        for w in result["warnings"]:
            print(f"  WARN: {w}")
        print("\n远端官方校验命令:")
        print(" ", result["remote_validate_cmd"])
        print("\n人工交付申请文本:")
        print(result["notice_text"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
