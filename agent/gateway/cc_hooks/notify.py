"""CC Hook 同步通知助手。

通过 macOS 原生能力 (osascript) 发送通知, 供 on_stop / on_ask_user 等 hook 脚本调用。
支持两种通道: iMessage (AppleScript / BlueBubbles) + macOS 通知中心。
配置来自 config/settings.yaml 的 agent.gateway.notification.channels。

所有函数静默处理异常, 绝不让通知失败影响 hook 主流程。
"""

from __future__ import annotations

import json
import logging
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _get_channels_config() -> dict[str, Any]:
    """加载通知通道配置。"""
    try:
        import yaml
        cfg_path = _PROJECT_ROOT / "config" / "settings.yaml"
        if not cfg_path.exists():
            cfg_path = _PROJECT_ROOT / "config" / "settings.example.yaml"
        if not cfg_path.exists():
            return {}
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
        return data.get("agent", {}).get("gateway", {}).get("notification", {}).get("channels", {})
    except Exception:
        return {}


def _escape_applescript(s: str) -> str:
    """转义 AppleScript 字符串中的特殊字符。"""
    return s.replace("\\", "\\\\").replace('"', '\\"')


# ── iMessage ─────────────────────────────────────────────────────────


def _send_imessage_applescript(message: str, target: str) -> bool:
    """通过 Messages.app AppleScript 发送 iMessage。"""
    msg = _escape_applescript(message)
    tgt = _escape_applescript(target)
    script = (
        'tell application "Messages"\n'
        f'  send "{msg}" to buddy "{tgt}" '
        'of (1st account whose service type = iMessage)\n'
        'end tell'
    )
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, timeout=10,
        )
        return result.returncode == 0
    except Exception as e:
        logger.debug("AppleScript iMessage 失败: %s", e)
        return False


def _send_imessage_bluebubbles(message: str, cfg: dict) -> bool:
    """通过 BlueBubbles HTTP API 发送 iMessage。"""
    url = (cfg.get("bluebubble_url") or "").rstrip("/")
    password = cfg.get("bluebubble_password") or ""
    target_chat = cfg.get("target_chat") or ""
    if not url or not target_chat:
        return False

    payload = json.dumps({
        "chatGuid": target_chat,
        "message": message,
    }, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        f"{url}/api/v1/message/text",
        data=payload,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {password}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
        logger.debug("BlueBubbles 发送失败: %s", e)
        return False


def send_imessage(message: str) -> bool:
    """根据配置选择方式发送 iMessage。"""
    cfg = _get_channels_config().get("imessage", {})
    if not cfg.get("enabled"):
        return False

    method = cfg.get("method", "applescript")
    if method == "bluebubbles":
        return _send_imessage_bluebubbles(message, cfg)

    target = cfg.get("target", "")
    if not target:
        return False
    return _send_imessage_applescript(message, target)


# ── macOS 系统通知 ───────────────────────────────────────────────────


def send_macos_notification(title: str, body: str = "") -> bool:
    """通过 macOS 通知中心发送系统弹窗通知。"""
    cfg = _get_channels_config().get("macos_notify", {})
    if not cfg.get("enabled"):
        return False

    esc_body = _escape_applescript(body or title)
    esc_title = _escape_applescript(title)
    sound = 'sound name "default"' if cfg.get("sound", True) else ""

    script = f'display notification "{esc_body}" with title "{esc_title}" {sound}'
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, timeout=10,
        )
        return result.returncode == 0
    except Exception as e:
        logger.debug("macOS 通知失败: %s", e)
        return False


# ── 统一入口 ─────────────────────────────────────────────────────────


def notify(message: str, title: str = "", body: str = "") -> None:
    """向所有已启用的通知通道发送消息。"""
    try:
        send_imessage(message)
    except Exception:
        pass

    try:
        send_macos_notification(title or message, body or message)
    except Exception:
        pass
