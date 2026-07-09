"""同花顺 iFinD HTTP API 客户端 — 双层令牌认证 / QPS 限流 / 自动刷新 / 额度查询。

iFinD 认证体系:
  refresh_token (长期, 用户配置) → access_token (7天有效, 最多20个IP)
  access_token 过期后自动调用 update_access_token 刷新。

QPS 限制:
  - 单函数: 10 QPS
  - 账户总计: 20 QPS

单次请求行数限制:
  - THS_HQ / THS_HF: 50,000 行
  - THS_BD: 10,000 行
"""

from __future__ import annotations

import logging
import time
from typing import Any

import pandas as pd
import requests

logger = logging.getLogger(__name__)

# ── 错误码定义 ──────────────────────────────────────────────────────
# iFinD 返回 errorcode != 0 表示调用异常
_TOKEN_ERROR_CODES = {-1010, -1011, -1012}  # token 相关错误
_QUOTA_ERROR_CODES = {-1020, -1021, -4301, -4318}  # 额度不足 (-4301: weekly, -4318: monthly)
_RATE_LIMIT_CODES = {-1030}  # 频率限制


class ThsFetchError(Exception):
    """iFinD API 调用失败。"""


class ThsTokenError(ThsFetchError):
    """access_token 无效或已过期。"""


class ThsQuotaError(ThsFetchError):
    """数据额度不足。"""


class ThsRateLimitError(ThsFetchError):
    """触发 QPS 限流。"""


