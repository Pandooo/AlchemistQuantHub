"""
AutoDL 云GPU同步工具 — 通过 SSH 部署代码、执行因子/策略、回收结果。

用法:
    # 部署代码到远端
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py deploy \
        --target abcm_alpha_beta_comining

    # 数据对齐（增量同步差异 matrix）
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py data-align \
        --target abcm_alpha_beta_comining [--dry-run]

    # 同步数据（rsync 全量）
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py data \
        --target abcm_alpha_beta_comining

    # 远程执行
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py run \
        --target abcm_alpha_beta_comining

    # 回收结果
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py collect \
        --target abcm_alpha_beta_comining

    # 全流程
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py full \
        --target abcm_alpha_beta_comining

    # SSH 信息
    .venv/bin/python3 agent/skills/compute/autodl/scripts/sync.py status \
        --ssh "ssh -p 12345 root@host.com"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import shlex
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
REMOTE_BASE = "/root/autodl-tmp/aqh"
REMOTE_FS_BASE = "/root/autodl-fs/aqh"
REMOTE_NAS_DIR = "/root/autodl-nas"
WAIT_FOR_RUN_INTERVAL_SECONDS_DEFAULT = 60

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.compute.config import (  # noqa: E402
    AUTO_COMPUTE_CONFIG,
    get_platform_config,
    save_platform_config,
)


# ── SSH 连接 & 平台配置 ─────────────────────────────────────────────────


@dataclass
class SSHConfig:
    host: str
    port: int = 22
    user: str = "root"
    password: str | None = None

    @property
    def ssh_cmd(self) -> str:
        return f"ssh -p {self.port} {self.user}@{self.host}"

    @property
    def rsync_ssh(self) -> str:
        return f"ssh -p {self.port}"

    @property
    def remote_prefix(self) -> str:
        return f"{self.user}@{self.host}"


@dataclass
class AutoDLConfig:
    ssh: SSHConfig
    remote_base: str = REMOTE_BASE
    fs_base: str = REMOTE_FS_BASE
    remote_name: str = "default"


def parse_ssh_string(ssh_str: str) -> SSHConfig:
    port = 22
    port_match = re.search(r'-p\s+(\d+)', ssh_str)
    if port_match:
        port = int(port_match.group(1))
    user_host_match = re.search(r'(\w+)@([\w\.\-]+)', ssh_str)
    if user_host_match:
        return SSHConfig(host=user_host_match.group(2), port=port,
                         user=user_host_match.group(1))

    cleaned = re.sub(r'^\s*ssh\s+', '', ssh_str.strip())
    cleaned = re.sub(r'-p\s+\d+', '', cleaned).strip()
    parts = [p for p in cleaned.split() if not p.startswith("-")]
    if not parts:
        print(f"[ERROR] 无法解析 SSH 命令: {ssh_str}")
        print(f"  期望格式: ssh -p PORT root@HOST")
        sys.exit(1)
    return SSHConfig(host=parts[-1], port=port, user="root")


def _apply_autodl_paths(cfg: AutoDLConfig | None) -> None:
    if cfg is None:
        return
    global REMOTE_BASE, REMOTE_FS_BASE
    REMOTE_BASE = cfg.remote_base or REMOTE_BASE
    REMOTE_FS_BASE = cfg.fs_base or REMOTE_FS_BASE


def _autodl_payload_to_config(
    payload: dict,
    *,
    remote_name: str,
    root_payload: dict | None = None,
) -> AutoDLConfig:
    root_payload = root_payload or {}
    ssh_data = payload.get("ssh", payload)
    ssh = SSHConfig(
        host=ssh_data.get("host", ""),
        port=ssh_data.get("port", 22),
        user=ssh_data.get("user", "root"),
        password=ssh_data.get("password"),
    )
    return AutoDLConfig(
        ssh=ssh,
        remote_base=payload.get("remote_base", root_payload.get("remote_base", REMOTE_BASE)),
        fs_base=payload.get("fs_base", root_payload.get("fs_base", REMOTE_FS_BASE)),
        remote_name=remote_name,
    )


def _autodl_config_payload(fcfg: AutoDLConfig) -> dict:
    payload = {
        "remote_base": fcfg.remote_base,
        "fs_base": fcfg.fs_base,
        "ssh": {
            "host": fcfg.ssh.host,
            "port": fcfg.ssh.port,
            "user": fcfg.ssh.user,
        },
    }
    if fcfg.ssh.password:
        payload["ssh"]["password"] = fcfg.ssh.password
    return payload


def load_autodl_config(remote_name: str | None = None) -> AutoDLConfig | None:
    data = get_platform_config("autodl")
    if not data:
        return None

    remotes = data.get("remotes")
    remotes = remotes if isinstance(remotes, dict) else {}
    requested = remote_name or os.environ.get("AUTODL_REMOTE") or data.get("default_remote")
    if requested and requested in remotes:
        return _autodl_payload_to_config(
            remotes[requested],
            remote_name=requested,
            root_payload=data,
        )
    if not requested and remotes:
        first_name = sorted(remotes)[0]
        return _autodl_payload_to_config(
            remotes[first_name],
            remote_name=first_name,
            root_payload=data,
        )
    if data.get("ssh") or data.get("host"):
        return _autodl_payload_to_config(
            data,
            remote_name=requested or "default",
            root_payload=data,
        )
    return None


def save_autodl_config(fcfg: AutoDLConfig):
    data = get_platform_config("autodl")
    payload = _autodl_config_payload(fcfg)
    remote_name = fcfg.remote_name or "default"
    if remote_name == "default" and not data.get("remotes"):
        data.update(payload)
    else:
        data.setdefault("remote_base", fcfg.remote_base)
        data.setdefault("fs_base", fcfg.fs_base)
        data.setdefault("default_remote", remote_name)
        remotes = data.setdefault("remotes", {})
        remotes[remote_name] = payload
    save_platform_config("autodl", data)
    _apply_autodl_paths(fcfg)
    print(f"  配置已保存: {AUTO_COMPUTE_CONFIG.relative_to(ROOT)}#autodl remote={remote_name}")


def get_ssh_config(
    ssh_str: str | None,
    password: str | None = None,
    *,
    remote_name: str | None = None,
) -> SSHConfig:
    remote_name = remote_name or os.environ.get("AUTODL_REMOTE")
    saved = load_autodl_config(remote_name)
    _apply_autodl_paths(saved)
    env_password_key = f"AUTODL_PASSWORD_{remote_name.upper()}" if remote_name else ""
    password = password or (os.environ.get(env_password_key) if env_password_key else None) or os.environ.get("AUTODL_PASSWORD")
    if ssh_str:
        cfg = parse_ssh_string(ssh_str)
        if password:
            cfg.password = password
        elif (
            saved
            and saved.ssh.password
            and saved.ssh.host == cfg.host
            and int(saved.ssh.port) == int(cfg.port)
            and saved.ssh.user == cfg.user
        ):
            cfg.password = saved.ssh.password
        else:
            default_saved = load_autodl_config(None)
            if (
                default_saved
                and default_saved.ssh.password
                and default_saved.ssh.host == cfg.host
                and int(default_saved.ssh.port) == int(cfg.port)
                and default_saved.ssh.user == cfg.user
            ):
                cfg.password = default_saved.ssh.password
        if saved:
            saved.ssh = cfg
            if remote_name:
                saved.remote_name = remote_name
        else:
            saved = AutoDLConfig(ssh=cfg, remote_name=remote_name or "default")
        save_autodl_config(saved)
        return cfg
    if saved and saved.ssh.host:
        if password:
            saved.ssh.password = password
            save_autodl_config(saved)
        _apply_autodl_paths(saved)
        print(
            f"  使用保存的 SSH 配置: remote={saved.remote_name} "
            f"{saved.ssh.user}@{saved.ssh.host}:{saved.ssh.port}"
        )
        return saved.ssh
    print("[ERROR] 未提供 SSH 连接信息")
    print("  请使用 --remote NAME --ssh 'ssh -p PORT root@HOST' 参数；密码可用 AUTODL_PASSWORD 或 --password-stdin 提供")
    sys.exit(1)


# ── 远程命令执行 ──────────────────────────────────────────────────────


def _sshpass_prefix(cfg: SSHConfig) -> list[str]:
    if cfg.password:
        if shutil.which("sshpass"):
            return ["sshpass", "-e"]
        print("[ERROR] 已提供 SSH 密码，但本地未安装 sshpass；请安装 sshpass 或配置 AutoDL SSH 公钥免密")
        sys.exit(2)
    return []


def _ssh_env(cfg: SSHConfig) -> dict[str, str] | None:
    if cfg.password and shutil.which("sshpass"):
        env = os.environ.copy()
        env["SSHPASS"] = cfg.password
        return env
    return None


def ssh_exec(cfg: SSHConfig, cmd: str, check: bool = True,
             stream: bool = True) -> subprocess.CompletedProcess:
    full_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        cmd,
    ]
    if stream:
        return subprocess.run(full_cmd, check=check, env=_ssh_env(cfg))
    return subprocess.run(full_cmd, capture_output=True, text=True, check=check,
                          env=_ssh_env(cfg))


def scp_upload(cfg: SSHConfig, local: str, remote: str):
    ssh_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        f"cat > {remote}",
    ]
    with open(local, "rb") as f:
        subprocess.run(ssh_cmd, stdin=f, check=True, env=_ssh_env(cfg))


def scp_download(cfg: SSHConfig, remote: str, local: str):
    ssh_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        f"tar cf - -C $(dirname {remote}) $(basename {remote}) 2>/dev/null",
    ]
    os.makedirs(local, exist_ok=True)
    result = subprocess.run(ssh_cmd, capture_output=True, env=_ssh_env(cfg))
    if result.returncode == 0 and result.stdout:
        subprocess.run(["tar", "xf", "-", "-C", local],
                       input=result.stdout, check=True)
    else:
        ssh_cmd[-1] = f"cat {remote}"
        result = subprocess.run(ssh_cmd, capture_output=True, check=True,
                                env=_ssh_env(cfg))
        local_path = Path(local)
        if local_path.is_dir():
            local_path = local_path / Path(remote).name
        local_path.write_bytes(result.stdout)


def _rsync_with_sshpass(cfg: SSHConfig, src: str, dst: str,
                        extra_args: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [
        "rsync", "-a", "--whole-file", "--partial", "--inplace",
        "--progress", "--stats",
        "-e", f"ssh -p {cfg.port} -o StrictHostKeyChecking=no",
    ]
    if extra_args:
        cmd.extend(extra_args)
    cmd.extend([src, dst])
    env = os.environ.copy()
    if cfg.password and shutil.which("sshpass"):
        cmd = ["sshpass", "-e"] + cmd
        env["SSHPASS"] = cfg.password
    return subprocess.run(cmd, check=True, env=env)


def ssh_ls(cfg: SSHConfig, remote_path: str) -> list[str]:
    result = ssh_exec(cfg, f"ls -1 {remote_path} 2>/dev/null",
                      check=False, stream=False)
    if result.returncode != 0 or not result.stdout:
        return []
    return [line.strip() for line in result.stdout.strip().split("\n")
            if line.strip()]


def ssh_ls_sizes(cfg: SSHConfig, remote_path: str) -> dict[str, int]:
    result = ssh_exec(
        cfg,
        f"find {shlex.quote(remote_path)} -maxdepth 1 -type f -printf '%f\\t%s\\n' 2>/dev/null",
        check=False,
        stream=False,
    )
    sizes: dict[str, int] = {}
    if result.returncode != 0 or not result.stdout:
        return sizes
    for line in result.stdout.splitlines():
        try:
            name, size_text = line.rstrip("\n").split("\t", 1)
            sizes[name] = int(size_text)
        except ValueError:
            continue
    return sizes


def remote_path_exists(cfg: SSHConfig, remote_path: str) -> bool:
    result = ssh_exec(cfg, f"test -e {remote_path}", check=False, stream=False)
    return result.returncode == 0


def rsync_remote_dir_if_exists(cfg: SSHConfig, remote_dir: str, local_dir: Path,
                               label: str) -> bool:
    if not remote_path_exists(cfg, remote_dir):
        print(f"[WARN] 远端不存在，跳过 {label}: {remote_dir}")
        return False
    local_dir.mkdir(parents=True, exist_ok=True)
    print(f"\n同步 {label}: {remote_dir} -> {local_dir.relative_to(ROOT)}")
    _rsync_with_sshpass(
        cfg,
        f"{cfg.user}@{cfg.host}:{remote_dir.rstrip('/')}/",
        str(local_dir).rstrip("/") + "/",
    )
    return True


# ── 目标发现 & manifest ────────────────────────────────────────────────


def _find_target_dir(name: str) -> Path | None:
    """在 factor/ 和 strategy/ 下搜索目标目录。"""
    for prefix in ("factor", "strategy"):
        for p in (ROOT / prefix).glob(f"*/{name}"):
            if p.is_dir():
                return p
        for p in (ROOT / prefix).glob(f"*/*/{name}"):
            if p.is_dir():
                return p
    return None


def load_manifest(target: str) -> dict:
    """加载打包清单 (从目标目录的 cloud_deploy/ 下查找)。"""
    target_dir = _find_target_dir(target)
    if target_dir:
        manifest_path = target_dir / "cloud_deploy" / "manifest.json"
        if manifest_path.exists():
            return json.loads(manifest_path.read_text())

    print(f"[ERROR] 未找到部署包: {target}")
    print(f"  请先运行: .venv/bin/python3 agent/skills/compute/autodl/scripts/pack.py pack {target}")
    sys.exit(1)


def _group_manifest_data_deps(manifest: dict) -> dict[str, list[dict]]:
    deps = manifest.get("deps", {})
    data_deps = deps.get("matrix_deps", [])
    grouped: dict[str, list[dict]] = {}
    for dep in data_deps:
        layer = dep.get("layer", "matrix")
        grouped.setdefault(layer, []).append(dep)
    return grouped


# ── 操作实现 ──────────────────────────────────────────────────────────


def do_deploy(cfg: SSHConfig, target: str):
    """部署代码到远端。"""
    target_dir = _find_target_dir(target)
    if not target_dir:
        print(f"[ERROR] 找不到目标: {target}")
        sys.exit(1)
    deploy_dir = target_dir / "cloud_deploy"
    load_manifest(target)

    print(f"\n=== 部署代码: {target} ===\n")

    print("[1/4] 创建远端目录...")
    ssh_exec(cfg, f"mkdir -p {REMOTE_BASE}/code {REMOTE_BASE}/.data/matrix {REMOTE_BASE}/.data/temp_matrix {REMOTE_BASE}/results {REMOTE_BASE}/envs {REMOTE_BASE}/archive {REMOTE_BASE}/run_state",
             stream=False)

    print("[2/4] 上传代码包...")
    scp_upload(cfg, str(deploy_dir / "code.tar.gz"),
               f"{REMOTE_BASE}/code.tar.gz")

    print("[3/4] 上传启动脚本...")
    scp_upload(cfg, str(deploy_dir / "setup.sh"), f"{REMOTE_BASE}/setup.sh")
    scp_upload(cfg, str(deploy_dir / "run.sh"), f"{REMOTE_BASE}/run.sh")

    print("[4/4] 远端解压...")
    ssh_exec(cfg, f"cd {REMOTE_BASE} && tar xzf code.tar.gz -C code/")

    settings_local = deploy_dir / "code" / "config" / "settings.yaml"
    if settings_local.exists():
        ssh_exec(cfg, f"mkdir -p {REMOTE_BASE}/code/config", stream=False)
        scp_upload(cfg, str(settings_local),
                   f"{REMOTE_BASE}/code/config/settings.yaml")

    print(f"\n代码部署完成。下一步: sync.py setup 或 sync.py data-align")


def do_data(cfg: SSHConfig, target: str):
    """同步 manifest 声明的数据到远端 (rsync, 跟随符号链接)。"""
    manifest = load_manifest(target)
    target_dir = _find_target_dir(target)
    if not target_dir:
        sys.exit(1)
    data_root = target_dir / "cloud_deploy" / "data"
    grouped = _group_manifest_data_deps(manifest)

    if not data_root.exists() or not grouped:
        print("[ERROR] 数据目录不存在，请先 pack")
        sys.exit(1)

    print(f"\n=== 同步数据: {target} ===\n")

    for layer, deps in sorted(grouped.items()):
        data_dir = data_root / layer
        if not data_dir.exists():
            print(f"  [WARN] 本地部署数据目录不存在，跳过: {data_dir.relative_to(ROOT)}")
            continue
        remote_dir = f"{REMOTE_BASE}/.data/{layer}/"
        print(f"数据层: {layer} ({len(deps)} 个)")
        print(f"  数据源: {data_dir}")
        print(f"  远端目标: {remote_dir}")
        ssh_exec(cfg, f"mkdir -p {shlex.quote(remote_dir)}", stream=False)
        _rsync_with_sshpass(
            cfg,
            str(data_dir) + "/",
            f"{cfg.user}@{cfg.host}:{remote_dir}",
            ["-L", "--exclude", "__pycache__"],
        )
    print(f"\n数据同步完成。")


def do_setup(cfg: SSHConfig):
    print(f"\n=== 初始化远端环境 ===\n")
    ssh_exec(cfg, f"cd {REMOTE_BASE} && bash setup.sh")


def _session_name(target: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_]", "_", target)
    return f"aqh_{safe}"[:80]


def _read_remote_file(cfg: SSHConfig, remote_path: str) -> str:
    result = ssh_exec(cfg, f"cat {shlex.quote(remote_path)} 2>/dev/null || true",
                      check=False, stream=False)
    return (result.stdout or "").strip()


def wait_for_run(cfg: SSHConfig, target: str, interval: int = WAIT_FOR_RUN_INTERVAL_SECONDS_DEFAULT,
                 timeout: int = 0) -> bool:
    """等待远端守护任务完成。timeout=0 表示不超时。"""
    state_dir = f"{REMOTE_BASE}/run_state/{target}"
    started = time.time()
    print(f"\n等待远端任务完成: {state_dir}\n")
    while True:
        probe = ssh_exec(
            cfg,
            f"test -f {shlex.quote(state_dir + '/done')} && echo DONE || echo RUNNING",
            check=False,
            stream=False,
        )
        status = (probe.stdout or "").strip()
        latest_log = _read_remote_file(cfg, f"{state_dir}/latest_log")
        if latest_log:
            tail = ssh_exec(cfg, f"tail -20 {shlex.quote(latest_log)} 2>/dev/null || true",
                            check=False, stream=False)
            if tail.stdout:
                print(tail.stdout.rstrip())
        if status == "DONE":
            code_text = _read_remote_file(cfg, f"{state_dir}/exit_code")
            try:
                return int(code_text or "1") == 0
            except ValueError:
                return False
        if timeout and time.time() - started > timeout:
            print(f"[WARN] 等待超时，任务仍在远端守护进程中运行: {target}")
            return False
        time.sleep(interval)


def _run_env_prefix(
    *,
    parallel: str | None = None,
    dynamic_workers: bool = False,
    memory_total_gb: float | None = None,
    factor_memory_gb: float | None = None,
    memory_reserve_gb: float | None = None,
    memory_safety: float | None = None,
    restart_killed: bool = True,
    memory_reserve_step_gb: float | None = None,
    min_workers: int | None = None,
) -> str:
    parts: list[str] = []
    if parallel:
        parts.append(f"AQH_MAX_PARALLEL={shlex.quote(str(parallel))}")
    if dynamic_workers:
        parts.append("AQH_DYNAMIC_WORKERS=1")
        parts.append(f"AQH_RESTART_KILLED={'1' if restart_killed else '0'}")
    for name, value in (
        ("AQH_MEMORY_TOTAL_GB", memory_total_gb),
        ("AQH_FACTOR_MEMORY_GB", factor_memory_gb),
        ("AQH_MEMORY_RESERVE_GB", memory_reserve_gb),
        ("AQH_MEMORY_SAFETY", memory_safety),
        ("AQH_MEMORY_RESERVE_STEP_GB", memory_reserve_step_gb),
        ("AQH_MIN_WORKERS", min_workers),
    ):
        if value is not None:
            parts.append(f"{name}={shlex.quote(str(value))}")
    return (" ".join(parts) + " ") if parts else ""


def do_run(
    cfg: SSHConfig,
    target: str,
    wait: bool = False,
    parallel: str | None = None,
    wait_interval: int = WAIT_FOR_RUN_INTERVAL_SECONDS_DEFAULT,
    *,
    dynamic_workers: bool = False,
    memory_total_gb: float | None = None,
    factor_memory_gb: float | None = None,
    memory_reserve_gb: float | None = None,
    memory_safety: float | None = None,
    restart_killed: bool = True,
    memory_reserve_step_gb: float | None = None,
    min_workers: int | None = None,
) -> bool:
    print(f"\n=== 启动远端守护训练: {target} ===\n")
    session = _session_name(target)
    run_env = _run_env_prefix(
        parallel=parallel,
        dynamic_workers=dynamic_workers,
        memory_total_gb=memory_total_gb,
        factor_memory_gb=factor_memory_gb,
        memory_reserve_gb=memory_reserve_gb,
        memory_safety=memory_safety,
        restart_killed=restart_killed,
        memory_reserve_step_gb=memory_reserve_step_gb,
        min_workers=min_workers,
    )
    guarded_cmd = (
        f"cd {shlex.quote(REMOTE_BASE)} && "
        f"{run_env}bash run.sh"
    )
    quoted_guarded = shlex.quote(guarded_cmd)
    remote = f"""
