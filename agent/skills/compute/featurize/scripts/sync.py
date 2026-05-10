"""
云GPU同步工具 — 通过 SSH 部署代码、执行策略、回收结果。

用法:
    # 部署代码到远端
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py deploy \
        --strategy minute_factor_overnight

    # 数据对齐（增量同步差异数据）
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py data-align \
        --strategy minute_factor_overnight [--dry-run]

    # 同步数据（rsync 全量）
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py data \
        --strategy minute_factor_overnight

    # 远程执行策略
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py run \
        --strategy minute_factor_overnight --step model

    # 回收结果
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py collect \
        --strategy minute_factor_overnight

    # 全流程（deploy + setup + data-align + run + collect）
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py full \
        --strategy minute_factor_overnight --step model

    # SSH 信息随时可通过 --ssh 参数更新
    .venv/bin/python3 skills/compute-featurize/scripts/sync.py status \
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

ROOT = Path(__file__).resolve().parents[3]
REMOTE_BASE = "/home/featurize/work/alchemist"

# 配置文件路径
_CFG_PATH = ROOT / "config" / "featurize.yaml"
_OLD_CFG_PATH = ROOT / "config" / "featurize_ssh.yaml"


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
    def scp_prefix(self) -> list[str]:
        return ["scp", "-P", str(self.port)]

    @property
    def rsync_ssh(self) -> str:
        return f"ssh -p {self.port}"

    @property
    def remote_prefix(self) -> str:
        return f"{self.user}@{self.host}"


@dataclass
class FeaturizeConfig:
    """Featurize 云平台完整配置。"""
    ssh: SSHConfig
    api_token: str = ""
    user_id: str = ""
    dataset_uuid: str = ""


def parse_ssh_string(ssh_str: str) -> SSHConfig:
    """解析 SSH 命令字符串: 'ssh -p 12345 root@host.com'"""
    port = 22
    port_match = re.search(r'-p\s+(\d+)', ssh_str)
    if port_match:
        port = int(port_match.group(1))

    user_host_match = re.search(r'(\w+)@([\w\.\-]+)', ssh_str)
    if not user_host_match:
        print(f"[ERROR] 无法解析 SSH 命令: {ssh_str}")
        print(f"  期望格式: ssh -p PORT user@host")
        sys.exit(1)

    return SSHConfig(
        host=user_host_match.group(2),
        port=port,
        user=user_host_match.group(1),
    )


def _migrate_old_config() -> dict | None:
    """如果旧版 featurize_ssh.yaml 存在，迁移到新格式。"""
    if not _OLD_CFG_PATH.exists():
        return None
    try:
        import yaml
        with open(_OLD_CFG_PATH) as f:
            old = yaml.safe_load(f)
        new_data = {
            "api_token": "",
            "user_id": "",
            "dataset_uuid": "",
            "ssh": {
                "host": old.get("host", ""),
                "port": old.get("port", 22),
                "user": old.get("user", "root"),
                "password": old.get("password", ""),
            },
        }
        _OLD_CFG_PATH.unlink()
        print(f"  已迁移旧配置 featurize_ssh.yaml → featurize.yaml")
        return new_data
    except Exception:
        return None


def load_featurize_config() -> FeaturizeConfig | None:
    """加载 Featurize 完整配置。优先新格式，兼容旧格式自动迁移。"""
    import yaml

    data = None
    if _CFG_PATH.exists():
        with open(_CFG_PATH) as f:
            data = yaml.safe_load(f) or {}
    else:
        data = _migrate_old_config()

    if not data:
        return None

    ssh_data = data.get("ssh", data)  # 兼容旧格式（ssh 字段在顶层）
    ssh = SSHConfig(
        host=ssh_data.get("host", ""),
        port=ssh_data.get("port", 22),
        user=ssh_data.get("user", "root"),
        password=ssh_data.get("password"),
    )
    return FeaturizeConfig(
        ssh=ssh,
        api_token=data.get("api_token", ""),
        user_id=data.get("user_id", ""),
        dataset_uuid=data.get("dataset_uuid", ""),
    )


def save_featurize_config(fcfg: FeaturizeConfig):
    """保存 Featurize 完整配置到 config/featurize.yaml。"""
    lines = [
        "# Featurize 云平台配置 (自动生成, gitignored)",
        "",
        "# API 凭证 (在实例内获取: cat /etc/featurize_token.txt, echo $FEATURIZE_USER_ID)",
        f'api_token: "{fcfg.api_token}"',
        f'user_id: "{fcfg.user_id}"',
        "",
        "# 当前数据集 (featurize dataset download <uuid>)",
        f'dataset_uuid: "{fcfg.dataset_uuid}"',
        "",
        "# SSH 连接 (动态, 每次开机从 Featurize 面板获取)",
        "ssh:",
        f'  host: "{fcfg.ssh.host}"',
        f"  port: {fcfg.ssh.port}",
        f'  user: "{fcfg.ssh.user}"',
    ]
    if fcfg.ssh.password:
        lines.append(f'  password: "{fcfg.ssh.password}"')
    lines.append("")
    _CFG_PATH.write_text("\n".join(lines))
    print(f"  配置已保存: {_CFG_PATH.relative_to(ROOT)}")


def get_ssh_config(ssh_str: str | None) -> SSHConfig:
    """获取 SSH 配置：优先命令行参数，其次配置文件。"""
    saved = load_featurize_config()
    if ssh_str:
        cfg = parse_ssh_string(ssh_str)
        if saved:
            if not cfg.password and saved.ssh.password:
                cfg.password = saved.ssh.password
            saved.ssh = cfg
        else:
            saved = FeaturizeConfig(ssh=cfg)
        save_featurize_config(saved)
        return cfg
    if saved and saved.ssh.host:
        print(f"  使用保存的 SSH 配置: {saved.ssh.user}@{saved.ssh.host}:{saved.ssh.port}")
        return saved.ssh
    print("[ERROR] 未提供 SSH 连接信息")
    print("  请使用 --ssh 'ssh -p PORT root@HOST' 参数")
    print("  或编辑 config/featurize.yaml")
    sys.exit(1)


# ── 远程命令执行 ──────────────────────────────────────────────────────

def _sshpass_prefix(cfg: SSHConfig) -> list[str]:
    """如果有密码且 sshpass 可用，返回 sshpass 前缀。"""
    if cfg.password and shutil.which("sshpass"):
        return ["sshpass", "-p", cfg.password]
    return []


def ssh_exec(cfg: SSHConfig, cmd: str, check: bool = True, stream: bool = True) -> subprocess.CompletedProcess:
    """通过 SSH 执行远程命令。"""
    full_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        cmd,
    ]
    if stream:
        result = subprocess.run(full_cmd, check=check)
    else:
        result = subprocess.run(full_cmd, capture_output=True, text=True, check=check)
    return result


def scp_upload(cfg: SSHConfig, local: str, remote: str):
    """上传文件到远端。优先 ssh pipe (兼容性好), 回退 scp。"""
    # ssh pipe 方式：cat local | ssh 'cat > remote'
    ssh_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        f"cat > {remote}",
    ]
    with open(local, "rb") as f:
        subprocess.run(ssh_cmd, stdin=f, check=True)


def scp_download(cfg: SSHConfig, remote: str, local: str):
    """从远端下载文件/目录。"""
    # 用 ssh + tar 下载目录
    ssh_cmd = _sshpass_prefix(cfg) + [
        "ssh", "-p", str(cfg.port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "ConnectTimeout=10",
        f"{cfg.user}@{cfg.host}",
        f"tar cf - -C $(dirname {remote}) $(basename {remote}) 2>/dev/null",
    ]
    os.makedirs(local, exist_ok=True)
    result = subprocess.run(ssh_cmd, capture_output=True)
    if result.returncode == 0 and result.stdout:
        tar_proc = subprocess.run(
            ["tar", "xf", "-", "-C", local],
            input=result.stdout, check=True
        )
    else:
        # 回退: 单文件下载
        ssh_cmd[-1] = f"cat {remote}"
        result = subprocess.run(ssh_cmd, capture_output=True, check=True)
        local_path = Path(local)
        if local_path.is_dir():
            local_path = local_path / Path(remote).name
        local_path.write_bytes(result.stdout)


def rsync_upload(cfg: SSHConfig, local_dir: str, remote_dir: str, exclude: list[str] | None = None):
    """rsync 增量同步目录到远端。"""
    cmd = [
        "rsync", "-avz", "--progress",
        "-e", f"ssh -p {cfg.port} -o StrictHostKeyChecking=no",
    ]
    if exclude:
        for ex in exclude:
            cmd.extend(["--exclude", ex])
    cmd.extend([
        local_dir.rstrip("/") + "/",
        f"{cfg.user}@{cfg.host}:{remote_dir}/",
    ])
    subprocess.run(cmd, check=True)


def _rsync_with_sshpass(cfg: SSHConfig, src: str, dst: str,
                        extra_args: list[str] | None = None) -> subprocess.CompletedProcess:
    """带密码认证的 rsync（通过 SSHPASS 环境变量）。"""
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
    """SSH 列出远端目录内容，返回文件/目录名列表。"""
    result = ssh_exec(cfg, f"ls -1 {remote_path} 2>/dev/null", check=False, stream=False)
    if result.returncode != 0 or not result.stdout:
        return []
    return [line.strip() for line in result.stdout.strip().split("\n") if line.strip()]


# ── 数据分类 & 增量对齐 ─────────────────────────────────────────────────

_YEAR_RE = re.compile(r"^\d{4}\.parquet$")


def classify_dataset(entries: list[str]) -> str:
    """根据远端目录内容判断数据集分区类型。

    Returns:
        "year_ts"          — 年度分区时序 (1990.parquet ~ 2025.parquet)
        "nested"           — 嵌套目录结构 (如 fininfo/bs/MRQ/)
        "snapshot"         — 快照 (basicinfo.parquet, classification.parquet)
        "code_partitioned" — 按标的分区 (000001.SZ.parquet)
    """
    parquets = [e for e in entries if e.endswith(".parquet")]
    # 排除 README.md 等文档文件后看目录
    dirs = [e for e in entries if "." not in e and e not in ("README.md",)]
    year_files = [p for p in parquets if _YEAR_RE.match(p)]

    if len(year_files) >= 3:
        return "year_ts"
    elif dirs and not parquets:
        return "nested"
    elif len(parquets) <= 5 and not year_files:
        return "snapshot"
    else:
        return "code_partitioned"


def _compute_year_ts_delta(local_files: list[str], remote_files: list[str]) -> list[str]:
    """计算年度时序数据的增量同步文件列表。

    策略: 同步缺失文件 + 刷新最近 2 年（当前年 + 去年）。
    """
    current_year = datetime.now().year
    refresh_years = {f"{current_year}.parquet", f"{current_year - 1}.parquet"}

    local_parquets = {f for f in local_files if f.endswith(".parquet")}
    remote_parquets = {f for f in remote_files if f.endswith(".parquet")}

    missing = local_parquets - remote_parquets
    stale = refresh_years & local_parquets

    return sorted(missing | stale)


def _rsync_specific_files(cfg: SSHConfig, local_dir: str, remote_dir: str,
                          files: list[str]):
    """rsync 仅同步指定文件到远端。"""
    if not files:
        return
    args = []
    for f in files:
        args.extend(["--include", f])
    args.extend(["--include", "README.md", "--exclude", "*"])
    _rsync_with_sshpass(cfg, local_dir.rstrip("/") + "/", f"{cfg.user}@{cfg.host}:{remote_dir}/", args)


def _align_single_dataset(cfg: SSHConfig, local_path: str, remote_path: str,
                           dry_run: bool = False) -> dict:
    """对齐单个数据集，返回对齐报告。"""
    local_dir = Path(local_path)
    if not local_dir.exists():
        return {"status": "skip", "reason": "本地不存在"}

    local_entries = [f.name for f in local_dir.iterdir()] if local_dir.is_dir() else []
    remote_entries = ssh_ls(cfg, remote_path)

    report = {"local_files": len(local_entries), "remote_files": len(remote_entries)}

    if not remote_entries:
        # 远端目录不存在或为空 → 全量同步
        report["action"] = "full_sync"
        report["reason"] = "远端缺失"
        if not dry_run:
            ssh_exec(cfg, f"mkdir -p {remote_path}", stream=False)
            _rsync_with_sshpass(
                cfg,
                str(local_dir).rstrip("/") + "/",
                f"{cfg.user}@{cfg.host}:{remote_path}/",
                ["--exclude", "__pycache__", "--exclude", "*.pyc"],
            )
        return report

    dtype = classify_dataset(remote_entries)
    report["type"] = dtype

    if dtype == "year_ts":
        delta = _compute_year_ts_delta(local_entries, remote_entries)
        report["action"] = "delta_sync"
        report["delta_files"] = delta
        if delta and not dry_run:
            _rsync_specific_files(cfg, str(local_dir), remote_path, delta)

    elif dtype == "nested":
        # 递归处理子目录
        sub_reports = {}
        local_dirs = [d.name for d in local_dir.iterdir() if d.is_dir()]
        for sub in local_dirs:
            sub_report = _align_single_dataset(
                cfg,
                str(local_dir / sub),
                f"{remote_path}/{sub}",
                dry_run=dry_run,
            )
            if sub_report.get("action") and sub_report["action"] != "skip":
                sub_reports[sub] = sub_report
        report["action"] = "nested"
        report["sub_dirs"] = sub_reports

    elif dtype == "snapshot":
        # 快照: rsync 全量覆盖（体积小）
        report["action"] = "full_sync"
        report["reason"] = "快照类型"
        if not dry_run:
            _rsync_with_sshpass(
                cfg,
                str(local_dir).rstrip("/") + "/",
                f"{cfg.user}@{cfg.host}:{remote_path}/",
                ["--exclude", "__pycache__"],
            )

    else:  # code_partitioned
        # 按标的分区: rsync 增量（rsync 天然处理 delta）
        report["action"] = "rsync_delta"
        if not dry_run:
            _rsync_with_sshpass(
                cfg,
                str(local_dir).rstrip("/") + "/",
                f"{cfg.user}@{cfg.host}:{remote_path}/",
                ["--exclude", "__pycache__", "--exclude", "*.pyc"],
            )

    return report


# ── 操作实现 ──────────────────────────────────────────────────────────

def load_manifest(strategy: str) -> dict:
    """加载打包清单。"""
    manifest_path = ROOT / ".source" / "cloud_deploy" / strategy / "manifest.json"
    if not manifest_path.exists():
        print(f"[ERROR] 未找到部署包: {manifest_path}")
        print(f"  请先运行: .venv/bin/python3 skills/compute-featurize/scripts/pack.py pack {strategy}")
        sys.exit(1)
    return json.loads(manifest_path.read_text())


def do_deploy(cfg: SSHConfig, strategy: str):
    """部署代码到远端。"""
    deploy_dir = ROOT / ".source" / "cloud_deploy" / strategy
    manifest = load_manifest(strategy)

    print(f"\n=== 部署代码: {strategy} ===\n")

    # 1. 创建远端目录
    print("[1/4] 创建远端目录...")
    ssh_exec(cfg, f"mkdir -p {REMOTE_BASE}/code {REMOTE_BASE}/.cache {REMOTE_BASE}/results", stream=False)

    # 2. 上传代码包 + 脚本
    print("[2/4] 上传代码包...")
    scp_upload(cfg, str(deploy_dir / "code.tar.gz"), f"{REMOTE_BASE}/code.tar.gz")

    print("[3/4] 上传启动脚本...")
    scp_upload(cfg, str(deploy_dir / "setup.sh"), f"{REMOTE_BASE}/setup.sh")
    scp_upload(cfg, str(deploy_dir / "run.sh"), f"{REMOTE_BASE}/run.sh")

    # 3. 远端解压 + 配置
    print("[4/4] 远端解压...")
    ssh_exec(cfg, f"cd {REMOTE_BASE} && tar xzf code.tar.gz -C code/ && ls code/", stream=True)

    # 上传远端 settings.yaml
    settings_local = deploy_dir / "code" / "config" / "settings.yaml"
    if settings_local.exists():
        ssh_exec(cfg, f"mkdir -p {REMOTE_BASE}/code/config", stream=False)
        scp_upload(cfg, str(settings_local), f"{REMOTE_BASE}/code/config/settings.yaml")

    print(f"\n代码部署完成。")
    print(f"下一步: 同步数据 (.venv/bin/python3 ... sync.py data ...)")


def do_data(cfg: SSHConfig, strategy: str):
    """同步数据到远端（rsync 增量）。"""
    manifest = load_manifest(strategy)
    data_dir = ROOT / ".source" / "cloud_deploy" / strategy / "data" / "cache"

    if not data_dir.exists():
        print("[ERROR] 数据目录不存在，请先 pack")
        sys.exit(1)

    print(f"\n=== 同步数据: {strategy} ===\n")
    print(f"数据源: {data_dir}")
    print(f"远端目标: {REMOTE_BASE}/.cache/\n")

    # 使用 rsync 同步（跟随符号链接）
    # sshpass 必须包装整个 rsync，而非嵌入 -e 参数
    rsync_cmd = [
        "rsync", "-avzL", "--progress",
        "-e", f"ssh -p {cfg.port} -o StrictHostKeyChecking=no",
        "--exclude", "__pycache__",
        "--exclude", "*.pyc",
        str(data_dir) + "/",
        f"{cfg.user}@{cfg.host}:{REMOTE_BASE}/.cache/",
    ]
    # 密码认证: 通过 SSHPASS 环境变量传递（比命令行参数更安全）
    env = os.environ.copy()
    if cfg.password and shutil.which("sshpass"):
        rsync_cmd = ["sshpass", "-e"] + rsync_cmd
        env["SSHPASS"] = cfg.password
    print(f"执行: rsync -avzL ... -> {rsync_cmd[-1]}\n")
    subprocess.run(rsync_cmd, check=True, env=env)

    print(f"\n数据同步完成。")


def do_setup(cfg: SSHConfig):
    """远端执行环境初始化。"""
    print(f"\n=== 初始化远端环境 ===\n")
    ssh_exec(cfg, f"cd {REMOTE_BASE} && bash setup.sh")


def do_run(cfg: SSHConfig, strategy: str, step: str | None = None):
    """远端执行策略。"""
    print(f"\n=== 执行策略: {strategy} (step={step or 'all'}) ===\n")
    step_arg = step or "all"
    ssh_exec(cfg, f"cd {REMOTE_BASE} && bash run.sh {step_arg}")


def do_collect(cfg: SSHConfig, strategy: str):
    """回收远端结果。"""
    manifest = load_manifest(strategy)
    deps = manifest["deps"]

    print(f"\n=== 回收结果: {strategy} ===\n")

    # 目标：拉回到本地策略 _cache 目录
    cache_dir = deps.get("cache_dir")
    if cache_dir:
        local_cache = ROOT / cache_dir
    else:
        local_cache = ROOT / deps["strategy_dir"] / "exploration" / "_cache"
    local_cache.mkdir(parents=True, exist_ok=True)

    results_remote = f"{REMOTE_BASE}/results/{strategy}"

    # 先检查远端有什么
    print("检查远端结果...")
    result = ssh_exec(cfg, f"ls -lh {results_remote}/ 2>/dev/null || echo 'NO_RESULTS'", stream=False)
    if "NO_RESULTS" in (result.stdout or ""):
        print("[WARN] 远端无结果文件")
        return

    print(result.stdout)

    # 下载结果
    print(f"\n下载结果到: {local_cache.relative_to(ROOT)}")
    scp_download(cfg, f"{results_remote}/", str(local_cache))

    # 也尝试拉回策略 _cache 下的最新产出
    if cache_dir:
        remote_cache = f"{REMOTE_BASE}/code/{cache_dir}"
        print(f"\n同步远端策略缓存: {remote_cache}")
        cmd = [
            "rsync", "-avz", "--progress",
            "-e", f"ssh -p {cfg.port} -o StrictHostKeyChecking=no",
            "--include", "*.parquet",
            "--include", "*.csv",
            "--include", "*.json",
            "--include", "*.pkl",
            "--exclude", "*",
            f"{cfg.user}@{cfg.host}:{remote_cache}/",
            str(local_cache) + "/",
        ]
        subprocess.run(cmd, check=True)

    print(f"\n结果回收完成: {local_cache.relative_to(ROOT)}")
    print(f"本地文件:")
    for f in sorted(local_cache.iterdir()):
        if f.is_file():
            size = f.stat().st_size / (1024 * 1024)
            print(f"  {f.name} ({size:.1f} MB)")


def do_data_align(cfg: SSHConfig, strategy: str, dry_run: bool = False):
    """数据对齐：对比远端 .cache 与策略所需数据，增量同步差异。

    前提: 远端已通过 `featurize dataset download <uuid>` 恢复了基础 .cache 快照。
    此命令仅同步快照之后新增/变更的数据。
    """
    manifest = load_manifest(strategy)
    deps = manifest.get("deps", {})
    data_deps = deps.get("data_deps", [])

    if not data_deps:
        print("[WARN] 策略无数据依赖，跳过对齐")
        return

    mode = "预览" if dry_run else "同步"
    print(f"\n=== 数据对齐 ({mode}): {strategy} ===\n")
    print(f"数据依赖: {len(data_deps)} 个数据集\n")

    results = {}
    for dep in data_deps:
        dep_path = dep["path"]  # e.g., ".cache/gild/cn_eq_stock_quote_1d"
        local_path = str(ROOT / dep_path)
        remote_path = f"{REMOTE_BASE}/{dep_path}"

        print(f"  检查 {dep_path} ({dep.get('size_mb', '?')} MB)...")
        try:
            report = _align_single_dataset(cfg, local_path, remote_path, dry_run=dry_run)
            results[dep_path] = report

            action = report.get("action", "skip")
            if action == "skip":
                print(f"    跳过: {report.get('reason', '无需操作')}")
            elif action == "delta_sync":
                delta = report.get("delta_files", [])
                print(f"    增量同步: {len(delta)} 个文件 {delta[:5]}{'...' if len(delta) > 5 else ''}")
            elif action == "full_sync":
                print(f"    全量同步: {report.get('reason', '')}")
            elif action == "nested":
                subs = report.get("sub_dirs", {})
                print(f"    嵌套目录: {len(subs)} 个子目录需同步")
            elif action == "rsync_delta":
                print(f"    rsync 增量: 本地{report['local_files']}文件 vs 远端{report['remote_files']}文件")
        except Exception as e:
            print(f"    [ERROR] {e}")
            results[dep_path] = {"status": "error", "error": str(e)}

    # 汇总
    actions = [r.get("action", "skip") for r in results.values()]
    synced = sum(1 for a in actions if a not in ("skip", None))
    print(f"\n{'─'*40}")
    print(f"对齐完成: {len(data_deps)} 个数据集, {synced} 个需同步")
    if dry_run:
        print(f"(预览模式，未执行实际同步)")
    print()


def do_status(cfg: SSHConfig):
    """查看远端状态。"""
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
echo "--- 进程 ---"
ps aux | grep python | grep -v grep || echo "无 Python 进程"
""")