class ThsClient:
    """封装同花顺 iFinD HTTP API，处理双层令牌、限流和重试。

    初始化参数优先从 config/settings.yaml 的 ifind 段读取，
    也可通过环境变量 MYMCP__IFIND__REFRESH_TOKEN 等覆盖。
    """

    AUTH_URL = "https://quantapi.51ifind.com/api/v1"
    DEFAULT_BASE_URL = "https://quantapi.51ifind.com/api/v1"
    ACCESS_TOKEN_TTL = 7 * 24 * 3600  # 7 天 (秒)
    TOKEN_REFRESH_BUFFER = 3600  # 提前 1 小时刷新

    def __init__(
        self,
        refresh_token: str,
        base_url: str = "",
        retry: int = 3,
        retry_sleep: float = 5.0,
        rate_limit_sleep: float = 0.1,
    ) -> None:
        if not refresh_token:
            raise ThsTokenError(
                "refresh_token 为空! 请在 config/settings.yaml 的 ifind.refresh_token 中配置，"
                "或设置环境变量 MYMCP__IFIND__REFRESH_TOKEN。"
            )
        self.refresh_token = refresh_token
        self.base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")
        self.retry = retry
        self.retry_sleep = retry_sleep
        self.rate_limit_sleep = rate_limit_sleep

        self._access_token: str | None = None
        self._token_obtained_at: float = 0.0

    # ── Token 管理 ──────────────────────────────────────────────────

    def _auth_headers(self) -> dict[str, str]:
        """认证端点使用 refresh_token。"""
        return {
            "Content-Type": "application/json",
            "refresh_token": self.refresh_token,
        }

    def _data_headers(self) -> dict[str, str]:
        """数据端点使用 access_token。"""
        self._ensure_access_token()
        assert self._access_token
        return {
            "Content-Type": "application/json",
            "access_token": self._access_token,
        }

    def _ensure_access_token(self) -> None:
        """如果 access_token 未获取或即将过期，自动刷新。"""
        now = time.time()
        if (
            self._access_token
            and now < self._token_obtained_at + self.ACCESS_TOKEN_TTL - self.TOKEN_REFRESH_BUFFER
        ):
            return

        if self._access_token:
            # 已有 token，尝试刷新
            self._update_access_token()
        else:
            # 首次获取
            self._get_access_token()

    def _get_access_token(self) -> None:
        """首次获取 access_token。"""
        url = f"{self.AUTH_URL}/get_access_token"
        for attempt in range(1, self.retry + 1):
            try:
                resp = requests.post(url, headers=self._auth_headers(), json={}, timeout=30)
                resp.raise_for_status()
                body = resp.json()

                if body.get("errorcode", 0) != 0:
                    raise ThsTokenError(
                        f"获取 access_token 失败: errorcode={body.get('errorcode')} "
                        f"errmsg={body.get('errmsg')}"
                    )

                token = body.get("data", {}).get("access_token", "")
                if not token:
                    raise ThsTokenError(f"响应中无 access_token: {body}")

                self._access_token = token
                self._token_obtained_at = time.time()
                logger.info("iFinD access_token 获取成功")
                return

            except ThsTokenError:
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise ThsTokenError(
                        f"获取 access_token 失败 ({self.retry}次重试): {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("获取 token 失败，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)

    def _update_access_token(self) -> None:
        """刷新已有的 access_token。"""
        url = f"{self.AUTH_URL}/update_access_token"
        for attempt in range(1, self.retry + 1):
            try:
                resp = requests.post(url, headers=self._auth_headers(), json={}, timeout=30)
                resp.raise_for_status()
                body = resp.json()

                if body.get("errorcode", 0) != 0:
                    # 刷新失败，尝试重新获取
                    logger.warning("刷新 access_token 失败，尝试重新获取: %s", body.get("errmsg"))
                    self._access_token = None
                    self._get_access_token()
                    return

                token = body.get("data", {}).get("access_token", "")
                if not token:
                    # 刷新响应无 token，尝试重新获取
                    self._access_token = None
                    self._get_access_token()
                    return

                self._access_token = token
                self._token_obtained_at = time.time()
                logger.info("iFinD access_token 刷新成功")
                return

            except ThsTokenError:
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise ThsTokenError(
                        f"刷新 access_token 失败 ({self.retry}次重试): {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("刷新 token 失败，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)

    # ── 通用请求 ────────────────────────────────────────────────────

    def _post(self, endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST 请求到数据端点，自动处理限流和重试。"""
        url = f"{self.base_url}{endpoint}"
        for attempt in range(1, self.retry + 1):
            time.sleep(self.rate_limit_sleep)
            try:
                resp = requests.post(
                    url, json=payload, headers=self._data_headers(), timeout=60
                )
                resp.raise_for_status()
                body: dict[str, Any] = resp.json()

                errorcode = body.get("errorcode", 0)
                if errorcode == 0:
                    return body

                # token 错误: 刷新后重试
                if errorcode in _TOKEN_ERROR_CODES:
                    logger.warning("access_token 失效 (errorcode=%d)，自动刷新", errorcode)
                    self._access_token = None
                    self._ensure_access_token()
                    if attempt < self.retry:
                        continue
                    raise ThsTokenError(
                        f"access_token 反复失效: errorcode={errorcode} errmsg={body.get('errmsg')}"
                    )

                # 额度不足: 不可恢复
                if errorcode in _QUOTA_ERROR_CODES:
                    raise ThsQuotaError(
                        f"数据额度不足: errorcode={errorcode} errmsg={body.get('errmsg')}"
                    )

                # 限流: 等待后重试
                if errorcode in _RATE_LIMIT_CODES:
                    wait = self.retry_sleep * attempt
                    logger.warning("触发 QPS 限流，等待 %.0fs (attempt %d/%d)", wait, attempt, self.retry)
                    time.sleep(wait)
                    if attempt == self.retry:
                        raise ThsRateLimitError(
                            f"限流重试耗尽 ({self.retry}次): errorcode={errorcode}"
                        )
                    continue

                # 其他错误: 查询错误消息后抛出
                errmsg = body.get("errmsg", "")
                if not errmsg:
                    errmsg = self._get_error_message(errorcode)
                raise ThsFetchError(
                    f"API 调用失败: endpoint={endpoint} errorcode={errorcode} errmsg={errmsg}"
                )

            except (ThsTokenError, ThsQuotaError, ThsRateLimitError, ThsFetchError):
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise ThsFetchError(
                        f"POST {endpoint} 失败 ({self.retry}次重试): {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("请求异常，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)
        return {}

    # ── 数据接口 ────────────────────────────────────────────────────

    def ths_hq(
        self,
        codes: str,
        indicators: str,
        startdate: str,
        enddate: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_HQ — 历史行情数据。单次限制 50,000 行。

        :param codes: 证券代码，逗号分隔，如 "300033.SZ,600030.SH"
        :param indicators: 指标，逗号分隔，如 "open,high,low,close,volume"
        :param startdate: 开始日期 YYYY-MM-DD
        :param enddate: 结束日期 YYYY-MM-DD
        :param functionpara: 函数参数，如 {"Interval":"D","CPS":"3","Fill":"Blank"}
        """
        payload: dict[str, Any] = {
            "codes": codes,
            "indicators": indicators,
            "startdate": startdate,
            "enddate": enddate,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/cmd_history_quotation", payload)

    def ths_ds(
        self,
        codes: str,
        indipara: list[dict[str, Any]],
        startdate: str,
        enddate: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_DS — 日期序列数据。单次限制 50,000 行。

        THS_DS 必须使用 indipara 数组格式，indicators 字符串格式对此接口无效。

        :param codes: 证券代码，逗号分隔
        :param indipara: 指标参数列表，[{"indicator": "ths_pe_ttm_stock", "indiparams": ["", "100"]}]
                         每个元素的 indiparams 对应该指标的参数（无参数时传空列表 []）
        :param startdate: 开始日期 YYYY-MM-DD
        :param enddate: 结束日期 YYYY-MM-DD
        :param functionpara: 函数参数，如 {"Fill": "Blank", "Interval": "D"}
        """
        payload: dict[str, Any] = {
            "codes": codes,
            "indipara": indipara,
            "startdate": startdate,
            "enddate": enddate,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/date_sequence", payload)

    def ths_bd(
        self,
        codes: str,
        indipara: list[dict[str, Any]],
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_BD — 基础数据/财务报表。单次限制 10,000 行。

        THS_BD 必须使用 indipara 数组格式，indicators 字符串格式会返回 -4210 错误。

        :param codes: 证券代码，逗号分隔，如 "300033.SZ,600030.SH"
        :param indipara: 指标参数列表，[{"indicator": "ths_name_stock", "indiparams": []}]
                         每个元素的 indiparams 对应该指标的参数（无参数时传空列表 []）
        :param functionpara: 函数参数，如 {"Fill": "Blank"}
        """
        payload: dict[str, Any] = {
            "codes": codes,
            "indipara": indipara,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/basic_data_service", payload)

    def ths_hf(
        self,
        codes: str,
        indicators: str,
        startdate: str,
        enddate: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_HF — 高频序列（分钟K线）。单次限制 50,000 行。

        :param codes: 证券代码
        :param indicators: 指标
        :param startdate: 开始日期
        :param enddate: 结束日期
        :param functionpara: 函数参数，如 {"Interval":"5"} 表示 5 分钟
        """
        payload: dict[str, Any] = {
            "codes": codes,
            "indicators": indicators,
            "startdate": startdate,
            "enddate": enddate,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/high_frequency", payload)

    def ths_rt(
        self,
        codes: str,
        indicators: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_RT — 实时行情快照。

        :param codes: 证券代码
        :param indicators: 指标
        :param functionpara: 函数参数
        """
        payload: dict[str, Any] = {
            "codes": codes,
            "indicators": indicators,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/real_time_quotation", payload)

    def ths_edb(
        self,
        indicators: str,
        startdate: str,
        enddate: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """THS_EDB — 宏观经济数据库。

        EDB 接口通过 indicators 传递指标代码（M/L/S/G 前缀），不需要 codes 参数。

        :param indicators: EDB 指标代码，逗号分隔，如 "M002826730,L001618123"
        :param startdate: 开始日期 YYYY-MM-DD
        :param enddate: 结束日期 YYYY-MM-DD
        :param functionpara: 函数参数
        """
        payload: dict[str, Any] = {
            "indicators": indicators,
            "startdate": startdate,
            "enddate": enddate,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/edb_service", payload)

    def data_pool(
        self,
        reportname: str,
        functionpara: dict[str, str],
        outputpara: str,
    ) -> dict[str, Any]:
        """data_pool — 专题报表查询（板块成份、指数成份、进出记录等）。

        :param reportname: 报表ID，如 "p03291"(板块成份), "p03473"(指数成份)
        :param functionpara: 报表参数，如 {"date":"20260401","blockname":"001005010"}
        :param outputpara: 输出字段，逗号分隔，如 "p03291_f001,p03291_f002,p03291_f003"

        注意: data_pool 的日期格式为 YYYYMMDD（无连字符），与其他 API 不同。
        """
        payload: dict[str, Any] = {
            "reportname": reportname,
            "functionpara": functionpara,
            "outputpara": outputpara,
        }
        return self._post("/data_pool", payload)

    def get_trade_dates(
        self,
        marketcode: str,
        startdate: str,
        enddate: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """查询交易日历。

        :param marketcode: 交易所代码，如 "212001" (上交所)
        :param startdate: 开始日期
        :param enddate: 结束日期
        :param functionpara: 函数参数
        """
        payload: dict[str, Any] = {
            "marketcode": marketcode,
            "startdate": startdate,
            "enddate": enddate,
        }
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/get_trade_dates", payload)

    def get_data_volume(self) -> dict[str, Any]:
        """查询当前账户数据额度使用情况。"""
        return self._post("/get_data_volume", {})

    def get_thscode(
        self,
        seccode: str = "",
        secname: str = "",
        mode: str = "",
        sectype: str = "",
    ) -> dict[str, Any]:
        """代码转换/查询。

        :param seccode: 证券代码
        :param secname: 证券名称
        :param mode: 转换模式
        :param sectype: 证券类型
        """
        payload: dict[str, Any] = {}
        if seccode:
            payload["seccode"] = seccode
        if secname:
            payload["secname"] = secname
        if mode:
            payload["mode"] = mode
        if sectype:
            payload["sectype"] = sectype
        return self._post("/get_thscode", payload)

    def report_query(
        self,
        codes: str,
        functionpara: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """公告查询。

        :param codes: 证券代码
        :param functionpara: 查询参数
        """
        payload: dict[str, Any] = {"codes": codes}
        if functionpara:
            payload["functionpara"] = functionpara
        return self._post("/report_query", payload)

    def _get_error_message(self, errorcode: int) -> str:
        """查询错误码对应的错误消息。"""
        try:
            body = self._post("/get_error_message", {"errorcode": errorcode})
            return body.get("errmsg", f"未知错误 (errorcode={errorcode})")
        except Exception:
            return f"未知错误 (errorcode={errorcode})"

    # ── 便捷方法: 将 tables 响应转为 DataFrame ──────────────────────

    @staticmethod
    def tables_to_dataframe(response: dict[str, Any]) -> pd.DataFrame:
        """将 iFinD tables 响应格式转为 pandas DataFrame。

        iFinD 返回格式:
        {
          "tables": [
            {"id": "300033.SZ", "time": [...], "open": [...], "close": [...]},
            {"id": "600030.SH", "time": [...], "open": [...], "close": [...]}
          ]
        }

        转换为扁平 DataFrame，每行一条记录，增加 thscode 列标识证券代码。
        """
        tables = response.get("tables")
        if not tables:
            return pd.DataFrame()

        all_dfs: list[pd.DataFrame] = []
        for table in tables:
            thscode = table.get("id", "")
            # 提取除 id 外的所有列
            col_data: dict[str, Any] = {}
            for key, value in table.items():
                if key == "id":
                    continue
                if isinstance(value, list):
                    col_data[key] = value

            if not col_data:
                continue

            df = pd.DataFrame(col_data)
            df.insert(0, "thscode", thscode)
            all_dfs.append(df)

        if not all_dfs:
            return pd.DataFrame()
        return pd.concat(all_dfs, ignore_index=True)


# ── 工厂函数 ────────────────────────────────────────────────────────

def create_ths_client(**overrides: Any) -> ThsClient:
    """从全局配置创建 ThsClient 实例。

    优先级: overrides > 环境变量 > config/settings.yaml > 默认值
    """
    import os

    # 尝试从全局配置读取
    ifind_cfg: dict[str, Any] = {}
    try:
        from data.pipeline.base.config import get_config
        cfg = get_config()
        ifind_cfg = cfg.get("ifind") or {}
        if isinstance(ifind_cfg, str):
            ifind_cfg = {}
    except (ImportError, Exception):
        pass

    refresh_token = overrides.get("refresh_token") or os.environ.get(
        "MYMCP__IFIND__REFRESH_TOKEN", ""
    ) or (ifind_cfg.get("refresh_token") if isinstance(ifind_cfg, dict) else "") or ""

    base_url = overrides.get("base_url") or os.environ.get(
        "MYMCP__IFIND__BASE_URL", ""
    ) or (ifind_cfg.get("base_url") if isinstance(ifind_cfg, dict) else "") or ""

    retry = int(
        overrides.get("retry")
        or os.environ.get("MYMCP__IFIND__RETRY", "")
        or (ifind_cfg.get("retry") if isinstance(ifind_cfg, dict) else "")
        or 3
    )

    rate_limit_sleep = float(
        overrides.get("rate_limit_sleep")
        or os.environ.get("MYMCP__IFIND__RATE_LIMIT_SLEEP", "")
        or (ifind_cfg.get("rate_limit_sleep") if isinstance(ifind_cfg, dict) else "")
        or 0.1
    )

    return ThsClient(
        refresh_token=refresh_token,
        base_url=base_url,
        retry=retry,
        rate_limit_sleep=rate_limit_sleep,
    )
