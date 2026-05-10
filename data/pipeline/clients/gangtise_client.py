"""gangtise 开放平台 API 客户端 — token 自动刷新 / 分页 / 重试。"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)


class GangtiseFetchError(Exception):
    """gangtise API 调用失败。"""


class GangtisePointsError(GangtiseFetchError):
    """积分不足，无法继续下载。"""


class GangtisePermissionError(GangtiseFetchError):
    """未开通接口权限。"""


class GangtiseClient:
    """封装 gangtise 开放平台 REST API，处理 token 生命周期、重试和分页。"""

    BASE_URL = "https://open.gangtise.com"
    TOKEN_TTL_BUFFER = 300  # 提前 5 分钟刷新，避免临界过期

    def __init__(
        self,
        access_key: str,
        secret_key: str,
        retry: int = 3,
        rate_limit_sleep: float = 0.5,
    ) -> None:
        self.access_key = access_key
        self.secret_key = secret_key
        self.retry = retry
        self.rate_limit_sleep = rate_limit_sleep
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    # ── Token 管理 ──────────────────────────────────────────────────

    def _ensure_token(self) -> None:
        """如果 token 未获取或即将过期，自动刷新。"""
        if self._token and time.time() < self._token_expires_at - self.TOKEN_TTL_BUFFER:
            return

        url = f"{self.BASE_URL}/application/auth/oauth/open/loginV2"
        payload = {"accessKey": self.access_key, "secretKey": self.secret_key}

        for attempt in range(1, self.retry + 1):
            try:
                resp = requests.post(url, json=payload, timeout=30)
                resp.raise_for_status()
                body = resp.json()

                # 兼容 code 为整数或字符串
                code = str(body.get("code", ""))
                if code not in ("000000", "200", "0"):
                    raise GangtiseFetchError(
                        f"认证失败: code={code} msg={body.get('msg')}"
                    )

                # data 字段可能直接是 token dict
                token_data = body.get("data") or body
                if isinstance(token_data, dict):
                    token = token_data.get("accessToken") or body.get("accessToken", "")
                    expires_in = int(token_data.get("expiresIn") or body.get("expiresIn") or 14400)
                else:
                    token = body.get("accessToken", "")
                    expires_in = int(body.get("expiresIn", 14400))

                if not token:
                    raise GangtiseFetchError(f"认证响应中无 token: {body}")

                self._token = token
                self._token_expires_at = time.time() + expires_in
                logger.info("gangtise token 刷新成功，有效期 %ds", expires_in)
                return

            except GangtiseFetchError:
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise GangtiseFetchError(
                        f"认证请求失败（{self.retry}次重试）: {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("认证失败，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)

    def _headers(self) -> dict[str, str]:
        self._ensure_token()
        assert self._token
        return {"Authorization": self._token, "Content-Type": "application/json"}

    # ── 请求封装 ────────────────────────────────────────────────────

    def _check_api_error(self, body: dict[str, Any]) -> None:
        """检查 API 业务错误码，按类型抛出对应异常。"""
        code = str(body.get("code", ""))
        msg = str(body.get("msg") or "")
        if code in ("000000", "200", "0"):
            return
        if "995" in code or "积分不足" in msg:
            raise GangtisePointsError(f"积分不足: {msg}")
        if "999997" in code or "403" in code or "未开通" in msg:
            raise GangtisePermissionError(f"未开通接口权限: {msg}")
        raise GangtiseFetchError(f"API 错误: code={code} msg={msg}")

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST 请求，自动处理限流重试。"""
        url = f"{self.BASE_URL}{path}"
        for attempt in range(1, self.retry + 1):
            time.sleep(self.rate_limit_sleep)
            try:
                resp = requests.post(url, json=payload, headers=self._headers(), timeout=30)
                if resp.status_code == 429:
                    wait = 30 * attempt
                    logger.warning("触发限流，等待 %ds (attempt %d/%d)", wait, attempt, self.retry)
                    time.sleep(wait)
                    continue
                resp.raise_for_status()
                body = resp.json()
                self._check_api_error(body)
                return body
            except (GangtisePointsError, GangtisePermissionError, GangtiseFetchError):
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise GangtiseFetchError(
                        f"POST {path} 失败（{self.retry}次重试）: {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("请求异常，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)
        return {}

    def _get_bytes(self, path: str, params: dict[str, Any]) -> bytes:
        """GET 请求用于文件下载，返回原始字节。"""
        url = f"{self.BASE_URL}{path}"
        for attempt in range(1, self.retry + 1):
            time.sleep(self.rate_limit_sleep)
            try:
                resp = requests.get(
                    url, params=params, headers=self._headers(), timeout=60
                )
                if resp.status_code == 429:
                    wait = 30 * attempt
                    logger.warning("触发限流，等待 %ds (attempt %d/%d)", wait, attempt, self.retry)
                    time.sleep(wait)
                    continue
                # JSON 响应表示错误
                ct = resp.headers.get("Content-Type", "")
                if "application/json" in ct:
                    body = resp.json()
                    self._check_api_error(body)
                resp.raise_for_status()
                return resp.content
            except (GangtisePointsError, GangtisePermissionError, GangtiseFetchError):
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise GangtiseFetchError(
                        f"GET {path} 失败（{self.retry}次重试）: {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("下载异常，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)
        return b""

    # ── 业务接口 ────────────────────────────────────────────────────

    def get_broker_reports(
        self,
        from_: int = 0,
        size: int = 50,
        start_time: int | None = None,
        end_time: int | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """
        查询券商研报列表（单页）。

        :param from_: 分页起始偏移（条数）
        :param size: 每页数量（最大 50）
        :param start_time: 开始时间（13位毫秒时间戳）
        :param end_time: 结束时间（13位毫秒时间戳）
        :param kwargs: 额外过滤参数（keyword, securityList, brokerList 等）
        :returns: 完整 API 响应 dict
        """
        payload: dict[str, Any] = {"from": from_, "size": min(size, 50)}
        if start_time is not None:
            payload["startTime"] = start_time
        if end_time is not None:
            payload["endTime"] = end_time
        payload.update(kwargs)
        return self._post("/application/open-insight/broker-report/getList", payload)

    def get_all_broker_reports(
        self,
        start_time: int | None = None,
        end_time: int | None = None,
        page_size: int = 50,
        **kwargs: Any,
    ) -> list[dict[str, Any]]:
        """
        自动分页，获取时间范围内全部研报记录。

        :returns: 全部原始记录列表
        """
        all_records: list[dict[str, Any]] = []
        from_ = 0
        while True:
            resp = self.get_broker_reports(
                from_=from_,
                size=page_size,
                start_time=start_time,
                end_time=end_time,
                **kwargs,
            )
            # 兼容 data 为 {list: [...], total: N} 或 data 直接为列表
            data = resp.get("data") or []
            if isinstance(data, dict):
                records: list[dict] = data.get("list") or data.get("records") or []
            elif isinstance(data, list):
                records = data
            else:
                records = []

            if not records:
                break
            all_records.extend(records)
            if len(records) < page_size:
                break
            from_ += page_size
            logger.debug("分页进度: 已获取 %d 条", len(all_records))

        return all_records

    def download_broker_report(self, report_id: str, file_type: int = 2) -> bytes:
        """
        下载单篇研报（消耗 3 积分）。

        :param report_id: 研报 ID
        :param file_type: 1=原始PDF, 2=Markdown
        :returns: 文件原始字节
        """
        return self._get_bytes(
            "/application/open-insight/broker-report/download/file",
            {"reportId": report_id, "fileType": file_type},
        )