# ── _cache 上传策略 ──────────────────────────────────────────────────

# 文件分类: 哪些值得上传（训练代价高），哪些不值得（可快速重算）
# 模型权重/训练日志: 训练代价极高，即使文件小也必须上传
_ALWAYS_UPLOAD_PATTERNS = {"model_", "optuna_", "train_log", "checkpoint", ".pth", ".pkl"}
# 大型中间因子: GPU 重算通常比上传快（数据已在远端），超阈值则跳过
_RECOMPUTABLE_PATTERNS = {"factor_", "signal_", "pred_", "panel", "vwap_"}

# 默认阈值: 超过此大小的可重算文件，让远端重算而非上传
_CACHE_UPLOAD_THRESHOLD_MB = 200


def _classify_cache_file(name: str, size_mb: float, threshold_mb: float) -> str:
    """判断 _cache 文件应该上传还是让远端重算。

    Returns: "upload" | "skip" | "upload_small"
    """
    name_lower = name.lower()

    # 模型权重/训练产物: 无论大小都上传（训练代价极高）
    if any(p in name_lower for p in _ALWAYS_UPLOAD_PATTERNS):
        return "upload"

    # JSON/CSV 元数据: 通常很小，直接上传
    if name.endswith((".json", ".csv")):
        return "upload"

    # 大型因子/信号 parquet: 按阈值判断
    if any(p in name_lower for p in _RECOMPUTABLE_PATTERNS):
        if size_mb > threshold_mb:
            return "skip"  # 远端 GPU 重算更快
        return "upload_small"

    # 其他文件: 小文件上传，大文件跳过
    if size_mb > threshold_mb:
        return "skip"
    return "upload_small"


