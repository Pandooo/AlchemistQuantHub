#!/usr/bin/env python3
"""把 aqh-obsidian MCP server 幂等注册进 qoder / claude / codex 三侧配置.

用法: .venv/bin/python3 agent/mcp/register.py [--dry-run]

- ~/.qoder/mcp.json            → mcpServers.aqh-obsidian
- ~/.claude.json               → projects[<项目key>].mcpServers.aqh-obsidian (保留已有 data-obsidian)
- ~/.codex/config.toml         → [mcp_servers.aqh-obsidian]
- .claude/settings.local.json  → permissions.allow 放行 mcp__aqh-obsidian__*
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PYTHON = PROJECT_ROOT / ".venv" / "bin" / "python3"
SERVER = PROJECT_ROOT / "agent" / "mcp" / "obsidian_data" / "server.py"
NAME = "aqh-obsidian"

ENTRY = {
    "command": str(PYTHON),
    "args": [str(SERVER)],
    "env": {"HF_HUB_OFFLINE": "1"},
}

QODER_MCP = Path.home() / ".qoder" / "mcp.json"
CLAUDE_JSON = Path.home() / ".claude.json"
CODEX_TOML = Path.home() / ".codex" / "config.toml"
CLAUDE_LOCAL = PROJECT_ROOT / ".claude" / "settings.local.json"


def _write_json(path: Path, data: dict, dry: bool) -> bool:
    new_text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    old_text = path.read_text(encoding="utf-8") if path.exists() else ""
    if old_text == new_text:
        return False
    if not dry:
        path.write_text(new_text, encoding="utf-8")
    return True


def register_qoder(dry: bool) -> str:
    data = {"mcpServers": {}}
    if QODER_MCP.exists():
        data = json.loads(QODER_MCP.read_text(encoding="utf-8"))
    data.setdefault("mcpServers", {})[NAME] = dict(ENTRY)
    changed = _write_json(QODER_MCP, data, dry)
    return f"qoder {QODER_MCP}: {'写入' if changed else '已是最新'}"


def _claude_project_key(projects: dict) -> str:
    """projects 里本仓库可能有多个 key (symlink 前后路径) — 优先已有 mcpServers 的活跃 key."""
    resolved = PROJECT_ROOT.resolve()
    matches = []
    for key in projects:
        if "/.claude/worktrees/" in key:
            continue
        try:
            if Path(key).resolve() == resolved:
                matches.append(key)
        except OSError:
            continue
    if not matches:
        return str(PROJECT_ROOT)
    with_servers = [k for k in matches if projects[k].get("mcpServers")]
    return with_servers[0] if with_servers else sorted(matches, key=len)[0]


def register_claude(dry: bool) -> str:
    data = json.loads(CLAUDE_JSON.read_text(encoding="utf-8")) if CLAUDE_JSON.exists() else {}
    projects = data.setdefault("projects", {})
    key = _claude_project_key(projects)
    proj = projects.setdefault(key, {})
    proj.setdefault("mcpServers", {})[NAME] = dict(ENTRY)
    changed = _write_json(CLAUDE_JSON, data, dry)
    return f"claude {CLAUDE_JSON} [project={key}]: {'写入' if changed else '已是最新'}"


_TOML_BLOCK_RE = re.compile(
    rf"\[mcp_servers\.{re.escape(NAME)}\][^\[]*(\[mcp_servers\.{re.escape(NAME)}\.env\][^\[]*)?",
    re.MULTILINE,
)


def register_codex(dry: bool) -> str:
    text = CODEX_TOML.read_text(encoding="utf-8") if CODEX_TOML.exists() else ""
    block = (
        f"\n[mcp_servers.{NAME}]\n"
        f'command = {json.dumps(str(PYTHON))}\n'
        f"args = [{json.dumps(str(SERVER))}]\n\n"
        f"[mcp_servers.{NAME}.env]\n"
        'HF_HUB_OFFLINE = "1"\n'
    )
    new_text, n = _TOML_BLOCK_RE.subn(block.strip() + "\n", text)
    if n == 0:
        new_text = text.rstrip("\n") + "\n" + block
    changed = new_text != text
    if changed and not dry:
        CODEX_TOML.write_text(new_text, encoding="utf-8")
    return f"codex {CODEX_TOML}: {'写入' if changed else '已是最新'}"


def allow_claude_permission(dry: bool) -> str:
    data = json.loads(CLAUDE_LOCAL.read_text(encoding="utf-8")) if CLAUDE_LOCAL.exists() else {}
    allow = data.setdefault("permissions", {}).setdefault("allow", [])
    rule = f"mcp__{NAME}__*"
    if rule not in allow:
        allow.append(rule)
    changed = _write_json(CLAUDE_LOCAL, data, dry)
    return f"claude 权限 {CLAUDE_LOCAL}: {'写入' if changed else '已是最新'}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if not PYTHON.exists():
        raise SystemExit(f"缺少 {PYTHON} — 先建 .venv")
    for fn in (register_qoder, register_claude, register_codex, allow_claude_permission):
        print(fn(args.dry_run))
    print("(dry-run)" if args.dry_run else "完成 — Qoder/Codex/Claude 需重启会话加载")


if __name__ == "__main__":
    main()
