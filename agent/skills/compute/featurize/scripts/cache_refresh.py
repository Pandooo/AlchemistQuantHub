"""
Featurize 数据集每周刷新 — Gateway cron 脚本。

由 gateway/scheduler.py 每天 00:30 调度，脚本内部判断是否为周日。
仅在周日执行: 打包 .cache → 上传到 Featurize → 更新 dataset_uuid。

返回码:
    0 — 非周日，静默跳过
    1 — 周日但凭证未配置（YELLOW 日志）
    2 — 上传失败（RED 通知）

用法:
    # 由 gateway cron 自动调度 (不需要手动运行)
    .venv/bin/python3 skills/compute-featurize/scripts/cache_refresh.py

    # 手动强制运行 (忽略星期检查)
    .venv/bin/python3 skills/compute-featurize/scripts/cache_refresh.py --force
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
# parents[1] = skill 根 (agent/skills/compute/featurize); 同级脚本不从 ROOT 重拼
# "skills/compute-featurize/..." —— 那是 compute/ 域层拆分前的旧布局。
SKILL_ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.skills.compute.config import get_platform_config  # noqa: E402


def _is_sunday() -> bool:
    return date.today().weekday() == 6


def _load_config() -> dict:
    return get_platform_config("featurize")


def _run_upload() -> int:
    """调用 dataset_upload.py 执行上传，返回其 exit code。"""
    upload_script = SKILL_ROOT / "scripts" / "dataset_upload.py"
    python = ROOT / ".venv" / "bin" / "python3"

    name = f"alch-cache-{datetime.now().strftime('%Y%m%d')}"
    result = subprocess.run(
        [str(python), str(upload_script), "--name", name],
        cwd=str(ROOT),
    )
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description="Featurize 数据集每周刷新")
    parser.add_argument("--force", action="store_true", help="强制运行（忽略星期检查）")
    args = parser.parse_args()

    # 星期检查
    if not args.force and not _is_sunday():
        sys.exit(0)  # 静默跳过

    print(f"=== Featurize 数据集刷新 ({datetime.now().strftime('%Y-%m-%d %H:%M')}) ===\n")

    # 凭证检查
    config = _load_config()
    api_token = config.get("api_token", "")
    user_id = config.get("user_id", "")

    if not api_token or not user_id:
        print("[WARN] Featurize API 凭证未配置，跳过自动上传")
        print("  请在 config/auto_compute.yaml#featurize 中配置 api_token 和 user_id")
        sys.exit(1)  # YELLOW

    # 执行上传
    rc = _run_upload()
    if rc != 0:
        print(f"\n[ERROR] 上传失败 (exit code: {rc})")
        sys.exit(2)  # RED → 发送通知

    print(f"\n=== 刷新完成 ===")
    sys.exit(1)  # YELLOW (成功日志记录)


if __name__ == "__main__":
    main()
