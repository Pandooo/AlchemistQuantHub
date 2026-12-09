"""plugin — 插件市场操作 (list / install / publish) + init 推荐集安装 + Claude 发现面重建。"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from AQH.workspace import DEFAULT_PLUGINS_REPO, ROOT, _bad, _ok, _settings


def _plugins_repo_url() -> str:
    try:
        cfg = _settings()  # init 阶段 venv/yaml 可能未就绪 → fallback 默认
    except Exception:  # noqa: BLE001
        return DEFAULT_PLUGINS_REPO
    return ((cfg.get("team") or {}).get("plugins_repo") or DEFAULT_PLUGINS_REPO)


def _plugins_clone(update: bool = True) -> Path:
    cache = ROOT / ".data" / "_plugins_registry"
    if not cache.exists():
        subprocess.run(["git", "clone", "--quiet", _plugins_repo_url(), str(cache)], check=True)
    elif update:
        # publish 会把 cache 留在 plugin 分支上 — 读注册表前强制回 main 再 pull
        subprocess.run(["git", "-C", str(cache), "checkout", "--quiet", "main"], check=False)
        subprocess.run(["git", "-C", str(cache), "pull", "--quiet", "origin", "main"], check=False)
    return cache


def _plugin_preaudit(plugin_dir: Path) -> list[str]:
    """本地预审 (治理方案 §3.1) — 与管理员审计同口径的最小集。"""
    errors: list[str] = []
    pj = plugin_dir / "plugin.json"
    if not pj.exists():
        errors.append("缺 plugin.json")
        return errors
    try:
        meta = json.loads(pj.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"plugin.json 不是合法 JSON: {e}"]
    for field in ("name", "version", "author", "quant_core_compat", "description"):
        if not meta.get(field):
            errors.append(f"plugin.json 缺必填字段: {field}")
    if not (plugin_dir / "commands").is_dir() and not (plugin_dir / "skills").is_dir():
        errors.append("缺 commands/ 或 skills/ (空插件)")
    # 输入边界: 不直接消费 raw / 不引用他人 research 内部
    for py in plugin_dir.rglob("*.py"):
        text = py.read_text(encoding="utf-8", errors="ignore")
        if ".data/raw" in text:
            errors.append(f"{py.relative_to(plugin_dir)}: 直接引用 .data/raw (输入只能是 matrix/result/standard)")
    return errors


def _install_plugin_from_registry(cache: Path, name: str) -> bool:
    """注册表 → agent/plugins/public/<name> (含校验)。"""
    src = cache / name
    if not src.is_dir():
        _bad(f"注册表中无插件: {name}")
        return False
    dst = ROOT / "agent" / "plugins" / "public" / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", ".DS_Store"))
    return True


def _regen_claude_marketplace() -> int:
    """重建工作区 Agent 发现面。

    优先调用 bin/sync_agent_context.py（主仓库三端统一同步 Claude/Codex/Antigravity，
    保留 common/public/private 全部层级）；分发工作区无该脚本时 fallback 到 public+private 扫描。
    """
    sync_script = ROOT / "bin" / "sync_agent_context.py"
    if sync_script.exists():
        py = ROOT / ".venv" / "bin" / "python3"
        exe = str(py) if py.exists() else "python3"
        r = subprocess.run([exe, str(sync_script)], cwd=str(ROOT), capture_output=True, text=True)
        if r.returncode == 0:
            mp = ROOT / ".claude-plugin" / "marketplace.json"
            if mp.exists():
                try:
                    return len(json.loads(mp.read_text(encoding="utf-8")).get("plugins") or [])
                except json.JSONDecodeError:
                    pass
            return 0

    plugins = []
    for tier in ("public", "private"):
        root = ROOT / "agent" / "plugins" / tier
        if not root.exists():
            continue
        for pdir in sorted(p for p in root.iterdir() if p.is_dir()):
            pj_path = pdir / "plugin.json"
            if not pj_path.exists():
                continue  # private 草稿补齐 plugin.json 后即被发现
            pj = json.loads(pj_path.read_text(encoding="utf-8"))
            plugins.append({
                "name": pj["name"],
                "source": f"./agent/plugins/{tier}/{pdir.name}",
                "description": pj.get("description", ""),
                "version": pj.get("version", ""),
                "tier": tier,
                "research_domain": pj.get("research_domain"),
                "workflow_kind": pj.get("workflow_kind"),
            })
    out = ROOT / ".claude-plugin" / "marketplace.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({
        "name": "aqh-workspace",
        "owner": {"name": "aqh"},
        "metadata": {
            "description": "AQH 研究员工作区 — 已安装 public plugins (aqh plugin install 维护, 勿手编)",
            "pluginRoot": "./agent/plugins/public",
            "pluginRoots": ["./agent/plugins/public", "./agent/plugins/private"],
        },
        "plugins": plugins,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(plugins)


def _install_recommended_plugins() -> None:
    """init 接入: 安装注册表 recommended 集 + 重建 Claude 发现面 (失败不阻塞 init)。"""
    try:
        cache = _plugins_clone()
        mp = json.loads((cache / "marketplace.json").read_text(encoding="utf-8"))
        rec = [p["name"] for p in mp.get("plugins", []) if p.get("recommended")]
        if not rec:
            print("  → 注册表无 recommended 插件, 跳过")
            return
        for name in rec:
            if _install_plugin_from_registry(cache, name):
                _ok(f"plugin: {name}")
        n = _regen_claude_marketplace()
        _ok(f"Claude 发现面: .claude-plugin/marketplace.json ({n} 个插件)")
    except Exception as exc:  # noqa: BLE001
        print(f"  → 插件安装跳过 ({str(exc)[:80]}); 稍后可 bin/aqh plugin install <name>")


def cmd_plugin(args: argparse.Namespace) -> int:
    if args.action == "list":
        cache = _plugins_clone()
        mp = cache / "marketplace.json"
        if not mp.exists():
            print("(注册表为空)")
            return 0
        data = json.loads(mp.read_text(encoding="utf-8"))
        for p in data.get("plugins", []):
            print(f"  {p.get('name')}@{p.get('version', '?')}  — {p.get('description', '')[:60]}")
        return 0

    if args.action == "install":
        if not args.target:
            print("用法: aqh plugin install <name>")
            return 1
        cache = _plugins_clone()
        if not _install_plugin_from_registry(cache, args.target):
            return 1
        n = _regen_claude_marketplace()
        _ok(f"已安装 → agent/plugins/public/{args.target} (Claude 发现面 {n} 个插件)")
        return 0

    if args.action == "publish":
        if not args.target:
            print("用法: aqh plugin publish <plugin_dir>")
            return 1
        plugin_dir = Path(args.target).resolve()
        if not plugin_dir.is_dir():
            print(f"✗ 目录不存在: {plugin_dir}")
            return 1
        print(f"📦 aqh plugin publish {plugin_dir.name}")
        errors = _plugin_preaudit(plugin_dir)
        if errors:
            print("❌ 本地预审未过:")
            for e in errors:
                _bad(e)
            return 1
        _ok("本地预审通过 (plugin.json / 结构 / 输入边界)")

        meta = json.loads((plugin_dir / "plugin.json").read_text(encoding="utf-8"))
        name, version = meta["name"], meta["version"]
        branch = f"plugin/{name}@{version}"
        cache = _plugins_clone()
        subprocess.run(["git", "-C", str(cache), "checkout", "-B", branch, "origin/main"],
                       check=True, capture_output=True)
        dst = cache / name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(plugin_dir, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", ".DS_Store"))
        subprocess.run(["git", "-C", str(cache), "add", name], check=True)
        r = subprocess.run(["git", "-C", str(cache), "commit", "-m", f"plugin: {name}@{version} ({meta['author']})"],
                           capture_output=True, text=True)
        if r.returncode != 0 and "nothing to commit" in (r.stdout + r.stderr):
            print("  → 与注册表已有内容一致, 无需提交")
            return 0
        subprocess.run(["git", "-C", str(cache), "push", "-u", "origin", branch, "--force"], check=True)
        _ok(f"已推分支 {branch}")

        if shutil.which("gh"):
            r = subprocess.run(
                ["gh", "pr", "create", "--repo", _plugins_repo_url().split(":")[-1].removesuffix(".git"),
                 "--base", "main", "--head", branch,
                 "--title", f"plugin: {name}@{version}",
                 "--body", f"作者: {meta['author']}\nquant_core 兼容: {meta['quant_core_compat']}\n\n{meta['description']}\n\n本地预审已通过 (plugin.json / 结构 / 输入边界)。"],
                cwd=str(cache), capture_output=True, text=True,
            )
            if r.returncode == 0:
                _ok(f"PR 已创建: {r.stdout.strip()}")
            else:
                print(f"  → PR 创建失败 ({r.stderr.strip()[:120]}), 请手动开 PR: 分支 {branch}")
        else:
            print(f"  → 未装 gh, 请手动开 PR: 分支 {branch}")
        return 0

    print("用法: aqh plugin {list|install <name>|publish <dir>}")
    return 1
