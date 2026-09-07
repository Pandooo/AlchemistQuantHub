"""
云GPU同步工具 — 通过 SSH 部署代码、执行因子/策略、回收结果。

用法:
    # 部署代码到远端
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py deploy \
        --target abcm_alpha_beta_comining

    # 数据对齐（增量同步差异 matrix）
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data-align \
        --target abcm_alpha_beta_comining [--dry-run]

    # 同步数据（rsync 全量）
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py data \
        --target abcm_alpha_beta_comining

    # 远程执行
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py run \
        --target abcm_alpha_beta_comining

    # 回收结果
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py collect \
        --target abcm_alpha_beta_comining

    # 全流程
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py full \
        --target abcm_alpha_beta_comining

    # SSH 信息
    .venv/bin/python3 agent/skills/compute/featurize/scripts/sync.py status \
        --ssh "ssh -p 12345 root@host.com"
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
REMOTE_BASE = "/home/featurize/work/aqh"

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
class FeaturizeConfig:
    ssh: SSHConfig
    api_token: str = ""
    user_id: str = ""
    dataset_uuid: str = ""
    remote_name: str = "default"


def parse_ssh_string(ssh_str: str) -> SSHConfig:
    port = 22
    port_match = re.search(r'-p\s+(\d+)', ssh_str)
    if port_match:
        port = int(port_match.group(1))
    user_host_match = re.search(r'(\w+)@([\w\.\-]+)', ssh_str)
    if not user_host_match:
        print(f"[ERROR] 无法解析 SSH 命令: {ssh_str}")
        print(f"  期望格式: ssh -p PORT user@host")
        sys.exit(1)
    return SSHConfig(host=user_host_match.group(2), port=port,
                     user=user_host_match.group(1))


def _featurize_payload_to_config(
    payload: dict,
    *,
    remote_name: str,
    root_payload: dict | None = None,
) -> FeaturizeConfig:
    root_payload = root_payload or {}
    ssh_data = payload.get("ssh", payload)
    ssh = SSHConfig(
        host=ssh_data.get("host", ""),
        port=ssh_data.get("port", 22),
        user=ssh_data.get("user", "root"),
        password=ssh_data.get("password"),
    )
    return FeaturizeConfig(
        ssh=ssh,
        api_token=payload.get("api_token", root_payload.get("api_token", "")),
        user_id=payload.get("user_id", root_payload.get("user_id", "")),
        dataset_uuid=payload.get("dataset_uuid", root_payload.get("dataset_uuid", "")),
        remote_name=remote_name,
    )


def _featurize_config_payload(fcfg: FeaturizeConfig) -> dict:
    payload = {
        "ssh": {
            "host": fcfg.ssh.host,
            "port": fcfg.ssh.port,
            "user": fcfg.ssh.user,
        },
    }
    if fcfg.api_token:
        payload["api_token"] = fcfg.api_token
    if fcfg.user_id:
        payload["user_id"] = fcfg.user_id
    if fcfg.dataset_uuid:
        payload["dataset_uuid"] = fcfg.dataset_uuid
    if fcfg.ssh.password:
        payload["ssh"]["password"] = fcfg.ssh.password
    return payload


def load_featurize_config(remote_name: str | None = None) -> FeaturizeConfig | None:
    data = get_platform_config("featurize")
    if not data:
        return None

    remotes = data.get("remotes")
    remotes = remotes if isinstance(remotes, dict) else {}
    requested = remote_name or os.environ.get("FEATURIZE_REMOTE") or data.get("default_remote")
    if requested and requested in remotes:
        return _featurize_payload_to_config(
            remotes[requested],
            remote_name=requested,
            root_payload=data,
        )
    if not requested and remotes:
        first_name = sorted(remotes)[0]
        return _featurize_payload_to_config(
            remotes[first_name],
            remote_name=first_name,
            root_payload=data,
        )
    if data.get("ssh") or data.get("host"):
        return _featurize_payload_to_config(
            data,
            remote_name=requested or "default",
            root_payload=data,
        )
    return None


def save_featurize_config(fcfg: FeaturizeConfig):
    data = get_platform_config("featurize")
    payload = _featurize_config_payload(fcfg)
    remote_name = fcfg.remote_name or "default"
    if remote_name == "default" and not data.get("remotes"):
        data.update(payload)
    else:
        data.setdefault("default_remote", remote_name)
        remotes = data.setdefault("remotes", {})
        remotes[remote_name] = payload
    save_platform_config("featurize", data)
    print(f"  配置已保存: {AUTO_COMPUTE_CONFIG.relative_to(ROOT)}#featurize remote={remote_name}")


def get_ssh_config(
    ssh_str: str | None,
    password: str | None = None,
    *,
    remote_name: str | None = None,
) -> SSHConfig:
    remote_name = remote_name or os.environ.get("FEATURIZE_REMOTE")
    saved = load_featurize_config(remote_name)
    env_remote = re.sub(r"\W+", "_", remote_name.upper()) if remote_name else ""
    env_password_key = f"FEATURIZE_PASSWORD_{env_remote}" if env_remote else ""
    password = (
        password
        or (os.environ.get(env_password_key) if env_password_key else None)
        or os.environ.get("FEATURIZE_PASSWORD")
        or os.environ.get("AUTO_COMPUTE_PASSWORD")
    )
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
            default_saved = load_featurize_config(None)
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
            saved = FeaturizeConfig(ssh=cfg, remote_name=remote_name or "default")
        save_featurize_config(saved)
        return cfg
    if saved and saved.ssh.host:
        if password:
            saved.ssh.password = password
            save_featurize_config(saved)
        print(
            f"  使用保存的 SSH 配置: remote={saved.remote_name} "
            f"{saved.ssh.user}@{saved.ssh.host}:{saved.ssh.port}"
        )
        return saved.ssh
    print("[ERROR] 未提供 SSH 连接信息")
    print("  请使用 --remote NAME --ssh 'ssh -p PORT user@HOST' 参数；密码可用 FEATURIZE_PASSWORD 或 --password-stdin 提供")
    sys.exit(1)


# ── 远程命令执行 ──────────────────────────────────────────────────────


def _sshpass_prefix(cfg: SSHConfig) -> list[str]:
    if cfg.password:
        if shutil.which("sshpass"):
            return ["sshpass", "-e"]
        print("[ERROR] 已提供 SSH 密码，但本地未安装 sshpass；请安装 sshpass 或配置 SSH 公钥免密")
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
        "rsync", "-avz", "--progress",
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
    print(f"  请先运行: .venv/bin/python3 agent/skills/compute/featurize/scripts/pack.py pack {target}")
    sys.exit(1)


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
    ssh_exec(cfg, f"mkdir -p {REMOTE_BASE}/code {REMOTE_BASE}/.data/matrix {REMOTE_BASE}/results {REMOTE_BASE}/envs {REMOTE_BASE}/archive",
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

    print(f"\n代码部署完成。下一步: sync.py setup 或 sync.py data")


def do_data(cfg: SSHConfig, target: str):
    """同步 matrix 数据到远端 (rsync, 跟随符号链接)。"""
    load_manifest(target)
    target_dir = _find_target_dir(target)
    if not target_dir:
        sys.exit(1)
    data_dir = target_dir / "cloud_deploy" / "data"

    if not data_dir.exists():
        print("[ERROR] 数据目录不存在，请先 pack")
        sys.exit(1)

    print(f"\n=== 同步 matrix 数据: {target} ===\n")
    print(f"数据源: {data_dir}")
    print(f"远端目标: {REMOTE_BASE}/.data/\n")

    _rsync_with_sshpass(
        cfg,
        str(data_dir) + "/",
        f"{cfg.user}@{cfg.host}:{REMOTE_BASE}/.data/",
        ["-L", "--exclude", "__pycache__"],
    )
    print(f"\n数据同步完成。")


def do_setup(cfg: SSHConfig):
    print(f"\n=== 初始化远端环境 ===\n")
    ssh_exec(cfg, f"cd {REMOTE_BASE} && bash setup.sh")


def do_run(cfg: SSHConfig, target: str, check: bool = True) -> bool:
    print(f"\n=== 执行: {target} ===\n")
    result = ssh_exec(cfg, f"cd {REMOTE_BASE} && bash run.sh",
                      check=check)
    return result.returncode == 0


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
        print("[WARN] 未发现可回收产物。请先用 status --target 检查远端云盘状态。")
        return

    print(f"\n结果回收完成: {local_output.relative_to(ROOT)}")


def do_data_align(cfg: SSHConfig, target: str, dry_run: bool = False):
    """数据对齐: 对比远端 .data/matrix 与目标所需数据，增量同步差异。"""
    manifest = load_manifest(target)
    deps = manifest.get("deps", {})
    matrix_deps = deps.get("matrix_deps", [])

    if not matrix_deps:
        print("[WARN] 目标无 matrix 数据依赖，跳过")
        return

    mode = "预览" if dry_run else "同步"
    print(f"\n=== 数据对齐 ({mode}): {target} ===\n")
    print(f"Matrix 依赖: {len(matrix_deps)} 个\n")

    remote_by_layer = {
        "matrix": set(ssh_ls(cfg, f"{REMOTE_BASE}/.data/matrix/")),
    }

    missing = []
    for dep in matrix_deps:
        layer = dep.get("layer", "matrix")
        name = dep["name"]
        remote_names = remote_by_layer.get(layer, set())
        # matrix 自 2026-07-07 改为目录式单日存储; 必须按本地形态匹配远端同形态,
        # 否则远端遗留的旧扁平 <name>.parquet 会被误判为"已有"而跳过同步。
        if (ROOT / ".data" / layer / name).is_dir():
            present = name in remote_names
        else:
            present = f"{name}.parquet" in remote_names
        if present:
            print(f"  [有] {layer}/{name}")
        else:
            missing.append(dep)
            print(f"  [缺] {layer}/{name} ({dep.get('size_mb', '?')} MB)")

    if not missing:
        print(f"\n所有 matrix 已在远端，无需同步。")
        return

    total_missing = sum(d.get("size_mb", 0) for d in missing)
    print(f"\n缺失: {len(missing)} 个数据依赖, 总计 {total_missing:.0f} MB")

    if dry_run:
        print("(预览模式)")
        return

    by_layer: dict[str, list[dict]] = {}
    for dep in missing:
        by_layer.setdefault(dep.get("layer", "matrix"), []).append(dep)
    for layer, layer_missing in by_layer.items():
        include_args = []
        local_dir = ROOT / ".data" / layer
        for dep in layer_missing:
            name = dep["name"]
            if (local_dir / name).is_dir():
                # 目录形态: 目录自身 + 全部子文件都要显式 include
                include_args.extend(["--include", f"{name}/"])
                include_args.extend(["--include", f"{name}/**"])
            else:
                include_args.extend(["--include", f"{name}.parquet"])
            include_args.extend(["--include", f"{name}.md"])
        include_args.extend(["--exclude", "*"])
        _rsync_with_sshpass(
            cfg,
            str(local_dir) + "/",
            f"{cfg.user}@{cfg.host}:{REMOTE_BASE}/.data/{layer}/",
            include_args,
        )
    print(f"\n对齐完成: 已同步 {len(missing)} 个数据依赖")


def do_status(cfg: SSHConfig, target: str | None = None):
    print(f"\n=== 远端状态 ===\n")
    ssh_exec(cfg, f"""
