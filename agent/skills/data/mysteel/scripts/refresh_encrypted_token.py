#!/usr/bin/env python3
"""刷新钢联 L3 加密 token.

原理 (2026-04-18 逆向): L3 端点 (/mysteelsearch/*) 要求 header `token` 为
AES-GCM 加密形式 (IV[12] + CT[45] + Tag[16] = 73B base64). 服务端 session-bind,
每次 App 启动/登录会生成新 token, 有效期约数小时.

本地无法生成 (publicKey 由 KMS 动态分发, 我们没抓到), 所以:
  **SSLKEYLOG + tcpdump + Wireshark 解密**被动抓一次加密 token 复用.

流程:
  1. 退出 App, 确保 SSLKEYLOGFILE 环境变量已设
  2. 启 tcpdump 抓 mysteel IP 段 443
  3. 启 App, 等它自动发业务请求 (登录 + 首页 + 公告)
  4. 停 tcpdump, 用 keylog 解密 pcap
  5. 过滤 /mysteelsearch/* POST 请求, 提取 header token
  6. 写入 ~/mySteel/encrypted_token.txt (client._get_encrypted_token 实时读)

前置:
  brew install wireshark          # CLI only, 不要 --cask
  launchctl setenv SSLKEYLOGFILE /tmp/mysteel_sslkeys.log

用法:
  sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py
  # 脚本全自动: 退出 App → 抓 30 秒 → 提取 token → 写入缓存 → 退出

  sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py --keep-app
  # 不重启 App, 假设 App 在跑且正在发请求 (需要用户主动操作触发)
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
from pathlib import Path

TOKEN_CACHE = Path.home() / "mySteel" / "encrypted_token.txt"
PCAP_PATH = Path("/tmp/mysteel_refresh.pcap")
KEYLOG_PATH = Path("/tmp/mysteel_sslkeys.log")
APP_NAME = "钢联智能版终端LITE"
MYSTEEL_NET_FILTER = (
    "(net 36.150.0.0/16 or net 36.163.0.0/16 or net 223.111.0.0/16 "
    "or net 36.156.0.0/16) and tcp port 443"
)


def ensure_sudo() -> None:
    if os.geteuid() != 0:
        print("❌ tcpdump 需要 root 权限, 请用 sudo 跑", file=sys.stderr)
        sys.exit(1)


def ensure_tshark() -> str:
    path = shutil.which("tshark")
    if not path:
        print("❌ tshark 未安装, 请先: brew install wireshark", file=sys.stderr)
        sys.exit(1)
    return path


def setup_sslkeylog() -> None:
    """确保 launchctl setenv SSLKEYLOGFILE 已设置."""
    out = subprocess.run(
        ["launchctl", "getenv", "SSLKEYLOGFILE"],
        capture_output=True, text=True,
    ).stdout.strip()
    if out == str(KEYLOG_PATH):
        print(f"✅ SSLKEYLOGFILE 已设: {out}")
        return
    print(f"⚠️  SSLKEYLOGFILE 未设置, 正在设为 {KEYLOG_PATH}")
    subprocess.run(["launchctl", "setenv", "SSLKEYLOGFILE", str(KEYLOG_PATH)], check=True)
    print("   注意: setenv 对已启动的 App 不生效, 必须退出后重启 App")


def quit_app() -> None:
    subprocess.run(
        ["osascript", "-e", f'quit app "{APP_NAME}"'],
        capture_output=True,
    )
    time.sleep(3)
    # 兜底强杀
    pid_out = subprocess.run(
        ["pgrep", "-f", f"{APP_NAME}$"], capture_output=True, text=True
    ).stdout.strip()
    if pid_out:
        for pid in pid_out.split("\n"):
            subprocess.run(["kill", "-9", pid], capture_output=True)
        time.sleep(1)
    print("✅ App 已退出")


def launch_app() -> None:
    subprocess.run(["open", "-a", APP_NAME])
    print("🚀 App 启动中 ...")


def start_tcpdump() -> subprocess.Popen:
    # 清空文件 (用 root 权限, 因为之前可能是 root 写的)
    subprocess.run(["rm", "-f", str(PCAP_PATH)])
    KEYLOG_PATH.touch()
    proc = subprocess.Popen(
        [
            "tcpdump", "-i", "any", "-s", "0", "-B", "16384",
            "-w", str(PCAP_PATH), MYSTEEL_NET_FILTER,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1)
    print(f"📡 tcpdump PID={proc.pid}, 抓包到 {PCAP_PATH}")
    return proc


def stop_tcpdump(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
    print("📡 tcpdump 停止")


def extract_token(tshark: str) -> str:
    """从 pcap 中解密并提取 /mysteelsearch/* 请求的加密 token header.

    加密 token 特征:
      - base64 格式 (含 +/= 的 token 值, 约 96-104 字符)
      - 不含 "." 或 "_" (这是 L1 明文 token "111672.xxx.PD_01" 的特征)
    """
    # 只看 /mysteelsearch/* 路径的 POST (必定带加密 token)
    result = subprocess.run(
        [
            tshark, "-r", str(PCAP_PATH),
            "-o", f"tls.keylog_file:{KEYLOG_PATH}",
            "-Y", 'http.request.uri contains "mysteelsearch"',
            "-T", "fields", "-e", "http.request.line",
        ],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"❌ tshark 执行失败: {result.stderr[:500]}", file=sys.stderr)
        sys.exit(1)

    # tshark 把同一请求的多个 header 用 "," 拼成一行, 每个 header 以 "\r\n" 结尾
    # (tshark 实际输出时把 CR+LF 转义为字面量 \r\n 共 4 字符)
    # 样例: `Host: ...\r\n,token: Ye1mF/N4...==\r\n,sec-ch-ua-plat...`
    # 先按 "\r\n" 分行, 每行再去首尾的 "," 和空格
    raw = result.stdout.replace("\\r\\n", "\n")
    found: set[str] = set()
    for line in raw.split("\n"):
        # 去掉首尾的 "," 和空白 (因为前后有 header 拼接)
        line = line.strip().strip(",").strip()
        if not line.lower().startswith("token:"):
            continue
        val = line[len("token:"):].strip()
        # base64 合法 + 长度下限 + 不含明文 token 特征
        if len(val) < 80:
            continue
        if "." in val or "_" in val:
            continue  # L1 明文 token
        if not re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", val):
            continue
        found.add(val)
    if not found:
        return ""
    # 取最长的 (通常都等长, 但取最长更稳)
    return sorted(found, key=lambda t: (-len(t), t))[0]


def main() -> None:
    ap = argparse.ArgumentParser(description="刷新钢联 L3 加密 token")
    ap.add_argument("--keep-app", action="store_true",
                    help="不重启 App, 假设 App 在跑且正在发请求")
    ap.add_argument("--wait-seconds", type=int, default=25,
                    help="抓包等待秒数 (默认 25 秒, 足够 App 启动+登录发请求)")
    args = ap.parse_args()

    ensure_sudo()
    tshark = ensure_tshark()
    setup_sslkeylog()

    if not args.keep_app:
        quit_app()

    tcpdump = start_tcpdump()
    try:
        if not args.keep_app:
            launch_app()
        print(f"⏱  等待 {args.wait_seconds}s 让 App 发业务请求 ...")
        time.sleep(args.wait_seconds)
    finally:
        stop_tcpdump(tcpdump)

    print("🔍 解密 pcap, 提取加密 token ...")
    token = extract_token(tshark)
    if not token:
        print("❌ 没有提取到加密 token. 可能原因:", file=sys.stderr)
        print("   1. App 没有发 /mysteelsearch/* 请求 (需要登录 + 某些页面触发)", file=sys.stderr)
        print("   2. keylog 没记录 (App 启动前未设 SSLKEYLOGFILE)", file=sys.stderr)
        print("   3. 抓包时间太短, 试 --wait-seconds 60", file=sys.stderr)
        print(f"   手工调试: tshark -r {PCAP_PATH} "
              f"-o tls.keylog_file:{KEYLOG_PATH} "
              f"-Y 'http and http.host contains mysteel' 2>/dev/null",
              file=sys.stderr)
        sys.exit(2)

    TOKEN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_CACHE.write_text(token, encoding="utf-8")
    # 非 root 可读
    owner = (
        os.environ.get("SUDO_USER")
        or os.environ.get("AQH__PROJECT__USER")
        or os.environ.get("AQH_USER")
        or os.environ.get("USER")
    )
    if owner:
        subprocess.run(["chown", f"{owner}:staff", str(TOKEN_CACHE)])
    subprocess.run(["chmod", "600", str(TOKEN_CACHE)])
    print(f"✅ 加密 token 已写入: {TOKEN_CACHE}")
    print(f"   长度 {len(token)} chars, 前 20: {token[:20]}...")
    print("\n📌 token 有效期数小时, 过期后重跑本脚本即可刷新")


if __name__ == "__main__":
    main()