set -e
mkdir -p {shlex.quote(REMOTE_BASE)}/run_state/{shlex.quote(target)}
if command -v tmux >/dev/null 2>&1; then
  if tmux has-session -t {shlex.quote(session)} 2>/dev/null; then
    echo "tmux session already running: {session}"
  else
    tmux new-session -d -s {shlex.quote(session)} bash -lc {quoted_guarded}
    echo "started tmux session: {session}"
  fi
elif command -v screen >/dev/null 2>&1; then
  if screen -ls | grep -q '[.]'{shlex.quote(session)}; then
    echo "screen session already running: {session}"
  else
    screen -dmS {shlex.quote(session)} bash -lc {quoted_guarded}
    echo "started screen session: {session}"
  fi
else
  nohup bash -lc {quoted_guarded} >/tmp/{shlex.quote(session)}.nohup 2>&1 &
  echo "started nohup process: {session}"
fi
"""
    result = ssh_exec(cfg, remote, check=False)
    if result.returncode != 0:
        return False
    if wait:
        return wait_for_run(cfg, target, interval=wait_interval)
    print(f"\n已启动守护训练。查看状态: sync.py status --target {target}")
    return True


def do_switch_workers(
    cfg: SSHConfig,
    target: str,
    *,
    parallel: str,
    interval: int = 1800,
    timeout: int = 0,
    dynamic_workers: bool = False,
    memory_total_gb: float | None = None,
    factor_memory_gb: float | None = None,
    memory_reserve_gb: float | None = None,
    memory_safety: float | None = None,
    restart_killed: bool = True,
    memory_reserve_step_gb: float | None = None,
    min_workers: int | None = None,
) -> bool:
    """等待当前 factor 子任务收尾后，用新的 worker 数续跑。

    该命令只暂停 factor 调度父进程，已派发的子进程继续运行并落盘；
    当前子进程全部有 score.parquet 后，结束父调度器并调用 run 续跑。
    """
    manifest = load_manifest(target)
    round_dir = manifest.get("deps", {}).get("round_dir")
    if not round_dir:
        print("[ERROR] manifest 无 round_dir，无法执行 worker 切换")
        return False
    try:
        interval = max(int(interval), 1)
    except (TypeError, ValueError):
        interval = 1800
    try:
        timeout = max(int(timeout), 0)
    except (TypeError, ValueError):
        timeout = 0

    print(f"\n=== 批次收尾后切换 worker: {target} -> {parallel} ===\n")
    remote = f"""
