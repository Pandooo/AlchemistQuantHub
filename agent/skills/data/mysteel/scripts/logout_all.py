#!/usr/bin/env python3
"""钢联登出工具 — 释放设备限额.

**触发原因 (2026-04-18)**: Python API 调用如果设备指纹不全, 服务端会把每次请求识别
为"新设备登录", 快速耗尽账号设备名额, 之后 App 重新登录会被拒 (101 错误)。
解决方向有二: (a) L3 请求强制注入设备指纹 (已在 client 内置);
(b) 脚本结束时 logout 兜底释放槽位 (本脚本)。

**端点 (2026-04-17 实战验证, 必须用 GET 方法)**:
  GET /mysteel-api/api/common/logout       L1 当前会话 logout
  GET /uniuser-api/v2/common/logout        统一认证层 logout
  **POST 方法无效**, 必须用 GET。

**双重验证**: 默认两个端点都调, 任一成功即达到释放目的。

用法:
  # 默认: 双重 logout (L1 + v2)
  .venv/bin/python3 skills/mysteel/scripts/logout_all.py

  # 只调 L1
  .venv/bin/python3 skills/mysteel/scripts/logout_all.py --only l1

  # 只调 uniuser v2
  .venv/bin/python3 skills/mysteel/scripts/logout_all.py --only v2

  # dry-run 只打印不真的调用
  .venv/bin/python3 skills/mysteel/scripts/logout_all.py --dry-run

⚠️ logout 会让 App 自己的 session 也失效 (因为我们用的是 App 同一把 token),
   用户需要重新打开 App 扫码/密码登录。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="钢联登出工具 — 释放设备限额",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--only", choices=["l1", "v2"], default=None,
        help="只调其中一个端点 (默认: 双重 logout, 两个都调)",
    )
    parser.add_argument(
        "--token", type=str, default=None,
        help="手动指定明文 token (格式: 111672.xxx.PD_01); 未指定时从 liteshareinfo.json 自动读取",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="即使 App 在运行也强制 logout (会踢掉 App 自己, 需重新打开登录)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="只打印要做什么, 不真的发请求",
    )
    args = parser.parse_args()

    # 安全检查: 检测 App 状态, 默认拒绝 logout 以保护 App session
    import subprocess
    pgrep = subprocess.run(
        ["pgrep", "-f", "钢联智能版终端LITE$"],
        capture_output=True, text=True,
    )
    app_running = pgrep.returncode == 0 and pgrep.stdout.strip()
    if app_running and not args.force:
        print("⚠️  检测到钢联 App 正在运行!", file=sys.stderr)
        print(f"   PID: {pgrep.stdout.strip()}", file=sys.stderr)
        print("   如果现在 logout, App 自己的登录也会失效, 需要重新扫码/密码登录。", file=sys.stderr)
        print("   如果确认要 logout, 加 --force 参数。", file=sys.stderr)
        print("   如果 App 没在用, 请先关闭 App 再跑本脚本。", file=sys.stderr)
        sys.exit(2)

    from data.pipeline.clients.mysteel_client import (
        create_mysteel_client_api,
        MysteelClientApi,
    )

    try:
        if args.token:
            client = MysteelClientApi(token=args.token)
        else:
            client = create_mysteel_client_api()
    except Exception as e:
        print(f"❌ 创建 client 失败: {e}", file=sys.stderr)
        print("   提示: 用 --token 手动指定明文 token (可从 pcap 历史抓包或 liteshareinfo.json 的最近备份找)",
              file=sys.stderr)
        sys.exit(1)

    print(f"当前 token: {client.token[:30]}...")

    if args.dry_run:
        if args.only in (None, "l1"):
            print("[dry-run] GET /mysteel-api/api/common/logout")
        if args.only in (None, "v2"):
            print("[dry-run] GET /uniuser-api/v2/common/logout")
        return

    if args.only == "l1":
        try:
            resp = client.logout()
            print(f"✅ L1 logout 成功: {resp}")
        except Exception as e:
            print(f"❌ L1 logout 失败: {e}", file=sys.stderr)
            sys.exit(1)
    elif args.only == "v2":
        try:
            resp = client.logout_uniuser()
            print(f"✅ uniuser-api v2 logout 成功: {resp}")
        except Exception as e:
            print(f"❌ uniuser-api v2 logout 失败: {e}", file=sys.stderr)
            sys.exit(1)
    else:
        # 双重 logout (默认)
        result = client.logout_both()
        print(f"L1 logout: {result['l1']}")
        print(f"v2 logout: {result['v2']}")
        if not result["success"]:
            print("❌ 两个端点都失败", file=sys.stderr)
            sys.exit(1)
        print("✅ 至少一个端点成功, 设备槽已释放")

    print("\n📌 token 现已失效, App 需要重新打开并扫码/密码登录")


if __name__ == "__main__":
    main()
