"""FMP (Financial Modeling Prep) HTTP 客户端 — 凭证加载 + 请求 + 429/5xx 退避重试.

统一入口: request(endpoint, params) → 解析后的 JSON (list/dict).
凭证优先级: settings.yaml data_sources.fmp.api_key > 环境变量 (api_key_env 指定, 默认 FMP_API_KEY).
任何日志/报错输出前都会脱敏 apikey, 禁止在外层自行拼 URL 打印.
"""

from __future__ import annotations

import json
import http.client
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[5]


def _deep_merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _parse_env_value(value: str):
    lowered = value.strip().lower()
    if lowered in {"true", "false"}:
        return lowered == "true"
    if lowered in {"none", "null"}:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


class _SettingsConfig:
    """轻量 settings loader, 避免脚本导入外部同名 config 模块."""

    def __init__(self) -> None:
        merged: dict = {}
        for name in ("settings.example.yaml", "settings.yaml"):
            path = PROJECT_ROOT / "config" / name
            if not path.exists():
                continue
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if not isinstance(data, dict):
                continue
            merged = _deep_merge(merged, data)
        self._data = merged

    def get(self, *keys: str, default=None):
        env_name = "AQH__" + "__".join(str(k).upper() for k in keys)
        if env_name in os.environ:
            return _parse_env_value(os.environ[env_name])

        cur = self._data
        for key in keys:
            if not isinstance(cur, dict) or key not in cur:
                return default
            cur = cur[key]
        return cur


def get_config() -> _SettingsConfig:
    return _SettingsConfig()

STABLE_BASE = "https://financialmodelingprep.com/stable"
LEGACY_V3_BASE = "https://financialmodelingprep.com/api/v3"  # 仅兼容旧文档示例, 新代码一律走 stable
MCP_URL = "https://financialmodelingprep.com/mcp"  # 官方远程 MCP: {MCP_URL}?apikey=KEY

_KEY_RE = re.compile(r"apikey=[^&\s]+")


def mask_key(text: str) -> str:
    """把文本中的 apikey 值替换为 ***, 用于任何对外输出."""
    return _KEY_RE.sub("apikey=***", text)


def get_api_key() -> str:
    cfg = get_config()
    key = cfg.get("data_sources", "fmp", "api_key", default=None)
    if not key:
        env_name = cfg.get("data_sources", "fmp", "api_key_env", default="FMP_API_KEY")
        key = os.environ.get(env_name)
    if not key:
        raise SystemExit(
            "FMP api key 未配置: 写入 config/settings.yaml 的 data_sources.fmp.api_key, "
            "或设置环境变量 FMP_API_KEY"
        )
    return str(key).strip()


def get_base_url() -> str:
    cfg = get_config()
    return str(cfg.get("data_sources", "fmp", "base_url", default=STABLE_BASE)).rstrip("/")


def get_mcp_url() -> str:
    cfg = get_config()
    return str(cfg.get("data_sources", "fmp", "mcp_url", default=MCP_URL)).rstrip("/")


def request(
    endpoint: str,
    params: dict | None = None,
    *,
    base: str | None = None,
    max_retries: int = 4,
    timeout: int = 60,
):
    """GET {base}/{endpoint}?{params}&apikey=KEY, 返回解析后的 JSON.

    - 429 / 5xx: 指数退避重试 (2/4/8/16s)
    - 返回 dict 且含 "Error Message": 抛 RuntimeError (key 无效 / 无权限 / 参数错)
    - bulk 类 endpoint 返回 CSV 文本时原样返回 str
    """
    if base is None:
        base = get_base_url()
    q = dict(params or {})
    q["apikey"] = get_api_key()
    url = f"{base.rstrip('/')}/{endpoint.strip('/')}?{urllib.parse.urlencode(q)}"

    last_err: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "AQH-fmp-skill/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
            try:
                data = json.loads(body)
            except json.JSONDecodeError:
                return body  # bulk endpoint 返回 CSV
            if isinstance(data, dict) and "Error Message" in data:
                raise RuntimeError(f"FMP 报错 [{endpoint}]: {mask_key(data['Error Message'])}")
            return data
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                wait = 2 ** (attempt + 1)
                print(f"[fmp] HTTP {e.code} on {endpoint}, {wait}s 后重试 ({attempt + 1}/{max_retries})", file=sys.stderr)
                time.sleep(wait)
                last_err = e
                continue
            detail = ""
            try:
                detail = mask_key(e.read().decode("utf-8", "replace")[:300])
            except Exception:
                pass
            raise RuntimeError(f"FMP HTTP {e.code} [{endpoint}]: {detail}") from None
        except (
            urllib.error.URLError,
            TimeoutError,
            http.client.IncompleteRead,
            http.client.RemoteDisconnected,
            ConnectionResetError,
        ) as e:
            if attempt < max_retries:
                wait = 2 ** (attempt + 1)
                print(f"[fmp] 网络错误 {type(e).__name__}, {wait}s 后重试 ({attempt + 1}/{max_retries})", file=sys.stderr)
                time.sleep(wait)
                last_err = e
                continue
            raise RuntimeError(f"FMP 网络错误 [{endpoint}]: {e}") from None
    raise RuntimeError(f"FMP 请求失败 [{endpoint}]: {last_err}")