set -e
TARGET={shlex.quote(target)}
ROUND={shlex.quote(f"{REMOTE_BASE}/code/{round_dir}")}
STATE={shlex.quote(f"{REMOTE_BASE}/run_state/{target}")}
SESSION={shlex.quote(_session_name(target))}
INTERVAL={interval}
TIMEOUT={timeout}
mkdir -p "$STATE"
FAILED_CODES="$STATE/switch_workers_failed_codes.txt"
: > "$FAILED_CODES"

PARENT="$(ps -eo pid=,comm=,args= \\
  | awk '$2 ~ /^python/ || $2 ~ /python[0-9.]*$/ {{print}}' \\
  | grep 'agent/skills/factor/backtest/scripts/run_factor.py' \\
  | grep -- '--workers ' \\
  | grep -F -- {shlex.quote(round_dir)} \\
  | grep -- '--filter-list' \\
  | grep -v -- '--filter-exact' \\
  | grep -v 'grep ' \\
  | awk '{{print $1}}' \\
  | head -1)"

if [ -z "$PARENT" ]; then
  echo "未发现可切换的 factor 调度父进程，直接按新 worker 启动续跑"
  exit 0
fi

echo "$PARENT" > "$STATE/switch_workers_parent.pid"
kill -STOP "$PARENT" 2>/dev/null || true
echo "paused_parent=$PARENT"

