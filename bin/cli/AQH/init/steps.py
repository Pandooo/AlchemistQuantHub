"""steps — 10 步状态机 (Step dataclass + STEPS 有序注册表 + 各步骤实现)。

纪律:
- 模块级仅标准库 import; yaml 等 venv 依赖只在 venv 步之后执行的函数体内 import
- 路径一律经 ctx.root (workspace.ROOT 只作 run_init 默认值), 保证测试可注入
- check 语义: state.done(name) 且 check(ctx) 通过 → "✓ 已完成" 跳过; check=None → 每次都跑
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from AQH.init import cloud_config, machines, mounts, render, ui
from AQH.init.context import InitContext, InitError


@dataclass
class Step:
    name: str
    title: str
    profiles: tuple
    run: Callable
    check: Optional[Callable] = None   # None → 不缓存, 每次重跑 (verify/done)
    skip: Optional[Callable] = None    # 返回跳过原因字符串 → 本轮视为完成 (标 done)
    needs_cloud: bool = False          # ctx.init_config 缺位时跳过


# ---------------------------------------------------------------- 公共小工具

def _load_workspace_settings(root: Path) -> dict:
    """example < settings 浅合并读取 (ctx.root 版; 仅 venv 后调用, yaml 可用)。"""
    import yaml

    merged: dict = {}
    for fname in ("settings.example.yaml", "settings.yaml"):
        p = root / "config" / fname
        if p.exists():
            cfg = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            for key, val in cfg.items():
                if isinstance(val, dict) and isinstance(merged.get(key), dict):
                    merged[key] = {**merged[key], **val}
                else:
                    merged[key] = val
    return merged


def _require_user(ctx: InitContext) -> str:
    user = str(ctx.answers.get("user") or "").strip()
    if not user:
        raise InitError("缺少研究员标识 user (--user / --answers 文件 user 键)")
    return user


def _mount_values(ctx: InitContext) -> dict:
    return {"data_pool.remote": ctx.pool_remote()}


# ---------------------------------------------------------------- 1. preflight

_TOOL_GUIDE = {
    "git": "xcode-select --install 或 brew install git",
    "uv": "curl -LsSf https://astral.sh/uv/install.sh | sh",
    "rsync": "brew install rsync (macOS/Linux 一般自带)",
}


def _run_preflight(ctx: InitContext) -> None:
    v = sys.version_info
    print(f"  → 引导解释器 python {v.major}.{v.minor}.{v.micro} (venv 步会切换到 .venv 内 3.13)")
    missing = []
    for tool in ("git", "uv", "rsync"):
        if shutil.which(tool):
            ui.ok(f"{tool} 可执行")
        else:
            ui.bad(f"{tool} 缺失 — 安装: {_TOOL_GUIDE[tool]}")
            missing.append(tool)
    if missing:
        raise InitError(f"前置工具缺失: {', '.join(missing)} — 安装后重跑 `python -m AQH init`")


def _check_preflight(ctx: InitContext) -> bool:
    return all(shutil.which(t) for t in ("git", "uv", "rsync"))


# ---------------------------------------------------------------- 2. venv

def _run_venv(ctx: InitContext) -> None:
    venv_py = ctx.venv_py
    # 已有 venv 用 --inexact 不修剪用户加装包 (如 --all-extras 全量安装); 全新则精确同步
    cmd = ["uv", "sync"] if not venv_py.exists() else ["uv", "sync", "--inexact"]
    print(f"  → {' '.join(cmd)} (首次较慢, 耐心等待)")
    r = subprocess.run(cmd, cwd=str(ctx.root))
    if r.returncode != 0:
        raise InitError("uv sync 失败 — 检查网络/依赖后重跑续跑")
    if not venv_py.exists():
        raise InitError(f".venv 未生成: {venv_py}")
    if Path(sys.executable).resolve() != venv_py.resolve():
        # execv 重入 venv 解释器续跑; state 先落盘, 重入后 preflight/venv 由 done+check 自动跳过
        ctx.state.mark_done("preflight")
        ctx.state.mark_done("venv")
        ctx.state.save()
        old = os.environ.get("PYTHONPATH", "")
        # AQH 包在 bin/cli 下 — 兜底旧 venv 无 editable 映射时挂上包所在目录
        os.environ["PYTHONPATH"] = str(ctx.root / "bin" / "cli") + (os.pathsep + old if old else "")
        argv_rest = sys.argv[1:]
        if not argv_rest or argv_rest[0] != "init":
            argv_rest = ["init"] + argv_rest  # 防御: 非常规入口
        print(f"  → 切换解释器 → {venv_py} (execv 重入续跑)")
        sys.stdout.flush()
        os.execv(str(venv_py), [str(venv_py), "-m", "AQH", *argv_rest])
    ui.ok(f".venv 就绪 (当前解释器已在 venv)")


def _check_venv(ctx: InitContext) -> bool:
    venv_py = ctx.venv_py
    if not venv_py.exists():
        return False
    if Path(sys.executable).resolve() != venv_py.resolve():
        return False
    r = subprocess.run([str(venv_py), "-c", "import yaml"], capture_output=True)
    return r.returncode == 0


# ---------------------------------------------------------------- 3. cloud

def _skip_cloud(ctx: InitContext):
    return "--no-cloud (离线模式, settings 走 example 文本替换)" if ctx.flag("no_cloud") else None


def _run_cloud(ctx: InitContext) -> None:
    from AQH import __version__

    cloud_root = ctx.cloud_root()
    if not cloud_root:
        cloud_root = ui.ask(
            "云端配置根 cloud_root (含 aqh/bootstrap/init_config.yaml, 例 /Volumes/AQH-CLOUD)",
            yes=bool(ctx.flag("yes")), required=True, name="cloud_root",
        )
        ctx.answers["cloud_root"] = cloud_root
    cloud_config.validate_cloud_root(cloud_root)
    cfg, digest = cloud_config.fetch_init_config(Path(cloud_root).expanduser(), __version__)
    ctx.init_config = cfg
    ctx.state.answers["cloud_root"] = cloud_root
    ctx.state.fingerprints["init_config"] = digest
    profile = str(
        ctx.flag("profile") or ctx.answers.get("profile")
        or (cfg.get("defaults") or {}).get("profile") or "workstation"
    )
    if profile not in ("workstation", "pool"):
        raise InitError(f"未知 profile: {profile} (可选 workstation / pool)")
    ctx.profile = profile
    ctx.answers["profile"] = profile
    ctx.state.answers["profile"] = profile
    ui.ok(f"init_config 三重门通过 (team={cfg.get('team', '?')}, sha256 {digest[:12]}…)")
    ui.ok(f"profile: {profile}")


def _check_cloud(ctx: InitContext) -> bool:
    """check 通过时顺带恢复 ctx.init_config / ctx.profile (供后续步骤消费)。"""
    from AQH import __version__

    cloud_root = str(ctx.state.answers.get("cloud_root") or "").strip()
    fingerprint = ctx.state.fingerprints.get("init_config") or ""
    if not cloud_root or not fingerprint:
        return False
    try:
        cfg, digest = cloud_config.fetch_init_config(Path(cloud_root).expanduser(), __version__)
    except Exception:
        return False
    if digest != fingerprint:
        return False
    ctx.init_config = cfg
    ctx.answers.setdefault("cloud_root", cloud_root)
    ctx.profile = str(
        ctx.flag("profile") or ctx.state.answers.get("profile")
        or (cfg.get("defaults") or {}).get("profile") or "workstation"
    )
    return True


# ---------------------------------------------------------------- 4. mounts

def _run_mounts(ctx: InitContext) -> None:
    mounts_cfg = (ctx.init_config or {}).get("mounts") or []
    if not mounts_cfg:
        print("  → init_config.mounts 为空, 无需挂载")
        return
    warnings = mounts.apply_mounts(ctx.root, mounts_cfg, _mount_values(ctx))
    ctx.warnings.extend(warnings)


def _check_mounts(ctx: InitContext) -> bool:
    mounts_cfg = (ctx.init_config or {}).get("mounts") or []
    try:
        return mounts.check_mounts(ctx.root, mounts_cfg, _mount_values(ctx))
    except Exception:
        return False


# ---------------------------------------------------------------- 5. settings

def _run_settings(ctx: InitContext) -> None:
    user = _require_user(ctx)
    target = ctx.root / "config" / "settings.yaml"
    example = ctx.root / "config" / "settings.example.yaml"
    if target.exists() and not ctx.flag("force"):
        ui.ok("config/settings.yaml 已存在 — 保留不覆盖 (--force 重渲染)")
        return
    if not example.exists():
        raise InitError(f"缺少 {example} (工作树不完整?)")
    example_text = example.read_text(encoding="utf-8")
    pool_remote = ctx.pool_remote()

    if ctx.flag("no_cloud") or ctx.init_config is None:
        text = render.legacy_render(example_text, user, pool_remote)
        mode = "legacy 文本替换 (--no-cloud)"
    else:
        cloud_root = ctx.cloud_root()
        relpath = (
            (ctx.init_config.get("project_config") or {}).get("path")
            or cloud_config.DEFAULT_PROJECT_CONFIG_RELPATH
        )
        project_cfg, pc_digest = cloud_config.fetch_project_config(Path(cloud_root).expanduser(), relpath)
        ctx.project_config = project_cfg
        ctx.state.fingerprints["project_config"] = pc_digest
        profile_cfg = (ctx.init_config.get("profiles") or {}).get(ctx.profile) or {}
        overlays = [
            project_cfg.get("settings_overlay") or {},
            profile_cfg.get("settings_overlay") or {},
        ]
        if ctx.profile == "pool":
            overlays.append(project_cfg.get("secrets_overlay") or {})  # secrets 仅 pool profile 合并
        answers_overlay: dict = {
            "project": {"user": user},
            "state_db": {"url": str(profile_cfg.get("state_db_url") or "")},
        }
        if pool_remote:
            answers_overlay["data_pool"] = {"remote": pool_remote}
        core_matrix = (ctx.init_config.get("data_pool") or {}).get("core_matrix") or []
        if core_matrix:  # 非空 = 覆盖 example 清单; 空 = 沿用
            answers_overlay.setdefault("data_pool", {})["pull"] = {"core_matrix": list(core_matrix)}
        if profile_cfg.get("data_root"):
            answers_overlay["paths"] = {"data_root": str(profile_cfg["data_root"])}
        text = render.render_settings(example_text, overlays, answers_overlay)
        mode = f"云端渲染 (project_config + profile[{ctx.profile}] + answers 层)"

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    ui.ok(f"config/settings.yaml 已生成 — {mode}")


def _check_settings(ctx: InitContext) -> bool:
    return (ctx.root / "config" / "settings.yaml").exists()


# ---------------------------------------------------------------- 6. workspace

_SKELETON_STATIC = ("agent/skills/mine", "agent/plugins/public", "agent/plugins/private")


def _run_workspace(ctx: InitContext) -> None:
    user = _require_user(ctx)
    root = ctx.root

    local_md = root / "CLAUDE.local.md"
    if local_md.exists():
        print("  → CLAUDE.local.md 已存在, 保留")
    else:
        local_md.write_text(
            f"# CLAUDE.local.md — {user} 的个人 agent 偏好 (不入 git, 不被 upgrade 覆盖)\n\n"
            f"- 研究员: {user}\n"
            f"- 研究主战场: `factor/{user}/` 与 `strategy/{user}/`\n"
            f"- 个人 skill: `agent/skills/mine/`; 个人 plugin: `agent/plugins/private/` (自由区)\n"
            f"- public plugins (`agent/plugins/public/`) 由 aqh plugin install 维护, 勿手改\n",
            encoding="utf-8",
        )
        ui.ok("CLAUDE.local.md")

    for rel in (f"factor/{user}", f"strategy/{user}", f"ops/{user}", *_SKELETON_STATIC, ".data/matrix"):
        p = root / rel
        if p.is_symlink():
            continue  # 已被 mounts 步挂载 (如 .data/matrix), 不重建
        p.mkdir(parents=True, exist_ok=True)
    ops_init = root / "ops" / user / "__init__.py"
    if not ops_init.exists():
        ops_init.write_text(f'"""ops.{user} — 个人算子命名空间 (见 ops/README.md)."""\n', encoding="utf-8")
    ui.ok(f"目录骨架 (factor/{user}/, strategy/{user}/, ops/{user}/, skills/mine/, plugins/{{public,private}}/)")

    sync_script = root / "bin" / "sync_agent_context.py"
    if sync_script.exists():
        runner = ctx.venv_py if ctx.venv_py.exists() else Path(sys.executable)
        r = subprocess.run([str(runner), str(sync_script)], cwd=str(root))
        if r.returncode != 0:
            msg = "agent 上下文注册失败 (bin/sync_agent_context.py) — 稍后可手动重跑, 不中断 init"
            ui.warn(msg)
            ctx.warn(msg)
    else:
        print("  → bin/sync_agent_context.py 不存在 (dist 工作区), 跳过 agent 上下文注册")

    if ctx.flag("no_plugins"):
        print("  → --no-plugins: 跳过 public plugins 安装")
    else:
        print("  → 安装 public plugins (注册表 recommended 集)…")
        from AQH.commands.plugin import _install_recommended_plugins

        _install_recommended_plugins()


def _check_workspace(ctx: InitContext) -> bool:
    user = str(ctx.answers.get("user") or "").strip()
    if not user:
        return False
    dirs = (f"factor/{user}", f"strategy/{user}", f"ops/{user}", *_SKELETON_STATIC)
    return (ctx.root / "CLAUDE.local.md").exists() and all((ctx.root / d).is_dir() for d in dirs)


# ---------------------------------------------------------------- 7. machines

def _skip_machines(ctx: InitContext):
    if ctx.init_config is not None and not (ctx.init_config.get("machines") or {}):
        return "init_config.machines 为空"
    return None


def _run_machines(ctx: InitContext) -> None:
    machines_cfg = (ctx.init_config or {}).get("machines") or {}
    rendered = machines.render_auto_compute(machines_cfg)
    digest = cloud_config.sha256_bytes(rendered.encode("utf-8"))
    target = ctx.root / "config" / "auto_compute.yaml"
    if target.exists():
        current = cloud_config.sha256_bytes(target.read_bytes())
        if current == digest:
            ui.ok("config/auto_compute.yaml 已是最新 (指纹一致)")
            ctx.state.fingerprints["auto_compute"] = digest
        elif ctx.flag("force"):
            target.write_text(rendered, encoding="utf-8")
            ctx.state.fingerprints["auto_compute"] = digest
            ui.ok("config/auto_compute.yaml 已重渲染 (--force)")
        else:
            msg = "config/auto_compute.yaml 已存在且内容不同 — 保留不覆盖 (--force 重渲染)"
            ui.warn(msg)
            ctx.warn(msg)
            ctx.state.fingerprints["auto_compute"] = current  # 尊重现有文件, 后续幂等跳过
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
        ctx.state.fingerprints["auto_compute"] = digest
        ui.ok(f"config/auto_compute.yaml ({len(machines_cfg)} 个平台)")
    if ctx.flag("probe"):
        ctx.warnings.extend(machines.probe_ssh(machines_cfg))


def _check_machines(ctx: InitContext) -> bool:
    target = ctx.root / "config" / "auto_compute.yaml"
    fingerprint = ctx.state.fingerprints.get("auto_compute") or ""
    if not target.exists() or not fingerprint:
        return False
    return cloud_config.sha256_bytes(target.read_bytes()) == fingerprint


# ---------------------------------------------------------------- 8. data

def _run_data(ctx: InitContext) -> None:
    cfg = _load_workspace_settings(ctx.root)
    remote = str((cfg.get("data_pool") or {}).get("remote") or "").strip()
    if not remote:
        msg = "data_pool.remote 为空 — 跳过数据拉取 (数据池配好后跑 bin/aqh data pull --core)"
        print(f"  → {msg}")
        ctx.warn(msg)
        return
    from AQH.commands.data import cmd_data

    ns = argparse.Namespace(action="pull", core=True, matrix=None, standard=False, registry=False, raw=None)
    rc = cmd_data(ns)
    if rc == 0:
        ctx.data_pulled = True
    else:
        msg = "数据拉取存在异常 — 稍后重跑 bin/aqh data pull --core (不阻断 init)"
        ui.warn(msg)
        ctx.warn(msg)


def _check_data(ctx: InitContext) -> bool:
    try:
        cfg = _load_workspace_settings(ctx.root)
    except Exception:
        return False
    names = ((cfg.get("data_pool") or {}).get("pull") or {}).get("core_matrix") or []
    if not names:
        return False
    matrix_dir = ctx.root / ".data" / "matrix"
    return all(
        ((matrix_dir / n).is_dir() and any((matrix_dir / n).glob("*.parquet")))
        or (matrix_dir / f"{n}.parquet").is_file()
        for n in names
    )


# ---------------------------------------------------------------- 9. verify (非门控)

def _run_verify(ctx: InitContext) -> None:
    from AQH.commands.doctor import cmd_doctor

    print("  → doctor 自检 (非门控 — 失败仅记 summary 警告)")
    rc = cmd_doctor(argparse.Namespace())
    if rc != 0:
        ctx.warn("doctor 有未过项 (详见上方输出; 修复后重跑 bin/aqh doctor)")
    if ctx.profile == "workstation" and ctx.data_pulled:
        from AQH.commands.smoke import cmd_smoke

        rc2 = cmd_smoke(argparse.Namespace())
        if rc2 != 0:
            ctx.warn("smoke 未通过 (详见上方输出; 修复后重跑 bin/aqh smoke)")
    else:
        print("  → 跳过 smoke (本次 data 步未实际拉取核心数据)")


# ---------------------------------------------------------------- 10. done

def _run_done(ctx: InitContext) -> None:
    cfg: dict = {}
    try:
        cfg = _load_workspace_settings(ctx.root)
    except Exception:
        pass
    pool_remote = str((cfg.get("data_pool") or {}).get("remote") or "").strip() or "(未配置)"
    db_url = str((cfg.get("state_db") or {}).get("url") or "").strip()
    db_backend = "postgresql" if db_url.startswith("postgresql") else "sqlite fallback (.data/state_index.sqlite)"
    n_mounts = len((ctx.init_config or {}).get("mounts") or [])
    has_machines = (ctx.root / "config" / "auto_compute.yaml").exists()

    print(f"  研究员   : {ctx.answers.get('user', '?')}")
    print(f"  profile  : {ctx.profile}")
    print(f"  数据池   : {pool_remote}")
    print(f"  状态库   : {db_backend}")
    print(f"  挂载     : {f'{n_mounts} 条声明' if n_mounts else '无'}")
    print(f"  云计算   : {'config/auto_compute.yaml 已配置' if has_machines else '未配置'}")
    if ctx.warnings:
        print(f"\n  ⚠ 本次警告 ({len(ctx.warnings)}):")
        for w in ctx.warnings:
            print(f"    - {w}")
    print("\n  下一步:")
    print("    bin/aqh doctor              # 环境自检")
    print("    bin/aqh data pull --core    # 核心 matrix 同步 (数据池配好后)")
    print("    bin/aqh smoke               # 全链路冒烟")
    print("    bin/start.sh claude         # 进入 agent 研究终端")
    ui.ok("初始化完成")


# ---------------------------------------------------------------- 注册表

_ALL = ("workstation", "pool")

STEPS: list = [
    Step("preflight", "前置工具检查 (git / uv / rsync)", _ALL, _run_preflight, _check_preflight),
    Step("venv", "Python 环境 (uv sync + venv 重入)", _ALL, _run_venv, _check_venv),
    Step("cloud", "云端配置发现与三重门校验", _ALL, _run_cloud, _check_cloud, skip=_skip_cloud),
    Step("mounts", "数据池挂载 (.data/<sub> symlink)", ("workstation",), _run_mounts, _check_mounts,
         needs_cloud=True),
    Step("settings", "config/settings.yaml 渲染", _ALL, _run_settings, _check_settings),
    Step("workspace", "工作区骨架 (CLAUDE.local.md / 目录 / plugins)", _ALL, _run_workspace, _check_workspace),
    Step("machines", "云计算机器配置 (config/auto_compute.yaml)", _ALL, _run_machines, _check_machines,
         skip=_skip_machines, needs_cloud=True),
    Step("data", "核心数据拉取 (aqh data pull --core)", ("workstation",), _run_data, _check_data),
    Step("verify", "验证 (doctor + smoke, 非门控)", _ALL, _run_verify, None),
    Step("done", "完成 summary 与下一步指引", _ALL, _run_done, None),
]
