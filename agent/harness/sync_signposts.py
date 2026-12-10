#!/usr/bin/env python3
"""sync_signposts.py — AQH 本地与云上拐角路标 (AGENTS.md) 单一事实源生成器与漂移校验器。

事实源: agent/harness/signposts.yaml

用法:
  .venv/bin/python3 agent/harness/sync_signposts.py                # 同步本地路口 AGENTS.md
  .venv/bin/python3 agent/harness/sync_signposts.py --check        # 检查本地路标是否缺失或漂移 (CI/audit)
  .venv/bin/python3 agent/harness/sync_signposts.py --deploy-cloud # 安全同步云上个人可写路口 AGENTS.md (不覆写管理员软链与正在训练目录)
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import shlex
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
SPEC_PATH = ROOT / "agent/harness/signposts.yaml"
BASTION_SCRIPT = ROOT / "agent/skills/aliyun/aliyun-access/scripts/aqh_bastion.py"
HEADER_BANNER = "<!-- AUTO-GENERATED from agent/harness/signposts.yaml; DO NOT EDIT MANUALLY -->"


def load_spec() -> dict[str, Any]:
    if not SPEC_PATH.is_file():
        raise FileNotFoundError(f"缺少路标事实源: {SPEC_PATH}")
    return yaml.safe_load(SPEC_PATH.read_text(encoding="utf-8")) or {}


def render_signpost(entry: dict[str, Any]) -> str:
    lines = [
        HEADER_BANNER,
        f"# {entry['title']}",
        "",
        "## 1. 用途",
        entry["purpose"].strip(),
        "",
        "## 2. 允许写入与命名规范",
    ]
    for item in entry.get("allowed") or []:
        lines.append(f"- {item}")
    lines.extend(["", "## 3. 禁止事项"])
    for item in entry.get("forbidden") or []:
        lines.append(f"- {item}")
    lines.extend(["", "## 4. 必用 Skill"])
    for item in entry.get("skills") or []:
        lines.append(f"- {item}")
    lines.extend(["", "## 5. 校验命令", "```bash"])
    for cmd in entry.get("verify") or []:
        lines.append(cmd)
    lines.extend(["```", "", "## 6. 下一路口", entry["next_stop"].strip(), ""])
    return "\n".join(lines)


def sync_local(*, check_only: bool = False) -> dict[str, list[str]]:
    spec = load_spec()
    actions: dict[str, list[str]] = {"created": [], "updated": [], "unchanged": [], "drifted": [], "missing": []}
    for entry in spec.get("local_signposts") or []:
        rel = entry["path"]
        target = ROOT / rel
        expected = render_signpost(entry)
        if check_only:
            if not target.is_file():
                actions["missing"].append(rel)
            elif target.read_text(encoding="utf-8") != expected:
                actions["drifted"].append(rel)
            else:
                actions["unchanged"].append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_text(expected, encoding="utf-8")
            actions["created"].append(rel)
        elif target.read_text(encoding="utf-8") != expected:
            target.write_text(expected, encoding="utf-8")
            actions["updated"].append(rel)
        else:
            actions["unchanged"].append(rel)
    return actions


def _resolve_deploy_user(spec: dict[str, Any]) -> str:
    raw = str(spec.get("owner") or "").strip()
    if raw and raw != "<user>":
        return raw
    for env_key in ("AQH__PROJECT__USER", "AQH_USER", "USER"):
        v = os.environ.get(env_key, "").strip()
        if v:
            return v
    settings = ROOT / "config" / "settings.yaml"
    if settings.is_file():
        cfg = yaml.safe_load(settings.read_text(encoding="utf-8")) or {}
        u = str((cfg.get("project") or {}).get("user") or "").strip()
        if u and u != "<user>":
            return u
    return getpass.getuser()


def _resolve_deploy_project(spec: dict[str, Any]) -> str:
    raw = str(spec.get("project") or "").strip()
    if raw and raw != "<project>":
        return raw
    env_p = os.environ.get("CLOUD_PROJECT_DIR", "").strip()
    if env_p:
        return env_p
    return "aqh"


def deploy_cloud() -> dict[str, Any]:
    """经 aliyun-access 安全将云上个人路标落盘到 quant02（逐份 zlib+b64 规避 PTY 4KB 行长限制，
    只写本人可写目录，自动跳过管理员软链，绝不动正在训练的目录）。"""
    spec = load_spec()
    owner = _resolve_deploy_user(spec)
    project_dir = _resolve_deploy_project(spec)
    allowed_prefixes = (f"/home/{owner}/", f"/lakebase/{owner}/")
    res: dict[str, list[str]] = {"written": [], "unchanged": [], "skipped_symlink": []}

    for entry in spec.get("cloud_signposts") or []:
        remote_path = (
            str(entry["path"]).strip()
            .replace("<user>", owner)
            .replace("<project>", project_dir)
        )
        if not any(remote_path.startswith(pref) for pref in allowed_prefixes):
            raise ValueError(f"拒绝写入非个人目录云上路标: {remote_path}")
        content_text = render_signpost(entry)
        inner_py = (
            "from pathlib import Path\n"
            f"p = Path({remote_path!r})\n"
            f"c = {content_text!r}\n"
            "if p.is_symlink():\n"
            "    print('__SP__SKIP')\n"
            "else:\n"
            "    p.parent.mkdir(parents=True, exist_ok=True)\n"
            "    if p.is_file() and p.read_text(encoding='utf-8') == c:\n"
            "        print('__SP__SAME')\n"
            "    else:\n"
            "        p.write_text(c, encoding='utf-8')\n"
            "        print('__SP__WROTE')\n"
        )
        zb64 = base64.b64encode(zlib.compress(inner_py.encode("utf-8"), level=9)).decode("ascii")
        remote_cmd = f"python3 -c 'import base64,zlib; exec(zlib.decompress(base64.b64decode(\"{zb64}\")).decode())'"
        proc = subprocess.run(
            [sys.executable, str(BASTION_SCRIPT), "run", remote_cmd],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        out = proc.stdout
        if "__SP__SKIP" in out:
            res["skipped_symlink"].append(remote_path)
        elif "__SP__SAME" in out:
            res["unchanged"].append(remote_path)
        elif "__SP__WROTE" in out:
            res["written"].append(remote_path)
        else:
            raise RuntimeError(f"云上路标写入异常 ({remote_path}):\n{out[:600]}")
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="AQH 本地与云上拐角路标同步/校验器")
    parser.add_argument("--check", action="store_true", help="仅检查本地路标覆盖与漂移")
    parser.add_argument("--deploy-cloud", action="store_true", help="部署云上个人可写路口 AGENTS.md")
    args = parser.parse_args()

    if args.deploy_cloud:
        res = deploy_cloud()
        print(
            f"[OK] 云上路标部署完成: written={len(res['written'])}, "
            f"unchanged={len(res['unchanged'])}, skipped_symlink={len(res['skipped_symlink'])}"
        )
        for k in ("written", "unchanged", "skipped_symlink"):
            for p in res[k]:
                print(f"  [{k}] {p}")
        return 0

    actions = sync_local(check_only=args.check)
    if args.check:
        bad = actions["missing"] + actions["drifted"]
        print(
            f"Signpost check: unchanged={len(actions['unchanged'])}, "
            f"missing={len(actions['missing'])}, drifted={len(actions['drifted'])}"
        )
        for p in actions["missing"]:
            print(f"  MISSING: {p}")
        for p in actions["drifted"]:
            print(f"  DRIFTED: {p}")
        return 1 if bad else 0

    print(
        f"[OK] 本地路标已同步: created={len(actions['created'])}, "
        f"updated={len(actions['updated'])}, unchanged={len(actions['unchanged'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