SNAPSHOT="$STATE/switch_workers_children.tsv"
: > "$SNAPSHOT"
for pid in $(pgrep -P "$PARENT" -f 'run_factor.py .*--filter-exact' 2>/dev/null || true); do
  args="$(ps -o args= -p "$pid" 2>/dev/null || true)"
  code="$(printf '%s\\n' "$args" | sed -n 's/.*--filter-exact \\([^ ]*\\).*/\\1/p')"
  if [ -n "$code" ]; then
    printf '%s\\t%s\\n' "$pid" "$code" >> "$SNAPSHOT"
  fi
done

count="$(wc -l < "$SNAPSHOT" | tr -d ' ')"
echo "active_children_snapshot=$count"
if [ "$count" = "0" ]; then
  kill -KILL "$PARENT" 2>/dev/null || true
  exit 0
fi

start_ts="$(date +%s)"
while true; do
  pending=""
  failed=""
  while IFS="$(printf '\\t')" read -r pid code; do
    [ -n "$code" ] || continue
    score="$ROUND/factors/$code/score.parquet"
    if [ -s "$score" ]; then
      continue
    fi
    stat="$(ps -o stat= -p "$pid" 2>/dev/null | tr -d ' ' || true)"
    if [ -z "$stat" ] || printf '%s' "$stat" | grep -q '^Z'; then
      failed="$failed $code"
    else
      pending="$pending $code"
    fi
  done < "$SNAPSHOT"

  done_count=0
  while IFS="$(printf '\\t')" read -r _pid code; do
    [ -n "$code" ] || continue
    [ -s "$ROUND/factors/$code/score.parquet" ] && done_count=$((done_count + 1))
  done < "$SNAPSHOT"
  echo "switch_wait $(date -Is) done=$done_count/$count pending:${{pending:- none}} failed:${{failed:- none}}"

  if [ -n "$failed" ]; then
    for code in $failed; do
      printf '%s\n' "$code" >> "$FAILED_CODES"
    done
    sort -u "$FAILED_CODES" -o "$FAILED_CODES"
    echo "heartbeat_killed detected:$failed"
  fi
  if [ -z "$pending" ]; then
    break
  fi
  if [ "$TIMEOUT" -gt 0 ]; then
    now_ts="$(date +%s)"
    if [ $((now_ts - start_ts)) -ge "$TIMEOUT" ]; then
      echo "[ERROR] 等待当前子任务收尾超时"
      kill -CONT "$PARENT" 2>/dev/null || true
      exit 3
    fi
  fi
  sleep "$INTERVAL"
done

echo "当前批次已全部落盘，结束旧父调度进程"
kill -KILL "$PARENT" 2>/dev/null || true
sleep 5
if command -v tmux >/dev/null 2>&1 && tmux has-session -t "$SESSION" 2>/dev/null; then
  tmux kill-session -t "$SESSION" 2>/dev/null || true
fi
if command -v screen >/dev/null 2>&1; then
  screen -S "$SESSION" -X quit >/dev/null 2>&1 || true
