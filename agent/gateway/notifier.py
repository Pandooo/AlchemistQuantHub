"""可插拔多通道通知。

支持多个通知通道并行发送, 每个通道是独立的 NotifyChannel 实现。
从 settings.yaml 的 gateway.notification.channels 读取启用的通道。
"""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_LOG_DIR = Path(__file__).resolve().parents[2] / "logs"


class NotifyChannel(ABC):
    """通知通道抽象基类。"""

    @abstractmethod
    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        """发送通知。返回是否成功。"""
        ...


class LogFileChannel(NotifyChannel):
    """日志文件通道 (始终启用)。"""

    def __init__(self, log_dir: Path | None = None):
        self.log_dir = log_dir or _LOG_DIR
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.log_dir / "gateway_notifications.jsonl"

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        try:
            entry = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "level": level,
                "message": message,
                "context": context or {},
            }
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            return True
        except Exception as e:
            logger.error("LogFileChannel 写入失败: %s", e)
            return False


class WebSocketChannel(NotifyChannel):
    """WebSocket 广播通道。

    通过 FastAPI WebSocket 连接向前端推送通知。
    具体的广播机制在 Web 层注入回调。
    """

    def __init__(self):
        self._broadcast_fn: Any = None

    def set_broadcast_fn(self, fn: Any) -> None:
        """注入广播函数, 签名: async def broadcast(data: dict) -> None"""
        self._broadcast_fn = fn

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        if not self._broadcast_fn:
            return False
        try:
            await self._broadcast_fn({
                "type": "gateway_notification",
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "level": level,
                "message": message,
                "context": context or {},
            })
            return True
        except Exception as e:
            logger.error("WebSocketChannel 广播失败: %s", e)
            return False


class BlueBubbleChannel(NotifyChannel):
    """iMessage 通知通道 (macOS + BlueBubbles HTTP API)。"""

    def __init__(self, url: str, password: str, target_chat: str):
        self.url = url.rstrip("/")
        self.password = password
        self.target_chat = target_chat

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        if not self.url or not self.target_chat:
            return False
        try:
            import httpx
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(
                    f"{self.url}/api/v1/message/text",
                    json={
                        "chatGuid": self.target_chat,
                        "message": f"[{level.upper()}] {message}",
                    },
                    headers={"Authorization": f"Bearer {self.password}"},
                )
                return resp.status_code == 200
        except Exception as e:
            logger.error("BlueBubbleChannel 发送失败: %s", e)
            return False


def _escape_applescript(s: str) -> str:
    """转义 AppleScript 字符串中的特殊字符。"""
    return s.replace("\\", "\\\\").replace('"', '\\"')


class AppleScriptIMessageChannel(NotifyChannel):
    """iMessage 通知通道 (macOS Messages.app AppleScript)。"""

    def __init__(self, target: str):
        self.target = target

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        if not self.target:
            return False
        msg = _escape_applescript(f"[{level.upper()}] {message}")
        tgt = _escape_applescript(self.target)
        script = (
            'tell application "Messages"\n'
            f'  send "{msg}" to buddy "{tgt}" '
            'of (1st account whose service type = iMessage)\n'
            'end tell'
        )
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0:
                logger.debug("AppleScript iMessage 失败: %s", stderr.decode())
            return proc.returncode == 0
        except Exception as e:
            logger.error("AppleScriptIMessageChannel 发送失败: %s", e)
            return False


class MacOSNotifyChannel(NotifyChannel):
    """macOS 通知中心弹窗通道 (display notification)。"""

    def __init__(self, sound: bool = True):
        self.sound = sound

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        esc_title = _escape_applescript(f"[{level.upper()}] Claude Code")
        esc_body = _escape_applescript(message)
        sound = 'sound name "default"' if self.sound else ""
        script = f'display notification "{esc_body}" with title "{esc_title}" {sound}'
        try:
            proc = await asyncio.create_subprocess_exec(
                "osascript", "-e", script,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=10)
            if proc.returncode != 0:
                logger.debug("macOS 通知失败: %s", stderr.decode())
            return proc.returncode == 0
        except Exception as e:
            logger.error("MacOSNotifyChannel 发送失败: %s", e)
            return False


class SMSChannel(NotifyChannel):
    """三方短信通道 (预留, Linux 服务器场景)。"""

    def __init__(self, provider: str, api_key: str, target_phone: str):
        self.provider = provider
        self.api_key = api_key
        self.target_phone = target_phone

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> bool:
        # 预留接口, 后续实现 aliyun/twilio SDK 调用
        logger.warning("SMSChannel 尚未实现, 跳过: %s", message)
        return False


class Notifier:
    """多通道通知器。从配置实例化已启用的通道。"""

    def __init__(self, config: dict | None = None):
        self.channels: list[NotifyChannel] = []
        self._ws_channel: WebSocketChannel | None = None

        # 默认始终启用日志通道
        self.channels.append(LogFileChannel())

        # WebSocket 通道 (始终创建, 广播函数后续注入)
        self._ws_channel = WebSocketChannel()
        self.channels.append(self._ws_channel)

        if config:
            self._init_from_config(config)

    def _init_from_config(self, config: dict) -> None:
        channels_cfg = config.get("notification", {}).get("channels", {})

        # iMessage (applescript | bluebubbles)
        imsg = channels_cfg.get("imessage", {})
        if imsg.get("enabled"):
            method = imsg.get("method", "applescript")
            if method == "bluebubbles":
                self.channels.append(BlueBubbleChannel(
                    url=imsg.get("bluebubble_url", ""),
                    password=imsg.get("bluebubble_password", ""),
                    target_chat=imsg.get("target_chat", ""),
                ))
                logger.info("iMessage (BlueBubbles) 通知通道已启用")
            else:
                self.channels.append(AppleScriptIMessageChannel(
                    target=imsg.get("target", ""),
                ))
                logger.info("iMessage (AppleScript) 通知通道已启用")

        # macOS 通知中心
        macos_notify = channels_cfg.get("macos_notify", {})
        if macos_notify.get("enabled"):
            self.channels.append(MacOSNotifyChannel(
                sound=macos_notify.get("sound", True),
            ))
            logger.info("macOS 通知中心通道已启用")

        # SMS
        sms = channels_cfg.get("sms", {})
        if sms.get("enabled"):
            self.channels.append(SMSChannel(
                provider=sms.get("provider", ""),
                api_key=sms.get("api_key", ""),
                target_phone=sms.get("target_phone", ""),
            ))
            logger.info("SMS 通知通道已启用")

    def set_ws_broadcast(self, fn: Any) -> None:
        """注入 WebSocket 广播函数。"""
        if self._ws_channel:
            self._ws_channel.set_broadcast_fn(fn)

    async def send(self, message: str, level: str = "info", context: dict | None = None) -> None:
        """向所有已启用的通道发送通知。"""
        tasks = [ch.send(message, level, context) for ch in self.channels]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for i, r in enumerate(results):
            if isinstance(r, Exception):
                logger.error("通道 %s 发送异常: %s", type(self.channels[i]).__name__, r)

    def get_recent_logs(self, limit: int = 50) -> list[dict]:
        """读取最近的通知日志。"""
        log_file = _LOG_DIR / "gateway_notifications.jsonl"
        if not log_file.exists():
            return []
        lines = log_file.read_text(encoding="utf-8").strip().split("\n")
        entries = []
        for line in lines[-limit:]:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return entries
