"""bump_version — 写 quant_core/version/current.yaml + compatibility.yaml.

依据 ../SKILL.md §3.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None  # type: ignore


def read_version(repo_root: Path) -> str:
    path = repo_root / "quant_core" / "version" / "current.yaml"
    if not path.exists():
        return "?"
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("core_version:"):
            return line.split(":", 1)[1].strip().strip('"').strip("'")
    return "?"


def parse_version(v: str) -> tuple[int, int, int, str | None, int]:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)([ab])?(\d+)?$", v)
    if not m:
        raise ValueError(f"无法解析版本号: {v}")
    return (
        int(m.group(1)),
        int(m.group(2)),
        int(m.group(3)),
        m.group(4),
        int(m.group(5)) if m.group(5) else 0,
    )


def format_version(major: int, minor: int, patch: int, pre: str | None, pre_num: int) -> str:
    out = f"{major}.{minor}.{patch}"
    if pre:
        out += f"{pre}{pre_num}"
    return out


def compute_next(current: str, bump: str, status: str | None) -> str:
    major, minor, patch, pre, pre_num = parse_version(current)

    if bump == "major":
        major, minor, patch, pre_num = major + 1, 0, 0, 0
    elif bump == "minor":
        minor, patch, pre_num = minor + 1, 0, 0
    elif bump == "patch":
        if pre is not None:
            pre_num += 1
        else:
            patch += 1

    new_pre = pre
    if status == "alpha":
        new_pre = "a"
    elif status == "beta":
        new_pre = "b"
    elif status == "stable":
        new_pre = None

    if new_pre is not None and pre is None:
        pre_num = 0  # 进入 pre release 从 0 开始

    return format_version(major, minor, patch, new_pre, pre_num)


def _update_current_yaml(repo_root: Path, new_version: str, status: str | None) -> Path:
    path = repo_root / "quant_core" / "version" / "current.yaml"
    today = date.today().isoformat()
    if yaml is not None and path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        data["core_version"] = new_version
        data["released_at"] = today
        if status:
            data["status"] = status
        data.pop("_proposed", None)
        path.write_text(
            "# quant_core 当前版本\n" + yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
    else:
        # 简单文本写
        lines = [
            "# quant_core 当前版本",
            f'core_version: "{new_version}"',
            f'released_at: "{today}"',
        ]
        if status:
            lines.append(f'status: "{status}"')
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _append_compatibility(repo_root: Path, new_version: str) -> Path:
    path = repo_root / "quant_core" / "version" / "compatibility.yaml"
    if not path.exists() or yaml is None:
        return path  # 跳过 — 文件需手动创建/yaml 不可用
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data["core_version"] = new_version
    compatible = data.setdefault("compatible", {})
    if new_version not in compatible:
        # 默认: 沿用上一版本的兼容声明
        if compatible:
            last_key = list(compatible.keys())[-1]
            compatible[new_version] = dict(compatible[last_key])
        else:
            compatible[new_version] = {"factor": [new_version], "strategy": [new_version]}
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def run(repo_root: Path, bump: str | None, status: str | None, dry_run: bool = False) -> int:
    if bump is None:
        print("[ERROR] --bump 必填 (major/minor/patch)")
        return 2
    current = read_version(repo_root)
    if current == "?":
        print("[ERROR] 读取当前版本失败")
        return 2
    try:
        new_version = compute_next(current, bump, status)
    except ValueError as exc:
        print(f"[ERROR] {exc}")
        return 2

    print(f"[INFO] {current} → {new_version} (bump={bump}, status={status})")
    if dry_run:
        print("[dry-run] 不实写")
        return 0

    cur_path = _update_current_yaml(repo_root, new_version, status)
    print(f"[OK] 写: {cur_path}")
    compat_path = _append_compatibility(repo_root, new_version)
    if compat_path.exists():
        print(f"[OK] 写: {compat_path}")
    return 0