fi
"""
    result = ssh_exec(cfg, remote, check=False, stream=True)
    if result.returncode != 0:
        print("[ERROR] worker 切换前批次收尾失败，未启动新任务")
        return False
    failed_codes = [
        code for code in _read_remote_file(
            cfg,
            f"{REMOTE_BASE}/run_state/{target}/switch_workers_failed_codes.txt",
        ).splitlines()
        if code.strip()
    ]
    effective_memory_reserve_gb = memory_reserve_gb
    if failed_codes:
        step = float(memory_reserve_step_gb if memory_reserve_step_gb is not None else 1.0)
        base_reserve = float(memory_reserve_gb if memory_reserve_gb is not None else 2.0)
        effective_memory_reserve_gb = base_reserve + step * len(failed_codes)
        print(
            "[WARN] 心跳发现子进程被 kill，续跑时提高预留内存: "
            f"failed={','.join(failed_codes)} reserve={base_reserve:.1f}->{effective_memory_reserve_gb:.1f}GB"
        )
    return do_run(
        cfg,
        target,
        wait=False,
        parallel=parallel,
        dynamic_workers=dynamic_workers,
        memory_total_gb=memory_total_gb,
        factor_memory_gb=factor_memory_gb,
        memory_reserve_gb=effective_memory_reserve_gb,
        memory_safety=memory_safety,
        restart_killed=restart_killed,
        memory_reserve_step_gb=memory_reserve_step_gb,
        min_workers=min_workers,
    )


def do_collect(cfg: SSHConfig, target: str):
    """回收远端结果。"""
    manifest = load_manifest(target)
    deps = manifest.get("deps", {})

    print(f"\n=== 回收结果: {target} ===\n")

    # 目标: 拉回到本地 round 目录
    target_dir = _find_target_dir(target)
    if not target_dir:
        sys.exit(1)

    round_dir = deps.get("round_dir")
    if round_dir:
        local_output = ROOT / round_dir
    else:
        local_output = target_dir / "cloud_results"
    local_output.mkdir(parents=True, exist_ok=True)

    results_remote = f"{REMOTE_BASE}/results/{target}"
    fs_results_remote = f"{REMOTE_FS_BASE}/results/{target}"

    print("检查远端结果...")
    result = ssh_exec(cfg, f"ls -lh {results_remote}/ 2>/dev/null || echo 'NO_RESULTS'",
                      stream=False)
    collected = False
    if "NO_RESULTS" in (result.stdout or ""):
        print("[WARN] results/ 下无结果文件，将检查 code/rounds 事实源")
    else:
        print(result.stdout)
        print(f"\n下载 results 到: {local_output.relative_to(ROOT)}")
        _rsync_with_sshpass(
            cfg,
            f"{cfg.user}@{cfg.host}:{results_remote}/",
            str(local_output).rstrip("/") + "/",
        )
        collected = True

    if not collected and remote_path_exists(cfg, fs_results_remote):
        print(f"\nresults/ 为空，尝试从文件存储备份回收: {fs_results_remote}")
        _rsync_with_sshpass(
            cfg,
            f"{cfg.user}@{cfg.host}:{fs_results_remote}/",
            str(local_output).rstrip("/") + "/",
        )
        collected = True

    round_dir = deps.get("round_dir")
    if round_dir:
        remote_round = f"{REMOTE_BASE}/code/{round_dir}"
        print("\n检查 code/rounds 核心产物...")
        probe = ssh_exec(
            cfg,
            " && ".join([
                f"echo 'round={remote_round}'",
                f"find {remote_round}/factors -maxdepth 2 -name score.parquet -print 2>/dev/null || true",
                f"find {remote_round}/checkpoints -type f \\( -name '*.pt' -o -name '*manifest.json' \\) 2>/dev/null | wc -l | xargs -I{{}} echo 'checkpoint_files={{}}'",
                f"find {remote_round}/logs -maxdepth 1 -type f -print 2>/dev/null || true",
            ]),
            check=False,
            stream=False,
        )
        if probe.stdout:
            print(probe.stdout)
        if rsync_remote_dir_if_exists(cfg, remote_round, local_output,
                                      "code/rounds 核心产物"):
            collected = True

    # 同步预计算缓存
    cache_dir = deps.get("cache_dir")
    if cache_dir:
        local_cache = ROOT / cache_dir
        local_cache.mkdir(parents=True, exist_ok=True)
        remote_cache = f"{REMOTE_BASE}/code/{cache_dir}"
        print(f"\n同步远端缓存: {remote_cache}")
        if remote_path_exists(cfg, remote_cache):
            cmd = [
                "rsync", "-avz", "--progress",
                "-e", f"ssh -p {cfg.port} -o StrictHostKeyChecking=no",
                "--include", "*.parquet", "--include", "*.csv",
                "--include", "*.json", "--include", "*.pkl",
                "--include", "*/", "--include", "*.pt", "--include", "*.pth",
                "--exclude", "*",
                f"{cfg.user}@{cfg.host}:{remote_cache}/",
                str(local_cache) + "/",
            ]
            if cfg.password and shutil.which("sshpass"):
                cmd = ["sshpass", "-e"] + cmd
                env = os.environ.copy()
                env["SSHPASS"] = cfg.password
            else:
                env = None
            subprocess.run(cmd, check=True, env=env)
            collected = True
        else:
            print(f"[WARN] 远端缓存不存在: {remote_cache}")

    if not collected:
        print("[WARN] 未发现可回收产物。请先用 status --target 检查远端数据盘/文件存储状态。")
        return

    print(f"\n结果回收完成: {local_output.relative_to(ROOT)}")


def do_data_align(cfg: SSHConfig, target: str, dry_run: bool = False):
    """数据对齐: 对比远端 .data/{layer} 与目标所需数据，增量同步差异。"""
    manifest = load_manifest(target)
    grouped = _group_manifest_data_deps(manifest)

    if not grouped:
        print("[WARN] 目标无 matrix 数据依赖，跳过")
        return

    mode = "预览" if dry_run else "同步"
    print(f"\n=== 数据对齐 ({mode}): {target} ===\n")
    total_deps = sum(len(v) for v in grouped.values())
    layer_text = ", ".join(f"{layer}={len(deps)}" for layer, deps in sorted(grouped.items()))
    print(f"数据依赖: {total_deps} 个 ({layer_text})\n")

    missing_by_layer: dict[str, list[dict]] = {}
    for layer, layer_deps in sorted(grouped.items()):
        remote_dir = f"{REMOTE_BASE}/.data/{layer}/"
        remote_sizes = ssh_ls_sizes(cfg, remote_dir) if layer != "raw" else {}
        print(f"--- {layer} ---")
        for dep in layer_deps:
            note = ""
            if layer == "raw":
                relative_path = dep.get("relative_path") or dep.get("name")
                remote_path = f"{remote_dir.rstrip('/')}/{relative_path}"
                exists_result = ssh_exec(
                    cfg,
                    f"test -e {shlex.quote(remote_path)}",
                    check=False,
                    stream=False,
                )
                exists = exists_result.returncode == 0
                display_name = relative_path
            else:
                display_name = dep["name"]
                parquet_name = f"{dep['name']}.parquet"
                local_path = ROOT / dep["path"]
                local_size = local_path.stat().st_size if local_path.exists() else -1
                remote_size = remote_sizes.get(parquet_name)
                exists = remote_size == local_size and local_size >= 0
                if remote_size is not None and not exists:
                    note = f" size={remote_size}/{local_size}"

            if not exists:
                missing_by_layer.setdefault(layer, []).append(dep)
                marker = "差" if note else "缺"
                print(f"  [{marker}] {display_name} ({dep.get('size_mb', '?')} MB){note}")
            else:
                print(f"  [有] {display_name}")

    if not missing_by_layer:
        print(f"\n所有数据依赖已在远端，无需同步。")
        return

    missing_count = sum(len(v) for v in missing_by_layer.values())
    total_missing = sum(d.get("size_mb", 0) for deps in missing_by_layer.values() for d in deps)
    print(f"\n缺失: {missing_count} 个数据文件, 总计 {total_missing:.0f} MB")

    if dry_run:
        print("(预览模式)")
        return

    # rsync 缺失的数据文件
    for layer, missing in sorted(missing_by_layer.items()):
        if layer == "raw":
            for dep in missing:
                relative_path = dep.get("relative_path") or dep.get("name")
                local_path = ROOT / dep["path"]
                remote_path = f"{REMOTE_BASE}/.data/raw/{relative_path}"
                if local_path.is_dir():
                    ssh_exec(cfg, f"mkdir -p {shlex.quote(remote_path)}", stream=False)
                    src = str(local_path) + "/"
                    dst = f"{cfg.user}@{cfg.host}:{remote_path}/"
                else:
                    remote_parent = str(Path(remote_path).parent)
                    ssh_exec(cfg, f"mkdir -p {shlex.quote(remote_parent)}", stream=False)
                    src = str(local_path)
                    dst = f"{cfg.user}@{cfg.host}:{remote_parent}/"
                _rsync_with_sshpass(cfg, src, dst, ["-L", "--exclude", "__pycache__"])
            continue

        include_args = []
        for dep in missing:
            include_args.extend(["--include", f"{dep['name']}.parquet"])
            include_args.extend(["--include", f"{dep['name']}.md"])
        include_args.extend(["--exclude", "*"])

        local_dir = ROOT / ".data" / layer
        remote_dir = f"{REMOTE_BASE}/.data/{layer}/"
        ssh_exec(cfg, f"mkdir -p {shlex.quote(remote_dir)}", stream=False)
        _rsync_with_sshpass(
            cfg,
            str(local_dir) + "/",
            f"{cfg.user}@{cfg.host}:{remote_dir}",
            include_args,
        )
    print(f"\n对齐完成: 已同步 {missing_count} 个数据文件")


def do_status(cfg: SSHConfig, target: str | None = None):
    print(f"\n=== 远端状态 ===\n")
    ssh_exec(cfg, f"""