def do_upload_cache(cfg: SSHConfig, strategy: str,
                    threshold_mb: float = _CACHE_UPLOAD_THRESHOLD_MB):
    """上传策略 _cache 中间产物到远端，智能判断上传 vs 远端重算。

    逻辑:
    - 模型权重/训练日志: 无论大小都上传（训练代价极高）
    - 因子/信号 parquet: 超过阈值的跳过（远端 GPU 重算更快）
    - 小文件/元数据: 直接上传
    """
    manifest = load_manifest(strategy)
    deps = manifest.get("deps", {})
    cache_dir = deps.get("cache_dir")

    if not cache_dir:
        print("[WARN] 策略无 _cache 目录定义，跳过")
        return

    local_cache = ROOT / cache_dir
    if not local_cache.exists() or not any(local_cache.iterdir()):
        print(f"[INFO] 本地 _cache 为空: {cache_dir}，跳过上传")
        return

    remote_cache = f"{REMOTE_BASE}/code/{cache_dir}"
    print(f"\n=== 上传策略 _cache 中间产物 ===\n")
    print(f"  本地: {local_cache.relative_to(ROOT)}")
    print(f"  远端: {remote_cache}")
    print(f"  上传阈值: {threshold_mb:.0f} MB (超过此大小的可重算文件让远端重算)\n")

    # 分类文件
    all_files = [f for f in local_cache.iterdir()
                 if f.is_file() and f.suffix in (".parquet", ".csv", ".json", ".pkl", ".pth")]
    to_upload = []
    to_skip = []

    for f in all_files:
        size_mb = f.stat().st_size / (1024 * 1024)
        decision = _classify_cache_file(f.name, size_mb, threshold_mb)
        if decision == "skip":
            to_skip.append((f, size_mb))
        else:
            to_upload.append((f, size_mb, decision))

    # 报告
    upload_total = sum(s for _, s, _ in to_upload)
    skip_total = sum(s for _, s in to_skip)

    for f, size_mb, reason in to_upload:
        tag = "模型/训练" if reason == "upload" else "小文件"
        print(f"  [上传] {f.name} ({size_mb:.1f} MB) — {tag}")
    for f, size_mb in to_skip:
        print(f"  [跳过] {f.name} ({size_mb:.1f} MB) — 远端重算更快")

    print(f"\n  上传: {len(to_upload)} 文件 ({upload_total:.1f} MB)")
    print(f"  跳过: {len(to_skip)} 文件 ({skip_total:.1f} MB，远端重算)")

    if not to_upload:
        print("  无需上传的文件")
        return

    # 执行上传: 使用 include 过滤只传需要的文件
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
    print(f"\n  _cache 上传完成 ({upload_total:.1f} MB)")


