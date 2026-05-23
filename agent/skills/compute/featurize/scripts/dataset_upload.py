"""
Featurize 数据集管理工具 — 上传、预检、列表、删除私有数据集。

核心原则: 开机前完成一切数据准备 → 开机后零等待直接工作。

用法:
    # 上传 .cache 目录（推荐，CLI 自动打包上传）
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py upload

    # 上传任意目录或文件
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py upload --path /path/to/dir

    # 预览上传大小（不上传）
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py upload --dry-run

    # 检查当前 .cache 数据集是否已预解压（开机前预检）
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py check

    # 列出我的所有私有数据集
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py list

    # 删除指定数据集
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py delete <uuid>

    # 清理: 删除除 .cache 外的所有私有数据集
    .venv/bin/python3 skills/compute-featurize/scripts/dataset_upload.py cleanup

依赖:
    - featurize CLI (pip install featurize) — 上传时必须
    - config/featurize.yaml 中配置 api_token + user_id（查询/删除时必须）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
DATA_DIR = ROOT / ".data"
MATRIX_DIR = DATA_DIR / "matrix"
CACHE_DIR = DATA_DIR  # 上传整个 .data 目录 (含 matrix/)

# Featurize API
API_BASE = "https://featurize.cn/bus/api/v1"

# 上传时排除的目录/文件
UPLOAD_EXCLUDES = {
    "dq_reports",       # 数据质检报告（本地生成，无需云端）
    "__pycache__",
}


def _load_config() -> dict:
    """加载 featurize.yaml 配置。"""
    cfg_path = ROOT / "config" / "featurize.yaml"
    if not cfg_path.exists():
        print("[ERROR] 未找到配置文件: config/featurize.yaml")
        print("  请先通过 sync.py 保存配置")
        sys.exit(1)
    import yaml
    with open(cfg_path) as f:
        return yaml.safe_load(f) or {}


def _save_config(updates: dict):
    """更新 featurize.yaml 中的指定字段。"""
    cfg_path = ROOT / "config" / "featurize.yaml"
    import yaml
    with open(cfg_path) as f:
        data = yaml.safe_load(f) or {}
    data.update(updates)
    with open(cfg_path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True)


def _save_dataset_uuid(uuid: str):
    """更新 featurize.yaml 中的 dataset_uuid。"""
    _save_config({"dataset_uuid": uuid})
    print(f"  dataset_uuid 已更新: {uuid}")


def _register_dataset(uuid: str, name: str = ""):
    """将新上传的数据集 UUID 注册到本地注册表。

    Featurize API 不支持枚举用户私有数据集，因此维护本地注册表
    (featurize.yaml 中 uploaded_datasets 列表) 实现 list/cleanup。
    """
    cfg_path = ROOT / "config" / "featurize.yaml"
    import yaml
    with open(cfg_path) as f:
        data = yaml.safe_load(f) or {}
    registry: list[dict] = data.get("uploaded_datasets") or []
    # 去重
    if any(r["uuid"] == uuid for r in registry):
        return
    registry.append({
        "uuid": uuid,
        "name": name,
        "uploaded": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    data["uploaded_datasets"] = registry
    with open(cfg_path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True)


def _unregister_dataset(uuid: str):
    """从本地注册表移除指定数据集。"""
    cfg_path = ROOT / "config" / "featurize.yaml"
    import yaml
    with open(cfg_path) as f:
        data = yaml.safe_load(f) or {}
    registry: list[dict] = data.get("uploaded_datasets") or []
    data["uploaded_datasets"] = [r for r in registry if r["uuid"] != uuid]
    with open(cfg_path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, allow_unicode=True)


def _api_request(method: str, path: str, token: str,
                 data: dict | None = None) -> dict:
    """发送 Featurize API 请求。"""
    url = f"{API_BASE}{path}"
    headers = {
        "Token": token,
        "Content-Type": "application/json",
    }
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8", errors="replace")
        print(f"[ERROR] API {method} {path}: {e.code} {error_body}")
        raise


# ── 预解压状态查询 ──────────────────────────────────────────────────────

def check_mountable(dataset_id: str, api_token: str) -> dict:
    """查询数据集预解压状态。

    Returns:
        {"mountable": True/False, "status": 0|1|2, "progress": "xx%", "name": "..."}
    """
    result = _api_request("GET", f"/datasets/{dataset_id}", api_token)
    data = result.get("data", result)
    status = data.get("mountable_status", -1)
    progress = data.get("cache_progress", "?")
    name = data.get("name", "")
    return {
        "mountable": status == 1,
        "status": status,
        "progress": progress,
        "name": name,
    }


def wait_for_mountable(dataset_id: str, api_token: str,
                       timeout: int = 3600, interval: int = 30) -> bool:
    """轮询等待数据集预解压完成 (mountable_status == 1)。

    Args:
        dataset_id: 数据集 UUID
        api_token: API token
        timeout: 最大等待秒数 (默认 1 小时)
        interval: 轮询间隔秒数 (默认 30s)

    Returns:
        True 如果预解压完成, False 如果超时
    """
    print(f"\n=== 等待数据集预解压完成 ===\n")
    print(f"  数据集: {dataset_id}")
    print(f"  超时: {timeout}s, 轮询间隔: {interval}s")
    print()

    start = time.time()
    while time.time() - start < timeout:
        try:
            info = check_mountable(dataset_id, api_token)
            elapsed = int(time.time() - start)

            if info["mountable"]:
                print(f"  [{elapsed}s] mountable_status=1 — 预解压完成! ✅")
                print(f"  开机后自动 mount, 零等待可用。")
                return True
            elif info["status"] == 2:
                print(f"  [{elapsed}s] 预解压中... progress={info['progress']}%")
            else:
                print(f"  [{elapsed}s] mountable_status={info['status']} — 等待预解压启动...")
        except Exception as e:
            print(f"  查询失败: {e}")

        time.sleep(interval)

    print(f"\n  超时 ({timeout}s), 预解压未完成。")
    print(f"  可稍后用 --check 确认: .venv/bin/python3 {__file__} --check")
    return False


# ── 目录大小计算 ──────────────────────────────────────────────────────

def _calc_cache_size() -> tuple[float, int]:
    """计算 .cache 目录大小（排除 UPLOAD_EXCLUDES），返回 (MB, 文件数)。"""
    total = 0
    count = 0
    for f in CACHE_DIR.rglob("*"):
        if f.is_file() and not any(ex in f.parts for ex in UPLOAD_EXCLUDES):
            total += f.stat().st_size
            count += 1
    return total / (1024 * 1024), count


# ── 上传 ──────────────────────────────────────────────────────────────

def _extract_uuid_from_output(output: str) -> str | None:
    """从 featurize CLI 输出中提取 dataset UUID。

    CLI 输出格式:
      ✅ 上传已完成，可使用 featurize dataset extract <UUID> 下载该数据集
    """
    m = re.search(r'featurize dataset (?:extract|mount|download)\s+([0-9a-f-]{36})', output)
    return m.group(1) if m else None


def upload_directory(cache_dir: Path) -> str | None:
    """通过 featurize CLI 直接上传目录。返回 dataset UUID 或 None。

    CLI 自动完成: 目录打包 → 上传 → 平台自动触发预解压。
    无需本地手动 tar.gz。
    """
    if not shutil.which("featurize"):
        print("[ERROR] featurize CLI 未安装")
        print("  安装: pip install featurize")
        print("  配置: featurize config set token <your_api_token>")
        return None

    print(f"\n=== 上传 .cache 目录 ===\n")
    print(f"  路径: {cache_dir}")
    print(f"  CLI 将自动打包并上传（无需手动 tar.gz）")
    print()

    # 流式输出 + 捕获 stdout 以提取 UUID
    result = subprocess.run(
        ["featurize", "dataset", "upload", str(cache_dir)],
        capture_output=True, text=True,
    )

    output = result.stdout + result.stderr
    # 打印完整输出
    print(output)

    if result.returncode != 0:
        print(f"  [ERROR] CLI 上传失败 (exit code: {result.returncode})")
        return None

    # 提取 UUID
    uuid = _extract_uuid_from_output(output)
    if uuid:
        print(f"  数据集 UUID: {uuid}")
    else:
        print(f"  [WARN] 无法从输出中提取 UUID，请从 Featurize 面板获取:")
        print(f"    https://featurize.cn/dataset/mine")

    return uuid


def upload_tar(tar_path: Path) -> str | None:
    """通过 featurize CLI 上传已有的 tar.gz 文件。"""
    if not shutil.which("featurize"):
        print("[ERROR] featurize CLI 未安装")
        return None

    print(f"\n=== 上传压缩包 ===\n")
    print(f"  文件: {tar_path}")
    print(f"  大小: {tar_path.stat().st_size / (1024**3):.2f} GB")
    print()

    result = subprocess.run(
        ["featurize", "dataset", "upload", str(tar_path)],
        capture_output=True, text=True,
    )
    output = result.stdout + result.stderr
    print(output)

    if result.returncode != 0:
        print(f"  [ERROR] 上传失败 (exit code: {result.returncode})")
        return None

    return _extract_uuid_from_output(output)


# ── 子命令: check ──────────────────────────────────────────────────────

def do_check(config: dict, wait: bool = False) -> bool:
    """检查当前 dataset_uuid 是否已预解压完成（开机前预检）。"""
    dataset_uuid = config.get("dataset_uuid", "")
    api_token = config.get("api_token", "")

    print(f"\n=== 数据集预检 ===\n")

    if not dataset_uuid:
        print("  [FAIL] 未配置 dataset_uuid")
        print("  请先上传: ...dataset_upload.py upload")
        return False

    if not api_token:
        print("  [FAIL] 未配置 api_token (无法查询状态)")
        return False

    print(f"  dataset_uuid: {dataset_uuid}")

    try:
        info = check_mountable(dataset_uuid, api_token)
    except Exception as e:
        print(f"  [FAIL] API 查询失败: {e}")
        return False

    if info["mountable"]:
        print(f"  数据集: {info['name']}")
        print(f"  mountable_status: 1 — 已预解压 ✅")
        print(f"\n  ✅ 可以开机! 开机后 setup.sh 自动 mount，零等待可用。")
        return True
    elif info["status"] == 2:
        print(f"  数据集: {info['name']}")
        print(f"  mountable_status: 2 — 预解压中... ({info['progress']}%)")
        print(f"\n  ⏳ 正在预解压，请等待完成后再开机。")
        if wait:
            return wait_for_mountable(dataset_uuid, api_token)
        return False
    else:
        print(f"  mountable_status: {info['status']} — 不可用")
        print(f"\n  ❌ 数据集未就绪，请检查上传是否成功。")
        return False


# ── 子命令: list ───────────────────────────────────────────────────────

def _query_dataset_info(uuid: str, api_token: str) -> dict | None:
    """查询单个数据集的详细信息。返回 None 表示已不存在。"""
    try:
        result = _api_request("GET", f"/datasets/{uuid}", api_token)
        return result.get("data", result)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def do_list(config: dict):
    """列出已知的私有数据集（基于本地注册表 + API 逐个查询）。

    Featurize API 不支持枚举用户私有数据集，因此使用
    featurize.yaml 中的 uploaded_datasets 注册表 + dataset_uuid 逐个查询。
    """
    api_token = config.get("api_token", "")
    if not api_token:
        print("[ERROR] 未配置 api_token")
        sys.exit(1)

    cache_uuid = config.get("dataset_uuid", "")
    registry: list[dict] = config.get("uploaded_datasets") or []

    # 收集所有已知 UUID（注册表 + 当前 cache_uuid）
    known_uuids: dict[str, str] = {}  # uuid -> local_name
    for r in registry:
        known_uuids[r["uuid"]] = r.get("name", "")
    if cache_uuid and cache_uuid not in known_uuids:
        known_uuids[cache_uuid] = ".cache (当前)"

    print(f"\n=== 已知数据集 ({len(known_uuids)} 个) ===\n")

    if not known_uuids:
        print("  (无记录)")
        print("  提示: 上传新数据集后会自动注册到此列表")
        return

    # 表头
    print(f"  {'UUID':<38s}  {'大小':>8s}  {'mount':>5s}  {'日期':<12s}  名称")
    print(f"  {'─'*38}  {'─'*8}  {'─'*5}  {'─'*12}  {'─'*30}")

    stale = []
    for uid, local_name in known_uuids.items():
        info = _query_dataset_info(uid, api_token)
        if info is None:
            stale.append(uid)
            print(f"  {uid}       —       —  —           [已删除]")
            continue

        name = info.get("name", local_name or "?")
        size_gb = (info.get("size") or 0) / (1024**3)
        mt = info.get("mountable_status")
        mt_str = str(mt) if mt is not None else "—"
        created = str(info.get("created", ""))[:10]
        marker = " ← .cache" if uid == cache_uuid else ""
        print(f"  {uid}  {size_gb:>7.1f}G  {mt_str:>5s}  {created}  {name}{marker}")

    # 自动清理已删除条目
    if stale:
        for uid in stale:
            _unregister_dataset(uid)
        print(f"\n  已从注册表清理 {len(stale)} 个远端已删除的条目")

    print()


# ── 子命令: delete ─────────────────────────────────────────────────────

def do_delete(config: dict, uuids: list[str]):
    """删除指定的数据集（远端 + 本地注册表）。"""
    api_token = config.get("api_token", "")
    if not api_token:
        print("[ERROR] 未配置 api_token")
        sys.exit(1)

    cache_uuid = config.get("dataset_uuid", "")

    for uid in uuids:
        if uid == cache_uuid:
            print(f"  [SKIP] {uid} — 这是当前 .cache 数据集，拒绝删除")
            print(f"         如确需删除，请先更新 featurize.yaml 中的 dataset_uuid")
            continue

        # 先查询名称
        info = _query_dataset_info(uid, api_token)
        name = info.get("name", "?") if info else "?"

        print(f"  删除: {uid}  ({name})")
        try:
            result = _api_request("DELETE", f"/datasets/{uid}", api_token)
            status = result.get("status", -1)
            if status == 0:
                print(f"    -> 成功")
                _unregister_dataset(uid)
            else:
                print(f"    -> 响应: {result}")
        except Exception as e:
            print(f"    -> 失败: {e}")


# ── 子命令: cleanup ────────────────────────────────────────────────────

def do_cleanup(config: dict):
    """清理: 删除除 .cache 外的所有注册数据集（远端 + 本地注册表）。"""
    api_token = config.get("api_token", "")
    if not api_token:
        print("[ERROR] 未配置 api_token")
        sys.exit(1)

    cache_uuid = config.get("dataset_uuid", "")
    registry: list[dict] = config.get("uploaded_datasets") or []
    to_delete = [r for r in registry if r["uuid"] != cache_uuid]

    print(f"\n=== 数据集清理 ===\n")
    print(f"  注册表总数: {len(registry)}")
    print(f"  保留: {cache_uuid[:12]}... (.cache)")
    print(f"  待删: {len(to_delete)}")
    print()

    if not to_delete:
        print("  无需清理。")
        return

    deleted = 0
    for r in to_delete:
        uid = r["uuid"]
        name = r.get("name", "?")
        print(f"  [删除] {uid}  {name}")
        try:
            result = _api_request("DELETE", f"/datasets/{uid}", api_token)
            if result.get("status") == 0:
                deleted += 1
                _unregister_dataset(uid)
                print(f"    -> 成功")
            else:
                print(f"    -> 响应: {result}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f"    -> 远端已不存在，清理注册表")
                _unregister_dataset(uid)
                deleted += 1
            else:
                print(f"    -> 失败: {e}")
        except Exception as e:
            print(f"    -> 失败: {e}")

    print(f"\n  清理完成: {deleted}/{len(to_delete)}")


# ── 子命令: upload ─────────────────────────────────────────────────────

def do_upload(path: Path | None, dry_run: bool, no_wait: bool, config: dict):
    """上传目录或文件为数据集。

    路径纪律: 待上传的数据**必须**位于项目本地（ROOT 之下），禁止上传系统路径
    （如 /tmp, ~/Downloads 等），以防误上传开发期临时文件、无关项目数据。
    """
    api_token = config.get("api_token", "")
    target = path or CACHE_DIR
    is_cache = (path is None)

    # 验证路径在项目内（ROOT 之下）
    target_abs = target.resolve()
    root_abs = ROOT.resolve()
    try:
        target_abs.relative_to(root_abs)
    except ValueError:
        print(f"\n[ERROR] 拒绝上传项目外路径!")
        print(f"  目标: {target_abs}")
        print(f"  项目: {root_abs}")
        print(f"  规则: 待上传的数据必须位于项目本地（ROOT 之下）")
        print(f"  原因: 防止误上传 /tmp/~、/Downloads/ 等开发期临时文件或无关项目数据")
        print(f"  修复: 先将数据移动到 ROOT 之下（如 research/_shared/ 或 .cache/）再上传")
        sys.exit(1)

    if dry_run:
        print(f"\n=== 预览模式 ===\n")
        if target.is_dir():
            size_mb, file_count = _calc_cache_size() if is_cache else _calc_dir_size(target)
            print(f"  源目录: {target}")
            print(f"  文件数: {file_count}")
            print(f"  原始大小: {size_mb:.0f} MB ({size_mb/1024:.1f} GB)")
        else:
            print(f"  文件: {target}")
            print(f"  大小: {target.stat().st_size / (1024**3):.2f} GB")
        print(f"  API Token: {'已配置' if api_token else '未配置'}")
        print(f"  featurize CLI: {'可用' if shutil.which('featurize') else '不可用'}")
        print(f"  当前 dataset_uuid: {config.get('dataset_uuid', '未配置')}")
        print(f"\n  注: CLI 上传目录时自动打包，无需本地预先 tar.gz")
        return

    if not target.exists():
        print(f"[ERROR] 路径不存在: {target}")
        sys.exit(1)

    # 上传
    if target.is_dir():
        ds_id = upload_directory(target)
    else:
        ds_id = upload_tar(target)

    if not ds_id:
        print("\n[ERROR] 上传失败")
        sys.exit(1)

    # 注册到本地注册表
    ds_name = target.name if target.is_dir() else target.stem
    _register_dataset(ds_id, ds_name)

    # 仅 .cache 上传时更新全局 dataset_uuid
    if is_cache:
        _save_dataset_uuid(ds_id)
        print(f"\n{'='*50}")
        print(f".cache 数据集上传成功!")
        print(f"  UUID: {ds_id}")
        print(f"  配置已自动更新 (config/featurize.yaml)")
        print(f"{'='*50}")
    else:
        print(f"\n{'='*50}")
        print(f"数据集上传成功!")
        print(f"  UUID: {ds_id}")
        print(f"  已注册到本地注册表 (非 .cache，未更新 dataset_uuid)")
        print(f"{'='*50}")

    # 等待预解压
    if not no_wait and api_token:
        ok = wait_for_mountable(ds_id, api_token)
        if ok:
            print(f"\n✅ 数据集已就绪!")
        else:
            print(f"\n⏳ 预解压尚未完成，可稍后用 check 确认。")
    elif no_wait:
        print(f"\n  跳过预解压等待 (后台进行)")


def _calc_dir_size(path: Path) -> tuple[float, int]:
    """计算任意目录大小，返回 (MB, 文件数)。"""
    total = 0
    count = 0
    for f in path.rglob("*"):
        if f.is_file():
            total += f.stat().st_size
            count += 1
    return total / (1024 * 1024), count


# ── CLI ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Featurize 数据集管理 — 上传/预检/列表/删除",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command")

    # upload
    p_upload = sub.add_parser("upload", help="上传目录或文件为数据集")
    p_upload.add_argument("--path", type=Path, default=None,
                          help="上传路径 (默认: .cache/ 目录)")
    p_upload.add_argument("--dry-run", action="store_true",
                          help="预览模式，只计算大小不上传")
    p_upload.add_argument("--no-wait", action="store_true",
                          help="上传后不等待预解压完成")

    # check
    p_check = sub.add_parser("check", help="检查 .cache 数据集是否已预解压（开机前预检）")
    p_check.add_argument("--wait", action="store_true",
                         help="未就绪时轮询等待")

    # list
    sub.add_parser("list", help="列出我的所有私有数据集")

    # delete
    p_delete = sub.add_parser("delete", help="删除指定数据集")
    p_delete.add_argument("uuids", nargs="+", help="要删除的数据集 UUID")

    # cleanup
    sub.add_parser("cleanup", help="删除除 .cache 外的所有私有数据集")

    args = parser.parse_args()
    config = _load_config()

    if args.command == "upload" or args.command is None:
        # 无子命令时默认 upload .cache
        path = getattr(args, "path", None)
        dry_run = getattr(args, "dry_run", False)
        no_wait = getattr(args, "no_wait", False)
        do_upload(path, dry_run, no_wait, config)
    elif args.command == "check":
        ok = do_check(config, wait=args.wait)
        sys.exit(0 if ok else 1)
    elif args.command == "list":
        do_list(config)
    elif args.command == "delete":
        do_delete(config, args.uuids)
    elif args.command == "cleanup":
        do_cleanup(config)


if __name__ == "__main__":
    main()