echo "--- GPU ---"
nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv 2>/dev/null || echo "No GPU"
echo ""
echo "--- 磁盘 ---"
df -h /root/autodl-tmp 2>/dev/null || df -h /
df -h /root/autodl-fs 2>/dev/null || true
echo ""
echo "--- AutoDL 存储目录 ---"
for p in /root/autodl-tmp /root/autodl-fs /root/autodl-nas /root/autodl-pub; do
  if [ -e "$p" ]; then
    echo "$p: present"
  else
    echo "$p: missing"
  fi
done
echo ""
echo "--- AQH 工作目录 ---"
du -sh {REMOTE_BASE}/* 2>/dev/null || echo "目录不存在"
echo ""
echo "--- Matrix 数据 (目录式 + legacy 单文件) ---"
find {REMOTE_BASE}/.data/matrix -maxdepth 1 -mindepth 1 \\( -type d -o -name '*.parquet' \\) 2>/dev/null | wc -l | xargs -I{{}} echo "{{}} 个 matrix"
find {REMOTE_BASE}/.data/temp_matrix -maxdepth 1 -mindepth 1 \\( -type d -o -name '*.parquet' \\) 2>/dev/null | wc -l | xargs -I{{}} echo "{{}} 个 temp_matrix"
echo ""
echo "--- 守护会话 ---"
tmux list-sessions 2>/dev/null || screen -ls 2>/dev/null || echo "无 tmux/screen 会话"
echo ""
echo "--- Python 进程 ---"
ps aux | grep python | grep -v grep || echo "无 Python 进程"
""")

    if not target:
        return

    manifest = load_manifest(target)
    deps = manifest.get("deps", {})
    round_dir = deps.get("round_dir", "")
    remote_round = f"{REMOTE_BASE}/code/{round_dir}" if round_dir else ""
    results_remote = f"{REMOTE_BASE}/results/{target}"
    fs_results_remote = f"{REMOTE_FS_BASE}/results/{target}"
    state_dir = f"{REMOTE_BASE}/run_state/{target}"

    print(f"\n=== 目标持久状态: {target} ===\n")
    if not remote_round:
        print("[WARN] manifest 无 round_dir，无法检查 rounds 事实源")
        return

    ssh_exec(cfg, f"""
echo "--- results/ ---"
test -d {results_remote} && find {results_remote} -maxdepth 2 -type f | head -80 || echo "NO_RESULTS"
echo ""
echo "--- fs backup results/ ---"
test -d {fs_results_remote} && find {fs_results_remote} -maxdepth 2 -type f | head -80 || echo "NO_FS_RESULTS"
echo ""
echo "--- run_state ---"
test -d {state_dir} && find {state_dir} -maxdepth 1 -type f -print -exec sh -c 'echo "  $(basename "$1")=$(cat "$1" 2>/dev/null | head -1)"' sh {{}} \\; || echo "NO_RUN_STATE"
echo ""
echo "--- code round ---"
test -d {remote_round} && find {remote_round} -maxdepth 3 -type f | head -120 || echo "NO_ROUND"
echo ""
echo "--- score.parquet ---"
find {remote_round}/factors -maxdepth 2 -name score.parquet -print 2>/dev/null || true
echo ""
echo "--- checkpoints ---"
find {remote_round}/checkpoints -type f \\( -name "*.pt" -o -name "*manifest.json" \\) 2>/dev/null | wc -l | xargs -I{{}} echo "{{}} checkpoint/model files"
echo ""
echo "--- logs/status ---"
find {remote_round} -maxdepth 2 -type f \\( -name "*.log" -o -name "*status.json" -o -name "progress*.json" \\) -print 2>/dev/null | head -120 || true
""")


def do_netdisk_status(cfg: SSHConfig):
    """检查 AutoDL 公网网盘/文件存储/公共数据挂载状态。"""
    print(f"\n=== AutoDL 网盘/文件存储状态 ===\n")
    ssh_exec(cfg, """
for p in /root/autodl-nas /root/autodl-fs /root/autodl-pub /root/autodl-tmp; do
  echo "--- $p ---"
  if [ -e "$p" ]; then
    df -h "$p" 2>/dev/null || true
    find "$p" -maxdepth 2 -mindepth 1 2>/dev/null | head -80 || true
  else
    echo "missing"
  fi
  echo ""
done
""")


def do_stage_from_netdisk(cfg: SSHConfig, source: str,
                          dest: str = ".data/matrix"):
    """把 /root/autodl-nas 或 /root/autodl-fs 中的数据拷贝到 AQH 工作目录。"""
    if not source.startswith(("/root/autodl-nas/", "/root/autodl-fs/", "/root/autodl-pub/")):
        print("[ERROR] source 必须位于 /root/autodl-nas、/root/autodl-fs 或 /root/autodl-pub")
        sys.exit(1)
    if dest.startswith("/"):
        print("[ERROR] dest 必须是相对 REMOTE_BASE 的路径，例如 .data/matrix")
        sys.exit(1)
    remote_dest = f"{REMOTE_BASE}/{dest.strip('/')}"
    print(f"\n=== 从 AutoDL 网盘/文件存储 staging 数据 ===\n")
    print(f"source: {source}")
    print(f"dest:   {remote_dest}\n")
    ssh_exec(
        cfg,
        " && ".join([
            f"test -e {shlex.quote(source)}",
            f"mkdir -p {shlex.quote(remote_dest)}",
            (
                f"rsync -a --info=progress2 {shlex.quote(source.rstrip('/') + '/')} "
                f"{shlex.quote(remote_dest.rstrip('/') + '/')}"
            ),
        ]),
    )


# ── _cache 上传策略 ──────────────────────────────────────────────────

_ALWAYS_UPLOAD_PATTERNS = {"model_", "optuna_", "train_log", "checkpoint", ".pth", ".pkl"}
_RECOMPUTABLE_PATTERNS = {"factor_", "signal_", "pred_", "panel", "vwap_"}
_CACHE_UPLOAD_THRESHOLD_MB = 200


def _classify_cache_file(name: str, size_mb: float, threshold_mb: float) -> str:
    name_lower = name.lower()
    if any(p in name_lower for p in _ALWAYS_UPLOAD_PATTERNS):
        return "upload"
    if name.endswith((".json", ".csv")):
        return "upload"
    if any(p in name_lower for p in _RECOMPUTABLE_PATTERNS):
        if size_mb > threshold_mb:
            return "skip"
        return "upload_small"
    if size_mb > threshold_mb:
        return "skip"
    return "upload_small"


def do_upload_cache(cfg: SSHConfig, target: str,
                    threshold_mb: float = _CACHE_UPLOAD_THRESHOLD_MB):
    """上传目标 _cache 中间产物到远端。"""
    manifest = load_manifest(target)
    deps = manifest.get("deps", {})
    cache_dir = deps.get("cache_dir")

    if not cache_dir:
        print("[WARN] 目标无 _cache 目录，跳过")
        return

    local_cache = ROOT / cache_dir
    if not local_cache.exists() or not any(local_cache.iterdir()):
        print(f"[INFO] _cache 为空: {cache_dir}")
        return

    remote_cache = f"{REMOTE_BASE}/code/{cache_dir}"
    print(f"\n=== 上传 _cache 中间产物 ===\n")

    all_files = [f for f in local_cache.iterdir()
                 if f.is_file() and f.suffix in (".parquet", ".csv", ".json", ".pkl", ".pth", ".pt")]
    to_upload = []
    to_skip = []

    for f in all_files:
        size_mb = f.stat().st_size / (1024 * 1024)
        decision = _classify_cache_file(f.name, size_mb, threshold_mb)
        if decision == "skip":
            to_skip.append((f, size_mb))
        else:
            to_upload.append((f, size_mb, decision))

    upload_total = sum(s for _, s, _ in to_upload)
    skip_total = sum(s for _, s in to_skip)

    for f, size_mb, reason in to_upload:
        tag = "模型/训练" if reason == "upload" else "小文件"
        print(f"  [上传] {f.name} ({size_mb:.1f} MB) — {tag}")
    for f, size_mb in to_skip:
        print(f"  [跳过] {f.name} ({size_mb:.1f} MB) — 远端重算")

    print(f"\n  上传: {len(to_upload)} ({upload_total:.1f} MB)")
    print(f"  跳过: {len(to_skip)} ({skip_total:.1f} MB)")

    if not to_upload:
        return

    ssh_exec(cfg, f"mkdir -p {remote_cache}", stream=False)
    include_args = []
    for f, _, _ in to_upload:
        include_args.extend(["--include", f.name])
    include_args.extend(["--exclude", "*"])

    _rsync_with_sshpass(
        cfg,
        str(local_cache).rstrip("/") + "/",
        f"{cfg.user}@{cfg.host}:{remote_cache}/",
        include_args,
    )
    print(f"\n  _cache 上传完成")


def do_full(
    cfg: SSHConfig,
    target: str,
    include_cache: bool = False,
    wait: bool = True,
    parallel: str | None = None,
    *,
    dynamic_workers: bool = False,
    memory_total_gb: float | None = None,
    factor_memory_gb: float | None = None,
    memory_reserve_gb: float | None = None,
    memory_safety: float | None = None,
    restart_killed: bool = True,
    memory_reserve_step_gb: float | None = None,
    min_workers: int | None = None,
):
    """全流程: deploy → setup → [upload-cache] → data-align → run → collect。"""
    print(f"\n{'='*60}")
    print(f"全流程执行: {target}")
    print(f"{'='*60}\n")

    do_deploy(cfg, target)
    do_setup(cfg)
    if include_cache:
        do_upload_cache(cfg, target)
    do_data_align(cfg, target)
    run_ok = do_run(
        cfg,
        target,
        wait=wait,
        parallel=parallel,
        dynamic_workers=dynamic_workers,
        memory_total_gb=memory_total_gb,
        factor_memory_gb=factor_memory_gb,
        memory_reserve_gb=memory_reserve_gb,
        memory_safety=memory_safety,
        restart_killed=restart_killed,
        memory_reserve_step_gb=memory_reserve_step_gb,
        min_workers=min_workers,
    )
    if wait:
        do_collect(cfg, target)
    else:
        print("\n[INFO] 任务已在远端守护执行；完成后运行 collect 回收结果。")
    if not run_ok:
        print("\n[WARN] 远端 run.sh 退出非 0；核心产物已尝试回收，请查看日志定位收尾/训练错误。")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"全流程完成!")
    print(f"{'='*60}")


def do_handoff(cfg: SSHConfig, target: str,
               threshold_mb: float = _CACHE_UPLOAD_THRESHOLD_MB,
               wait: bool = True,
               parallel: str | None = None,
               *,
               dynamic_workers: bool = False,
               memory_total_gb: float | None = None,
               factor_memory_gb: float | None = None,
               memory_reserve_gb: float | None = None,
               memory_safety: float | None = None,
               restart_killed: bool = True,
               memory_reserve_step_gb: float | None = None,
               min_workers: int | None = None):
    """一键 handoff: 打包 → deploy → setup → upload-cache → data-align → run → collect。"""
    print(f"\n{'='*60}")
    print(f"Handoff: {target} → AutoDL")
    print(f"{'='*60}\n")

    # 重新打包
    print("[Handoff 1/5] 打包...")
    pack_script = Path(__file__).parent / "pack.py"
    subprocess.run(
        [sys.executable, str(pack_script), "pack", target, "--include-cache"],
        cwd=str(ROOT), check=True,
    )

    print("\n[Handoff 2/5] 部署 + 初始化...")
    do_deploy(cfg, target)
    do_setup(cfg)

    print("\n[Handoff 3/5] 上传 _cache...")
    do_upload_cache(cfg, target, threshold_mb=threshold_mb)

    print("\n[Handoff 4/5] 数据对齐...")
    do_data_align(cfg, target)

    print(f"\n[Handoff 5/5] 远端执行...")
    run_ok = do_run(
        cfg,
        target,
        wait=wait,
        parallel=parallel,
        dynamic_workers=dynamic_workers,
        memory_total_gb=memory_total_gb,
        factor_memory_gb=factor_memory_gb,
        memory_reserve_gb=memory_reserve_gb,
        memory_safety=memory_safety,
        restart_killed=restart_killed,
        memory_reserve_step_gb=memory_reserve_step_gb,
        min_workers=min_workers,
    )

    if wait:
        print("\n[Handoff] 回收结果...")
        do_collect(cfg, target)
    else:
        print("\n[Handoff] 任务已在远端守护执行；完成后运行 collect 回收结果。")
    if not run_ok:
        print("\n[WARN] 远端 run.sh 退出非 0；核心产物已尝试回收，请查看日志定位收尾/训练错误。")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"Handoff 完成! 结果已回收到本地")
    print(f"{'='*60}")


# ── CLI ───────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="云GPU同步工具 (因子/策略通用)")
    sub = parser.add_subparsers(dest="command", required=True)

    _ssh_help = "SSH 命令 (如: 'ssh -p 12345 root@host.com')"
    _password_help = "从 stdin 读取 AutoDL SSH 密码并保存到 config/auto_compute.yaml#autodl"

    def add_ssh_args(p: argparse.ArgumentParser):
        p.add_argument("--remote", help="AutoDL 远端别名，如 westb、bjb1；默认读取 autodl.default_remote")
        p.add_argument("--ssh", help=_ssh_help)
        p.add_argument("--password-stdin", action="store_true", help=_password_help)

    def add_dynamic_worker_args(p: argparse.ArgumentParser):
        p.add_argument("--dynamic-workers", action="store_true", help="按远端可用内存动态派发 factor worker")
        p.add_argument("--memory-total-gb", type=float, help="远端真实总内存 GB；不填则由远端 /proc/meminfo 判断")
        p.add_argument("--factor-memory-gb", type=float, default=5.0, help="单因子估算内存 GB")
        p.add_argument("--memory-reserve-gb", type=float, default=2.0, help="动态调度预留内存 GB")
        p.add_argument("--memory-safety", type=float, default=1.0, help="单因子内存安全系数")
        p.add_argument("--memory-reserve-step-gb", type=float, default=1.0, help="子进程被 kill 后增加的预留内存 GB")
        p.add_argument("--min-workers", type=int, default=0, help="动态调度最少保留的 factor worker 数，仍受 --parallel 硬上限约束")
        p.add_argument(
            "--no-restart-killed",
            action="store_false",
            dest="restart_killed",
            default=True,
            help="禁用动态调度下 killed 子进程自动重排",
        )

    p_deploy = sub.add_parser("deploy", help="部署代码到远端")
    add_ssh_args(p_deploy)
    p_deploy.add_argument("--target", "-t", required=True)

    p_data = sub.add_parser("data", help="同步 matrix 数据到远端")
    add_ssh_args(p_data)
    p_data.add_argument("--target", "-t", required=True)

    p_align = sub.add_parser("data-align", help="数据对齐 (增量同步)")
    add_ssh_args(p_align)
    p_align.add_argument("--target", "-t", required=True)
    p_align.add_argument("--dry-run", action="store_true")

    p_setup = sub.add_parser("setup", help="远端环境初始化")
    add_ssh_args(p_setup)

    p_run = sub.add_parser("run", help="远端执行")
    add_ssh_args(p_run)
    p_run.add_argument("--target", "-t", required=True)
    p_run.add_argument("--wait", action="store_true", help="等待守护任务完成")
    p_run.add_argument(
        "--wait-interval",
        type=int,
        default=WAIT_FOR_RUN_INTERVAL_SECONDS_DEFAULT,
        help="wait 模式下轮询远端完成状态的间隔秒数（默认 60）",
    )
    p_run.add_argument("--parallel", help="设置远端 AQH_MAX_PARALLEL")
    add_dynamic_worker_args(p_run)

    p_switch = sub.add_parser("switch-workers", help="当前子任务收尾后切换远端 factor worker 数")
    add_ssh_args(p_switch)
    p_switch.add_argument("--target", "-t", required=True)
    p_switch.add_argument("--parallel", required=True, help="新的 AQH_MAX_PARALLEL")
    p_switch.add_argument("--interval", type=int, default=1800, help="等待当前批次的检查间隔秒数")
    p_switch.add_argument("--timeout", type=int, default=0, help="等待超时秒数；0 表示不超时")
    add_dynamic_worker_args(p_switch)

    p_collect = sub.add_parser("collect", help="回收远端结果")
    add_ssh_args(p_collect)
    p_collect.add_argument("--target", "-t", required=True)

    p_status = sub.add_parser("status", help="查看远端状态")
    add_ssh_args(p_status)
    p_status.add_argument("--target", "-t", help="可选: 检查目标 rounds/results 持久状态")

    p_probe = sub.add_parser("probe", help="检查远端数据盘/文件存储持久状态")
    add_ssh_args(p_probe)
    p_probe.add_argument("--target", "-t", required=True)

    p_ucache = sub.add_parser("upload-cache", help="上传 _cache 中间产物")
    add_ssh_args(p_ucache)
    p_ucache.add_argument("--target", "-t", required=True)
    p_ucache.add_argument("--threshold", type=float,
                          default=_CACHE_UPLOAD_THRESHOLD_MB)

    p_netdisk = sub.add_parser("netdisk-status", help="查看 AutoDL 网盘/文件存储挂载状态")
    add_ssh_args(p_netdisk)

    p_stage = sub.add_parser("stage-from-netdisk", help="从 /root/autodl-nas 或 /root/autodl-fs 拷贝数据到 AQH 工作目录")
    add_ssh_args(p_stage)
    p_stage.add_argument("--source", required=True, help="远端源路径，如 /root/autodl-nas/xxx")
    p_stage.add_argument("--dest", default=".data/matrix", help="相对 REMOTE_BASE 的目标路径")

    p_full = sub.add_parser("full", help="全流程")
    add_ssh_args(p_full)
    p_full.add_argument("--target", "-t", required=True)
    p_full.add_argument("--include-cache", action="store_true")
    p_full.add_argument("--no-wait", action="store_true", help="只启动守护训练，不等待/回收")
    p_full.add_argument("--parallel", help="设置远端 AQH_MAX_PARALLEL")
    add_dynamic_worker_args(p_full)

    p_handoff = sub.add_parser("handoff", help="一键 handoff")
    add_ssh_args(p_handoff)
    p_handoff.add_argument("--target", "-t", required=True)
    p_handoff.add_argument("--threshold", type=float,
                           default=_CACHE_UPLOAD_THRESHOLD_MB)
    p_handoff.add_argument("--no-wait", action="store_true", help="只启动守护训练，不等待/回收")
    p_handoff.add_argument("--parallel", help="设置远端 AQH_MAX_PARALLEL")
    add_dynamic_worker_args(p_handoff)

    args = parser.parse_args()
    password = None
    if getattr(args, "password_stdin", False):
        password = sys.stdin.readline().rstrip("\n")
    cfg = get_ssh_config(args.ssh, password=password, remote_name=getattr(args, "remote", None))

    if args.command == "deploy":
        do_deploy(cfg, args.target)
    elif args.command == "data":
        do_data(cfg, args.target)
    elif args.command == "data-align":
        do_data_align(cfg, args.target, dry_run=args.dry_run)
    elif args.command == "setup":
        do_setup(cfg)
    elif args.command == "run":
        do_run(
            cfg,
            args.target,
            wait=args.wait,
            wait_interval=args.wait_interval,
            parallel=args.parallel,
            dynamic_workers=args.dynamic_workers,
            memory_total_gb=args.memory_total_gb,
            factor_memory_gb=args.factor_memory_gb,
            memory_reserve_gb=args.memory_reserve_gb,
            memory_safety=args.memory_safety,
            restart_killed=args.restart_killed,
            memory_reserve_step_gb=args.memory_reserve_step_gb,
            min_workers=args.min_workers,
        )
    elif args.command == "switch-workers":
        do_switch_workers(
            cfg,
            args.target,
            parallel=args.parallel,
            interval=args.interval,
            timeout=args.timeout,
            dynamic_workers=args.dynamic_workers,
            memory_total_gb=args.memory_total_gb,
            factor_memory_gb=args.factor_memory_gb,
            memory_reserve_gb=args.memory_reserve_gb,
            memory_safety=args.memory_safety,
            restart_killed=args.restart_killed,
            memory_reserve_step_gb=args.memory_reserve_step_gb,
            min_workers=args.min_workers,
        )
    elif args.command == "collect":
        do_collect(cfg, args.target)
    elif args.command == "upload-cache":
        do_upload_cache(cfg, args.target, threshold_mb=args.threshold)
    elif args.command == "status":
        do_status(cfg, target=args.target)
    elif args.command == "probe":
        do_status(cfg, target=args.target)
    elif args.command == "netdisk-status":
        do_netdisk_status(cfg)
    elif args.command == "stage-from-netdisk":
        do_stage_from_netdisk(cfg, source=args.source, dest=args.dest)
    elif args.command == "full":
        do_full(cfg, args.target, include_cache=args.include_cache,
                wait=not args.no_wait, parallel=args.parallel,
                dynamic_workers=args.dynamic_workers,
                memory_total_gb=args.memory_total_gb,
                factor_memory_gb=args.factor_memory_gb,
                memory_reserve_gb=args.memory_reserve_gb,
                memory_safety=args.memory_safety,
                restart_killed=args.restart_killed,
                memory_reserve_step_gb=args.memory_reserve_step_gb,
                min_workers=args.min_workers)
    elif args.command == "handoff":
        do_handoff(cfg, args.target, threshold_mb=args.threshold,
                   wait=not args.no_wait, parallel=args.parallel,
                   dynamic_workers=args.dynamic_workers,
                   memory_total_gb=args.memory_total_gb,
                   factor_memory_gb=args.factor_memory_gb,
                   memory_reserve_gb=args.memory_reserve_gb,
                   memory_safety=args.memory_safety,
                   restart_killed=args.restart_killed,
                   memory_reserve_step_gb=args.memory_reserve_step_gb,
                   min_workers=args.min_workers)


if __name__ == "__main__":
    main()