echo "--- GPU ---"
nvidia-smi --query-gpu=name,memory.total,memory.used,utilization.gpu --format=csv 2>/dev/null || echo "No GPU"
echo ""
echo "--- 磁盘 ---"
df -h /home/featurize/work/ 2>/dev/null || df -h /
echo ""
echo "--- 工作目录 ---"
du -sh {REMOTE_BASE}/* 2>/dev/null || echo "目录不存在"
echo ""
echo "--- Matrix 数据 ---"
find {REMOTE_BASE}/.data/matrix -maxdepth 1 -mindepth 1 \\( -type d -o -name '*.parquet' \\) 2>/dev/null | wc -l | xargs -I{{}} echo "{{}} 个 matrix"
echo ""
echo "--- 进程 ---"
ps aux | grep python | grep -v grep || echo "无 Python 进程"
""")

    if not target:
        return

    manifest = load_manifest(target)
    deps = manifest.get("deps", {})
    round_dir = deps.get("round_dir", "")
    remote_round = f"{REMOTE_BASE}/code/{round_dir}" if round_dir else ""
    results_remote = f"{REMOTE_BASE}/results/{target}"

    print(f"\n=== 目标持久状态: {target} ===\n")
    if not remote_round:
        print("[WARN] manifest 无 round_dir，无法检查 rounds 事实源")
        return

    ssh_exec(cfg, f"""
echo "--- results/ ---"
test -d {results_remote} && find {results_remote} -maxdepth 2 -type f | head -80 || echo "NO_RESULTS"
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


def do_full(cfg: SSHConfig, target: str, include_cache: bool = False):
    """全流程: deploy → setup → [upload-cache] → data-align → run → collect。"""
    print(f"\n{'='*60}")
    print(f"全流程执行: {target}")
    print(f"{'='*60}\n")

    do_deploy(cfg, target)
    do_setup(cfg)
    if include_cache:
        do_upload_cache(cfg, target)
    do_data_align(cfg, target)
    run_ok = do_run(cfg, target, check=False)
    do_collect(cfg, target)
    if not run_ok:
        print("\n[WARN] 远端 run.sh 退出非 0；核心产物已尝试回收，请查看日志定位收尾/训练错误。")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"全流程完成!")
    print(f"{'='*60}")


def do_handoff(cfg: SSHConfig, target: str,
               threshold_mb: float = _CACHE_UPLOAD_THRESHOLD_MB):
    """一键 handoff: 打包 → deploy → setup → upload-cache → data-align → run → collect。"""
    print(f"\n{'='*60}")
    print(f"Handoff: {target} → Featurize")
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
    run_ok = do_run(cfg, target, check=False)

    print("\n[Handoff] 回收结果...")
    do_collect(cfg, target)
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
    _password_help = "从 stdin 读取 SSH 密码并保存到 config/auto_compute.yaml#featurize"

    def add_ssh_args(p: argparse.ArgumentParser):
        p.add_argument("--remote", help="Featurize 远端别名，如 nvda40901、nvda40902；默认读取 featurize.default_remote")
        p.add_argument("--ssh", help=_ssh_help)
        p.add_argument("--password-stdin", action="store_true", help=_password_help)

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

    p_collect = sub.add_parser("collect", help="回收远端结果")
    add_ssh_args(p_collect)
    p_collect.add_argument("--target", "-t", required=True)

    p_status = sub.add_parser("status", help="查看远端状态")
    add_ssh_args(p_status)
    p_status.add_argument("--target", "-t", help="可选: 检查目标 rounds/results 持久状态")

    p_probe = sub.add_parser("probe", help="检查远端云盘持久状态")
    add_ssh_args(p_probe)
    p_probe.add_argument("--target", "-t", required=True)

    p_ucache = sub.add_parser("upload-cache", help="上传 _cache 中间产物")
    add_ssh_args(p_ucache)
    p_ucache.add_argument("--target", "-t", required=True)
    p_ucache.add_argument("--threshold", type=float,
                          default=_CACHE_UPLOAD_THRESHOLD_MB)

    p_full = sub.add_parser("full", help="全流程")
    add_ssh_args(p_full)
    p_full.add_argument("--target", "-t", required=True)
    p_full.add_argument("--include-cache", action="store_true")

    p_handoff = sub.add_parser("handoff", help="一键 handoff")
    add_ssh_args(p_handoff)
    p_handoff.add_argument("--target", "-t", required=True)
    p_handoff.add_argument("--threshold", type=float,
                           default=_CACHE_UPLOAD_THRESHOLD_MB)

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
        do_run(cfg, args.target)
    elif args.command == "collect":
        do_collect(cfg, args.target)
    elif args.command == "upload-cache":
        do_upload_cache(cfg, args.target, threshold_mb=args.threshold)
    elif args.command == "status":
        do_status(cfg, target=args.target)
    elif args.command == "probe":
        do_status(cfg, target=args.target)
    elif args.command == "full":
        do_full(cfg, args.target, include_cache=args.include_cache)
    elif args.command == "handoff":
        do_handoff(cfg, args.target, threshold_mb=args.threshold)


if __name__ == "__main__":
    main()