def do_full(cfg: SSHConfig, strategy: str, step: str | None = None,
            include_cache: bool = False):
    """全流程：deploy → setup → [upload-cache] → data-align → run → collect。"""
    print(f"\n{'='*60}")
    print(f"全流程执行: {strategy}")
    if include_cache:
        print(f"  (含本地 _cache 中间产物)")
    print(f"{'='*60}\n")

    do_deploy(cfg, strategy)
    do_setup(cfg)
    if include_cache:
        do_upload_cache(cfg, strategy)
    do_data_align(cfg, strategy)
    do_run(cfg, strategy, step)
    do_collect(cfg, strategy)

    print(f"\n{'='*60}")
    print(f"全流程完成!")
    print(f"{'='*60}")


def do_handoff(cfg: SSHConfig, strategy: str, step: str,
               threshold_mb: float = _CACHE_UPLOAD_THRESHOLD_MB):
    """一键 handoff: 将策略的某个计算步骤委托给 Featurize 执行。

    专为 auto-quant 中途移交设计:
    1. pack 策略（含 _cache 中间产物）
    2. deploy 代码到远端
    3. setup 远端环境（含自动数据集恢复）
    4. 智能上传 _cache（模型权重必传，大型因子让远端重算）
    5. data-align 增量同步策略所需数据
    6. run 指定步骤
    7. collect 回收结果到本地 _cache
    """
    print(f"\n{'='*60}")
    print(f"Handoff: {strategy} → Featurize (step={step})")
    print(f"{'='*60}\n")

    # 1. 重新打包（确保最新代码 + 带上 _cache）
    print("[Handoff 1/5] 打包策略...")
    pack_script = ROOT / "skills" / "compute-featurize" / "scripts" / "pack.py"
    subprocess.run(
        [sys.executable, str(pack_script), "pack", strategy, "--include-cache"],
        cwd=str(ROOT), check=True,
    )

    # 2-3. deploy + setup（setup 内含数据集自动恢复）
    print("\n[Handoff 2/5] 部署代码 + 初始化环境...")
    do_deploy(cfg, strategy)
    do_setup(cfg)

    # 4. 智能上传 _cache（根据阈值判断上传 vs 远端重算）
    print("\n[Handoff 3/5] 智能上传 _cache...")
    do_upload_cache(cfg, strategy, threshold_mb=threshold_mb)

    # 5. 数据对齐
    print("\n[Handoff 4/5] 数据对齐...")
    do_data_align(cfg, strategy)

    # 6. 执行指定步骤
    print(f"\n[Handoff 5/5] 远端执行: --step {step}")
    do_run(cfg, strategy, step)

    # 7. 回收结果
    print("\n[Handoff] 回收结果...")
    do_collect(cfg, strategy)

    print(f"\n{'='*60}")
    print(f"Handoff 完成! 结果已回收到本地 _cache")
    print(f"可继续本地分析流程")
    print(f"{'='*60}")


# ── CLI ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="云GPU同步工具")
    sub = parser.add_subparsers(dest="command", required=True)

    # 公共参数
    _ssh_help = "SSH 命令 (如: 'ssh -p 12345 root@host.com')"

    # deploy
    p_deploy = sub.add_parser("deploy", help="部署代码到远端")
    p_deploy.add_argument("--ssh", help=_ssh_help)
    p_deploy.add_argument("--strategy", "-s", required=True)

    # data
    p_data = sub.add_parser("data", help="同步数据到远端 (全量 rsync)")
    p_data.add_argument("--ssh", help=_ssh_help)
    p_data.add_argument("--strategy", "-s", required=True)

    # data-align
    p_align = sub.add_parser("data-align", help="数据对齐 (增量同步差异)")
    p_align.add_argument("--ssh", help=_ssh_help)
    p_align.add_argument("--strategy", "-s", required=True)
    p_align.add_argument("--dry-run", action="store_true", help="预览模式，只报告不同步")

    # setup
    p_setup = sub.add_parser("setup", help="远端环境初始化")
    p_setup.add_argument("--ssh", help=_ssh_help)

    # run
    p_run = sub.add_parser("run", help="远端执行策略")
    p_run.add_argument("--ssh", help=_ssh_help)
    p_run.add_argument("--strategy", "-s", required=True)
    p_run.add_argument("--step", choices=["factors", "model", "backtest", "train", "predict", "all"])

    # collect
    p_collect = sub.add_parser("collect", help="回收远端结果")
    p_collect.add_argument("--ssh", help=_ssh_help)
    p_collect.add_argument("--strategy", "-s", required=True)

    # status
    p_status = sub.add_parser("status", help="查看远端状态")
    p_status.add_argument("--ssh", help=_ssh_help)

    # upload-cache
    p_ucache = sub.add_parser("upload-cache", help="上传策略 _cache 中间产物到远端")
    p_ucache.add_argument("--ssh", help=_ssh_help)
    p_ucache.add_argument("--strategy", "-s", required=True)
    p_ucache.add_argument("--threshold", type=float, default=_CACHE_UPLOAD_THRESHOLD_MB,
                          help=f"可重算文件的上传阈值 MB (默认 {_CACHE_UPLOAD_THRESHOLD_MB}，超过则让远端重算)")

    # full
    p_full = sub.add_parser("full", help="全流程执行 (deploy+setup+data-align+run+collect)")
    p_full.add_argument("--ssh", help=_ssh_help)
    p_full.add_argument("--strategy", "-s", required=True)
    p_full.add_argument("--step", choices=["factors", "model", "backtest", "train", "predict", "all"])
    p_full.add_argument("--include-cache", action="store_true",
                        help="上传本地 _cache 中间产物（中途 handoff 时使用）")

    # handoff
    p_handoff = sub.add_parser("handoff",
                               help="一键 handoff: 打包+部署+上传中间产物+执行+回收")
    p_handoff.add_argument("--ssh", help=_ssh_help)
    p_handoff.add_argument("--strategy", "-s", required=True)
    p_handoff.add_argument("--step", required=True,
                           choices=["factors", "model", "backtest", "train", "predict"],
                           help="要委托给 Featurize 执行的步骤")
    p_handoff.add_argument("--threshold", type=float, default=_CACHE_UPLOAD_THRESHOLD_MB,
                           help=f"_cache 上传阈值 MB (默认 {_CACHE_UPLOAD_THRESHOLD_MB}，大型可重算文件超阈值让远端重算)")

    args = parser.parse_args()
    cfg = get_ssh_config(args.ssh)

    if args.command == "deploy":
        do_deploy(cfg, args.strategy)
    elif args.command == "data":
        do_data(cfg, args.strategy)
    elif args.command == "data-align":
        do_data_align(cfg, args.strategy, dry_run=args.dry_run)
    elif args.command == "setup":
        do_setup(cfg)
    elif args.command == "run":
        do_run(cfg, args.strategy, args.step)
    elif args.command == "collect":
        do_collect(cfg, args.strategy)
    elif args.command == "upload-cache":
        do_upload_cache(cfg, args.strategy, threshold_mb=args.threshold)
    elif args.command == "status":
        do_status(cfg)
    elif args.command == "full":
        do_full(cfg, args.strategy, args.step, include_cache=args.include_cache)
    elif args.command == "handoff":
        do_handoff(cfg, args.strategy, args.step, threshold_mb=args.threshold)


if __name__ == "__main__":
    main()
