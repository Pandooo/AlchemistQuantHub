"""钢联 Mysteel Client API 客户端 — 逆向自 Excel 插件和伴侣 App。

基于 https://client.mysteel.com 的内部 Web API，提供:
  - 关键词搜索 / 分类树浏览 / 指标发现
  - SM2 签名生成 (Re-R-Request) → 解锁需要签名的端点
  - Token 零配置: 自动从 ~/mySteel/liteshareinfo.json 读取

SM2 签名:
  PEM 公钥通过 lldb attach 从伴侣 App 进程内存提取。
  加密使用 App 自带的 libcrypto.1.1.dylib (OpenSSL SM2)，保证格式一致。
  输出格式: "04" + hex(C1.x || C1.y || C3 || C2)，220 chars。
"""

from __future__ import annotations

import base64
import configparser
import json
import logging
import time
from pathlib import Path
from typing import Any

import requests


def _json_bytes(payload: Any) -> bytes:
    """JSON 序列化为 UTF-8 bytes, 保留中文 (不 escape)."""
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")

logger = logging.getLogger(__name__)


# ── SM2 签名生成器 ────────────────────────────────────────────────────
# Re-R-Request = "04" + hex(C1.x || C1.y || C3 || C2)
# 其中 C1/C3/C2 是 SM2 加密当前毫秒时间戳的输出
#
# 实现方式: 通过 ctypes 调用 App 自带的 libcrypto.1.1.dylib (OpenSSL SM2)
# 公钥: 通过 lldb attach 从伴侣 App 进程内存提取的 PEM 格式 SM2 公钥
# ─────────────────────────────────────────────────────────────────────

# SM2 PEM 公钥 — 从伴侣 App 进程内存 (Sm2TimeStampEncrypt 参数) 提取
# 提取方式: lldb attach → breakpoint at CEncryptUtil::Sm2TimeStampEncrypt
#          → memory read x1 (QString& key) → UTF-16 decode
_SM2_PEM_KEY = (
    b"-----BEGIN PUBLIC KEY-----\n"
    b"MFkwEwYHKoZIzj0CAQYIKoEcz1UBgi0DQgAE+/dAWuvHBECLNzilp/v3UGoigndK\n"
    b"voq2AxCJckAFLc2hyeppAyp0QscSK3TNFRrCmyIAhd0rUdGxVdr+cGi7+g==\n"
    b"-----END PUBLIC KEY-----\n"
)

# App 自带的 libcrypto 路径 (macOS arm64)
_LIBCRYPTO_PATH = (
    "/Applications/钢联智能版终端LITE.app/Contents/Frameworks/libcrypto.1.1.dylib"
)


def _generate_re_r_request(timestamp_ms: int | None = None) -> str:
    """生成 Re-R-Request 头 (SM2 加密时间戳)。

    使用 App 自带的 libcrypto.1.1.dylib 做 SM2 加密，
    保证输出格式与原生代码完全一致。

    流程:
      1. PEM → EVP_PKEY → EVP_PKEY_set_alias_type(SM2)
      2. EVP_PKEY_encrypt → DER 密文
      3. ASN.1 解析 DER → C1(x,y) + C3(hash) + C2(cipher)
      4. 拼接: "04" + hex(x || y || c3 || c2)

    :param timestamp_ms: 毫秒时间戳，默认当前时间
    :return: "04..." 格式的 220 字符 hex 字符串
    :raises MysteelFetchError: libcrypto 不可用或加密失败
    """
    import ctypes

    if timestamp_ms is None:
        timestamp_ms = int(time.time() * 1000)
    plaintext = str(timestamp_ms).encode()

    libcrypto_path = Path(_LIBCRYPTO_PATH)
    if not libcrypto_path.exists():
        raise MysteelFetchError(
            f"libcrypto 不存在: {_LIBCRYPTO_PATH}\n"
            "需要安装钢联智能版终端LITE App。"
        )

    try:
        crypto = ctypes.CDLL(str(libcrypto_path))
    except OSError as e:
        raise MysteelFetchError(f"加载 libcrypto 失败: {e}") from e

    # 设置函数签名
    for name, restype, argtypes in [
        ("BIO_new_mem_buf", ctypes.c_void_p, [ctypes.c_char_p, ctypes.c_int]),
        ("PEM_read_bio_PUBKEY", ctypes.c_void_p, [ctypes.c_void_p] * 4),
        ("EVP_PKEY_CTX_new", ctypes.c_void_p, [ctypes.c_void_p] * 2),
        ("EVP_PKEY_encrypt_init", ctypes.c_int, [ctypes.c_void_p]),
        ("EVP_PKEY_encrypt", ctypes.c_int, [
            ctypes.c_void_p, ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_size_t),
            ctypes.c_char_p, ctypes.c_size_t,
        ]),
        ("EVP_PKEY_set_alias_type", ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]),
        ("BIO_free", ctypes.c_int, [ctypes.c_void_p]),
        ("EVP_PKEY_free", ctypes.c_void_p, [ctypes.c_void_p]),
        ("EVP_PKEY_CTX_free", ctypes.c_void_p, [ctypes.c_void_p]),
    ]:
        fn = getattr(crypto, name)
        fn.restype = restype
        fn.argtypes = argtypes

    # PEM → EVP_PKEY
    bio = crypto.BIO_new_mem_buf(_SM2_PEM_KEY, len(_SM2_PEM_KEY))
    pkey = crypto.PEM_read_bio_PUBKEY(bio, None, None, None)
    crypto.BIO_free(bio)
    if not pkey:
        raise MysteelFetchError("SM2 公钥解析失败")

    try:
        # 设置 key type 为 SM2 (NID_sm2 = 1172)
        crypto.EVP_PKEY_set_alias_type(pkey, 1172)
        ctx = crypto.EVP_PKEY_CTX_new(pkey, None)
        ret = crypto.EVP_PKEY_encrypt_init(ctx)
        if ret != 1:
            raise MysteelFetchError(f"EVP_PKEY_encrypt_init 失败: {ret}")

        # 获取输出大小
        out_len = ctypes.c_size_t(0)
        ret = crypto.EVP_PKEY_encrypt(
            ctx, None, ctypes.byref(out_len), plaintext, len(plaintext)
        )
        if ret != 1:
            raise MysteelFetchError(f"EVP_PKEY_encrypt size query 失败: {ret}")

        # 执行加密
        out_buf = ctypes.create_string_buffer(out_len.value)
        ret = crypto.EVP_PKEY_encrypt(
            ctx, out_buf, ctypes.byref(out_len), plaintext, len(plaintext)
        )
        if ret != 1:
            raise MysteelFetchError(f"EVP_PKEY_encrypt 失败: {ret}")

        crypto.EVP_PKEY_CTX_free(ctx)
    finally:
        crypto.EVP_PKEY_free(pkey)

    # DER → raw (C1||C3||C2)
    der = out_buf.raw[: out_len.value]
    from pyasn1.codec.der import decoder
    from pyasn1.type import univ

    decoded, _ = decoder.decode(der, asn1Spec=univ.Sequence())
    x_hex = format(int(decoded[0]), "064x")
    y_hex = format(int(decoded[1]), "064x")
    c3_hex = bytes(decoded[2]).hex()
    c2_hex = bytes(decoded[3]).hex()

    return "04" + x_hex + y_hex + c3_hex + c2_hex


# ── 异常层次 ──────────────────────────────────────────────────────────

class MysteelFetchError(Exception):
    """Mysteel API 调用失败。"""


class MysteelTokenError(MysteelFetchError):
    """Token/会话 无效或已过期。"""


class MysteelRateLimitError(MysteelFetchError):
    """触发请求频率限制。"""


# ═══════════════════════════════════════════════════════════════════════
#  MDS API 3.0 — 官方文档接口
# ═══════════════════════════════════════════════════════════════════════

class MysteelMdsClient:
    """封装 MDS API 3.0，处理 token、分页、批量和重试。

    初始化参数优先从 config/settings.yaml 的 mysteel 段读取，
    也可通过环境变量 MYMCP__MYSTEEL__ACCESS_TOKEN 覆盖。
    """

    DEFAULT_API_URL = "https://mds.mysteel.com/dynamic/order/api/JObfHKN/A"

    def __init__(
        self,
        access_token: str,
        api_url: str = "",
        retry: int = 3,
        retry_sleep: float = 5.0,
        rate_limit_sleep: float = 0.3,
    ) -> None:
        if not access_token:
            raise MysteelTokenError(
                "access_token 为空! 请在 config/settings.yaml 的 mysteel.access_token 中配置，"
                "或设置环境变量 MYMCP__MYSTEEL__ACCESS_TOKEN。"
            )
        self.access_token = access_token
        self.api_url = (api_url or self.DEFAULT_API_URL).rstrip("/")
        self.retry = retry
        self.retry_sleep = retry_sleep
        self.rate_limit_sleep = rate_limit_sleep

    # ── 通用请求 ────────────────────────────────────────────────────

    def _post(self, info_or_data: str, payload: dict[str, Any]) -> dict[str, Any]:
        """POST 请求到 MDS 统一端点，自动处理重试。

        :param info_or_data: "info" (获取指标信息) 或 "data" (获取指标数据)
        :param payload: 请求体
        """
        headers = {
            "Content-Type": "application/json",
            "accessTokenSign": self.access_token,
            "infoOrData": info_or_data,
        }
        for attempt in range(1, self.retry + 1):
            time.sleep(self.rate_limit_sleep)
            try:
                resp = requests.post(
                    self.api_url, json=payload, headers=headers, timeout=60
                )
                resp.raise_for_status()
                body: dict[str, Any] = resp.json()

                code = str(body.get("code", ""))
                if code == "200":
                    return body

                success = body.get("success", False)
                message = body.get("message", "")

                # Token 错误
                if "token" in message.lower() or "sign" in message.lower():
                    raise MysteelTokenError(
                        f"MDS API token 无效: code={code} message={message}"
                    )

                # 其他业务错误
                if attempt == self.retry:
                    raise MysteelFetchError(
                        f"MDS API 调用失败: code={code} success={success} message={message}"
                    )

                wait = self.retry_sleep * attempt
                logger.warning(
                    "MDS API 异常 (code=%s), %.0fs 后重试 %d/%d: %s",
                    code, wait, attempt, self.retry, message,
                )
                time.sleep(wait)

            except (MysteelTokenError, MysteelFetchError):
                raise
            except Exception as e:
                if attempt == self.retry:
                    raise MysteelFetchError(
                        f"MDS API 请求失败 ({self.retry}次重试): {e}"
                    ) from e
                wait = 2 ** attempt
                logger.warning("请求异常，%ds 后重试 %d/%d: %s", wait, attempt, self.retry, e)
                time.sleep(wait)
        return {}

    # ── 方法 I: 获取指标信息 ──────────────────────────────────────────

    def fetch_catalog_page(
        self,
        page_num: int = 1,
        page_size: int = 200,
        include_info: bool = True,
    ) -> dict[str, Any]:
        """获取指标信息的单页。

        :param page_num: 页码 (从 1 开始)
        :param page_size: 每页条数
        :param include_info: 是否返回指标维度信息
        :return: API 原始响应 (含 data.total 和 data.list)
        """
        payload = {
            "pageNum": page_num,
            "pageSize": page_size,
            "includeInfo": include_info,
        }
        return self._post("info", payload)

    def fetch_catalog_all(self, page_size: int = 200) -> list[dict[str, Any]]:
        """遍历所有页面，获取全量指标信息。

        :param page_size: 每页条数
        :return: 全量指标元数据列表
        """
        all_items: list[dict[str, Any]] = []
        page_num = 1

        # 获取第一页，确定总数
        resp = self.fetch_catalog_page(page_num=1, page_size=page_size)
        data = resp.get("data", {})
        total = data.get("total", 0)
        items = data.get("list", [])
        all_items.extend(items)
        logger.info("Mysteel 目录: 总计 %d 个指标, 首页获取 %d 个", total, len(items))

        if total <= page_size:
            return all_items

        # 遍历剩余页面
        import math
        total_pages = math.ceil(total / page_size)
        for page_num in range(2, total_pages + 1):
            resp = self.fetch_catalog_page(page_num=page_num, page_size=page_size)
            data = resp.get("data", {})
            items = data.get("list", [])
            all_items.extend(items)
            logger.info("  第 %d/%d 页, 累计 %d 个", page_num, total_pages, len(all_items))

        logger.info("Mysteel 目录拉取完成: %d 个指标", len(all_items))
        return all_items

    # ── 方法 II: 获取指标数据 ────────────────────────────────────────

    def fetch_data(
        self,
        index_codes: list[str],
        start_time: str,
        end_time: str,
        order: str = "asc",
    ) -> dict[str, Any]:
        """获取指标数据 (单批，最多 150 个 code)。

        :param index_codes: 指标编码列表 (最多 150 个)
        :param start_time: 开始日期 YYYY-MM-DD
        :param end_time: 结束日期 YYYY-MM-DD
        :param order: 排序 asc/desc
        :return: API 原始响应 (含 data 数组，每个元素包含 dataList)
        """
        if len(index_codes) > 150:
            raise ValueError(f"单次最多 150 个指标编码，当前 {len(index_codes)} 个")

        payload = {
            "indexCodes": index_codes,
            "startTime": start_time,
            "endTime": end_time,
            "order": order,
        }
        return self._post("data", payload)

    def fetch_data_batch(
        self,
        index_codes: list[str],
        start_time: str,
        end_time: str,
        order: str = "asc",
        batch_size: int = 150,
    ) -> list[dict[str, Any]]:
        """批量获取指标数据，自动按 batch_size 分批。

        :return: 所有批次的 data 数组合并后的列表
        """
        all_data: list[dict[str, Any]] = []
        for i in range(0, len(index_codes), batch_size):
            batch = index_codes[i:i + batch_size]
            logger.info(
                "获取数据: 批次 %d/%d (%d 个指标)",
                i // batch_size + 1,
                (len(index_codes) + batch_size - 1) // batch_size,
                len(batch),
            )
            resp = self.fetch_data(batch, start_time, end_time, order)
            data = resp.get("data", [])
            if isinstance(data, list):
                all_data.extend(data)
        return all_data


# ═══════════════════════════════════════════════════════════════════════
#  Client API — 逆向自 Excel 插件 (experimental)
# ═══════════════════════════════════════════════════════════════════════

class MysteelClientApi:
    """封装钢联内部 Client API，提供搜索/浏览/数据获取能力。

    从 Excel 插件和伴侣 App 逆向发现的 API 端点。

    三条路径、三种认证:
      L1  Header `token` (明文) → `/mysteel-api/*` 的大部分端点
        来源: 自动从 ~/mySteel/liteshareinfo.json 读取

      L2  Header `token` (明文) + Header `Re-R-Request` (SM2 签名时间戳)
          → `/mysteel-api/intelligent/data/framework/tree` 等
        签名: App 自带 libcrypto.1.1.dylib 生成, 220 字符 hex

      L3  Header `token` (**加密**) → `/mysteelsearch/*` 搜索/历史数据端点
        来源: ~/mySteel/encrypted_token.txt (refresh_encrypted_token.py 抓取)
        原理: 明文 token 用服务端分发的 publicKey 做 AES-GCM, IV 随机
             body 永远明文 (L3 不加密 body, 只加密 token)

    无需签名的 L1 端点: listFrameByCnName, getCategoryIdsByToken, getLoginUserInfo,
                      keepalive, tree/new, index(filter=0)
    需要 SM2 的 L2 端点: getCategoryTree
    需要加密 token 的 L3 端点: /mysteelsearch/index/listValue (历史数据),
                              /mysteelsearch/index/quickFetchIndex (搜索+最新值),
                              /mysteelsearch/search/searchIndex2 (全文搜索),
                              /mysteelsearch/search/recommendNews (推荐新闻)
    """

    BASE_URL = "https://client.mysteel.com"

    def __init__(
        self,
        token: str,
        base_url: str = "",
        retry: int = 3,
        rate_limit_sleep: float = 0.3,
    ) -> None:
        if not token:
            raise MysteelTokenError(
                "Client API token 为空!\n"
                "获取方式: 打开钢联智能版终端LITE App 并登录，"
                "token 自动写入 ~/mySteel/liteshareinfo.json。\n"
                "也可手动配置: config/settings.yaml → mysteel.client_token"
            )
        self.token = token
        self.base_url = (base_url or self.BASE_URL).rstrip("/")
        self.retry = retry
        self.rate_limit_sleep = rate_limit_sleep
        self._sm2_available: bool | None = None  # lazy check

        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 6.2; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/108.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json;charset=utf-8",
            "token": self.token,
            "Referer": "https://client.mysteel.com/mysteel-client-data-ui/",
            "clientversion": "1.0.0",
            "language": "zh_CN",
        })

    # ── 设备指纹 + SM2 签名 ─────────────────────────────────────

    def _sync_device_fingerprint(self) -> None:
        """每次请求前从 liteshareinfo.json 实时同步设备指纹。

        App 的 machineCode 中 MAC 地址部分可能因虚拟网卡变化,
        必须实时读取而非缓存, 保证与 App 当前使用的指纹完全一致。
        """
        fp = _read_device_fingerprint_live()
        if fp:
            self._session.headers.update(fp)
        self._session.headers["_req_time"] = str(int(time.time() * 1000))

    def _inject_sm2_header(self) -> None:
        """为当前请求注入 Re-R-Request 头 (SM2 加密时间戳)。"""
        if self._sm2_available is None:
            self._sm2_available = Path(_LIBCRYPTO_PATH).exists()
        if not self._sm2_available:
            return
        try:
            self._session.headers["Re-R-Request"] = _generate_re_r_request()
        except Exception as e:
            logger.debug("SM2 签名生成失败 (降级为无签名): %s", e)

    def _get_signed(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET 请求，带 Re-R-Request 签名。"""
        self._inject_sm2_header()
        return self._get(path, params)

    def _post_signed(self, path: str, payload: Any) -> dict[str, Any]:
        """POST 请求，带 Re-R-Request 签名。"""
        self._inject_sm2_header()
        return self._post_json(path, payload)

    # ── 通用请求 ──────────────────────────────────────────────────

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """GET 请求，自动重试。"""
        url = f"{self.base_url}{path}"
        for attempt in range(1, self.retry + 1):
            self._sync_device_fingerprint()
            time.sleep(self.rate_limit_sleep)
            try:
                resp = self._session.get(url, params=params, timeout=30)
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                if attempt == self.retry:
                    raise MysteelFetchError(f"GET {path} 失败: {e}") from e
                wait = 2 ** attempt
                logger.warning("请求异常，%ds 后重试: %s", wait, e)
                time.sleep(wait)
        return {}

    def _post_json(self, path: str, payload: Any) -> dict[str, Any]:
        """POST JSON 请求，自动重试。"""
        url = f"{self.base_url}{path}"
        for attempt in range(1, self.retry + 1):
            self._sync_device_fingerprint()
            time.sleep(self.rate_limit_sleep)
            try:
                resp = self._session.post(url, json=payload, timeout=30)
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                if attempt == self.retry:
                    raise MysteelFetchError(f"POST {path} 失败: {e}") from e
                wait = 2 ** attempt
                logger.warning("请求异常，%ds 后重试: %s", wait, e)
                time.sleep(wait)
        return {}

    # ── 搜索方法 (已验证可用) ────────────────────────────────────

    def search_frame(self, query: str, size: int = 20) -> list[dict[str, Any]]:
        """中文关键词搜索框架路径。

        这是当前最可靠的搜索方式。返回匹配的框架节点列表，
        每个节点包含完整路径 (如 "黑色|钢铁数据库|螺纹钢|价格|市场价格|上海")
        和 frameIds 层级。

        :param query: 中文搜索词，如 "螺纹钢 上海 现货" 或 "铁矿石 库存"
        :param size: 返回结果数 (默认 20)
        :return: [{"id": GUID, "fullPath": "...", "frameIds": [...]}, ...]
        """
        resp = self._post_json(
            "/mysteel-api/intelligent/data/framework/listFrameByCnName",
            {"query": query, "size": size},
        )
        if resp.get("success"):
            return resp.get("data", [])
        raise MysteelFetchError(
            f"搜索失败: {resp.get('message', resp)}"
        )

    def get_category_ids(self) -> dict[str, list[int]]:
        """获取所有分类 ID。

        :return: {"firstLevelList": [...], "allLevelList": [...]}
        """
        resp = self._post_json(
            "/mysteel-api/intelligent/data/framework/getCategoryIdsByToken",
            {},
        )
        if resp.get("success"):
            return resp.get("data", {})
        raise MysteelFetchError(
            f"获取分类失败: {resp.get('message', resp)}"
        )

    def get_user_info(self) -> dict[str, Any]:
        """获取当前登录用户信息 (验证 token 有效性)。"""
        resp = self._post_json(
            "/mysteel-api/api/common/getLoginUserInfo",
            {},
        )
        if resp.get("data"):
            return resp["data"]
        raise MysteelFetchError(
            f"获取用户信息失败: {resp.get('message', resp)}"
        )

    # ── logout 端点 (2026-04-18 新增, 兜底释放设备限额) ────────────────
    #
    # 关键: 使用 **GET** 方法 (2026-04-17 已验证可行, POST 返回 404/405)。
    # 两个端点来自 App 二进制 strings:
    #   /mysteel-api/api/common/logout       L1 当前会话
    #   /uniuser-api/v2/common/logout        统一认证层 (更彻底)
    #
    # 双重验证策略: 两个端点都调用, 任一成功即达到释放设备限额的目的。

    def logout(self) -> dict[str, Any]:
        """释放当前 token 对应的 session (L1 层, 精准 logout 本会话)。

        端点: **GET** /mysteel-api/api/common/logout  (非 POST, 这是已验证的)
        用途: 释放 token 占用的设备名额, 避免达到设备上限 (101 错误)。

        **应用场景**:
          - 每次 Python 脚本结束时自动调用, 释放"无头设备"名额
          - 避免 App 重登被拒 (账号同时登录设备数有限)

        **注意**: 会让当前 token 失效! 后续调用该 token 会返回 401。
          - 我们 L3 用的是 App 同一把 token, logout 后 App 也会失效
          - 用户需要重新打开 App (扫码/密码登录即可)
        """
        resp = self._get(
            "/mysteel-api/api/common/logout",
        )
        return resp

    def logout_uniuser(self) -> dict[str, Any]:
        """统一认证层 logout (v2 端点, 更彻底, 释放 uniuser session)。

        端点: **GET** /uniuser-api/v2/common/logout
        """
        resp = self._get(
            "/uniuser-api/v2/common/logout",
        )
        return resp

    def logout_both(self) -> dict[str, Any]:
        """双重 logout: L1 + uniuser-api v2 都调 (推荐, 最彻底清设备槽)。

        即使其中一个失败 (例如返回 401 因为 token 已失效), 另一个也会尝试,
        保证设备槽位被完整释放。

        :return: {"l1": resp_or_err, "v2": resp_or_err, "success": bool}
        """
        result: dict[str, Any] = {"l1": None, "v2": None, "success": False}
        any_success = False
        try:
            result["l1"] = self.logout()
            any_success = True
        except Exception as e:
            result["l1"] = f"failed: {e}"
        try:
            result["v2"] = self.logout_uniuser()
            any_success = True
        except Exception as e:
            result["v2"] = f"failed: {e}"
        result["success"] = any_success
        return result

    # 一级分类根节点 (2026-04-16 确认, 极少变动)
    ROOT_CATEGORIES = [
        {"title": "宏观", "key": -209},
        {"title": "金融", "key": 598559},
        {"title": "黑色", "key": 286819},
        {"title": "有色", "key": -204},
        {"title": "能化", "key": 748190},
        {"title": "建材", "key": 518762},
        {"title": "农产品", "key": 312015},
        {"title": "下游", "key": -203},
        {"title": "专题", "key": 544353},
        {"title": "指数", "key": 537720},
    ]

    def get_category_tree(self, hide_stop: int = 1) -> list[dict[str, Any]]:
        """获取一级分类树 (需 SM2 签名)。

        SM2 签名可用时动态获取; 不可用时返回硬编码列表。
        """
        resp = self._get_signed(
            "/mysteel-api/intelligent/data/framework/tree",
            {"hideStop": hide_stop},
        )
        if resp.get("success") and resp.get("data"):
            return resp["data"]
        # fallback
        return list(self.ROOT_CATEGORIES)

    def get_category_children(self, frame_id: int | str, hide_stop: int = 1) -> list[dict[str, Any]]:
        """展开分类树的子节点。

        :param frame_id: 父节点 ID
        :return: 子节点列表, 每个含 title/key/isLeaf/data.hasIndex
        """
        resp = self._get(
            f"/mysteel-api/intelligent/data/framework/tree/new/{frame_id}",
            {"hideStop": hide_stop, "frameIdTwo": 0},
        )
        if resp.get("success"):
            return resp.get("data", [])
        return []

    def get_indicators(self, frame_id: int | str) -> list[dict[str, Any]]:
        """获取节点下的全部指标 (含完整元数据 + 最新值)。

        **注意: filter 参数必须传 '0'，空字符串会返回 500。**

        返回的 index 对象包含:
        - code, name, unitNameZh, dataTypeName (基础元数据)
        - beginDate, lastDate, updateDate (日期范围)
        - **dataValue** (最新值，如 595)
        - status (1=在维), publishRuleName (发布规则)
        - categoryName (完整分类路径)

        :param frame_id: 有 hasIndex=true 的节点 ID
        :return: [{"index": {"code": "IDxxxx", "dataValue": 595, ...}}, ...]
        """
        resp = self._get(
            "/mysteel-api/intelligent/data/framework/index",
            {"frameId": frame_id, "filter": "0"},
        )
        if resp.get("success"):
            return resp.get("data", [])
        return []

    def get_my_indicators(self) -> dict[str, Any]:
        """获取"我的指标"数据 (用户已添加到面板的指标)。"""
        return self._get("/mysteel-api/api/index/data/indicator")

    def keepalive(self) -> bool:
        """保持会话活跃。"""
        resp = self._get("/mysteel-api/api/common/keepalive", {"from": "ts"})
        return resp.get("success", False)

    # ── L3 加密 token 数据获取 (2026-04-18 攻克) ────────────────

    def _post_encrypted(
        self,
        path: str,
        payload: Any,
        referer: str = "https://client.mysteel.com/search_ui/",
    ) -> dict[str, Any]:
        """POST 到 /mysteelsearch/* 端点, header 用加密 token, body 明文.

        **设备指纹 (2026-04-18 实战验证修正)**:
          早期 pcap 分析误判: iframe 内 JS 的 HTTP 请求看起来不带 deviceId/
          terminalaccountid/source, 但服务端其实通过**其他途径** (Cookie sid +
          TLS session ticket + WebView context) 识别设备身份。
          我们用 Python 直接发 HTTPS 没有这些 App 侧的隐式上下文,
          服务端会把每次请求判定为**新设备登录**, 快速耗尽设备限额 (101 错误)。

          **解决**: 强制注入设备指纹 (与 L1 请求对齐), 让服务端识别为
          "和 App 同一台设备", 不触发新设备登录判定。

        :param path: 端点路径, 如 "/mysteelsearch/index/listValue"
        :param payload: 请求 body (dict/list, 自动 JSON 序列化)
        :param referer: Referer header, 对 listValue 用 search_ui, 其他端点可自定义
        :return: 响应 JSON 字典
        :raises MysteelTokenError: 未配置加密 token
        :raises MysteelFetchError: 请求失败
        """
        enc_token = self._get_encrypted_token()
        url = f"{self.base_url}{path}"
        headers = {
            "sec-ch-ua": '"Chromium";v="109"',
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json;charset=UTF-8",
            "sec-ch-ua-mobile": "?0",
            "User-Agent": self._session.headers.get("User-Agent", ""),
            "token": enc_token,
            "sec-ch-ua-platform": '"Mac OS X"',
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
            "Referer": referer,
            "Accept-Encoding": "gzip, deflate, br",
            "Accept-Language": "zh-CN,zh;q=0.9",
        }
        # 强制注入设备指纹, 避免被识别为无头新设备触发 101 错误
        fp = _read_device_fingerprint_live()
        if fp:
            headers["deviceId"] = fp.get("deviceid", "")
            headers["terminalAccountId"] = fp.get("terminalaccountid", "")
            headers["source"] = fp.get("source", "")
        headers["_req_time"] = str(int(time.time() * 1000))
        # Re-R-Request SM2 签名 (2026-04-21 pcap 实测 App 自己也带, 对齐降低风控风险)
        # libcrypto 不可用时 (非 macOS / 未装 App) 静默跳过, 加密 token 本身已够通过验证
        if self._sm2_available is None:
            self._sm2_available = Path(_LIBCRYPTO_PATH).exists()
        if self._sm2_available:
            try:
                headers["Re-R-Request"] = _generate_re_r_request()
            except Exception as e:
                logger.debug("L3 SM2 签名生成失败 (降级为无签名): %s", e)
        body = _json_bytes(payload)
        for attempt in range(1, self.retry + 1):
            time.sleep(self.rate_limit_sleep)
            try:
                resp = requests.post(url, data=body, headers=headers, timeout=30)
                resp.raise_for_status()
                return resp.json()
            except Exception as e:
                if attempt == self.retry:
                    raise MysteelFetchError(f"POST {path} 失败: {e}") from e
                wait = 2 ** attempt
                logger.warning("请求异常 %ds 后重试: %s", wait, e)
                time.sleep(wait)
        return {}

    def _get_encrypted_token(self) -> str:
        """读取本地缓存的加密 token (每次实时读, 支持 refresh 脚本热更新)."""
        enc_path = Path.home() / "mySteel" / "encrypted_token.txt"
        if not enc_path.exists():
            raise MysteelTokenError(
                "加密 token 未配置。\n"
                "运行刷新脚本获取: "
                "sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py\n"
                f"脚本将写入 {enc_path}"
            )
        token = enc_path.read_text(encoding="utf-8").strip()
        if not token:
            raise MysteelTokenError(f"{enc_path} 为空")
        return token

    def list_value(
        self,
        index_code: str,
        size: int = 9999,
        query: str = "",
    ) -> list[dict[str, Any]]:
        """获取指标的完整历史时序数据 (核心数据拉取接口)。

        端点: POST /mysteelsearch/index/listValue
        返回: List[{"code","dateTime","value","publishTime"}] 按日期升序

        :param index_code: 指标编码, 如 "ID00337161"
        :param size: 返回数据点上限 (9999 即可拿全部历史, 服务端上限未知)
        :param query: 关键词提示 (服务端似乎不严格校验, 可空)
        :return: 数据点列表
        """
        resp = self._post_encrypted(
            "/mysteelsearch/index/listValue",
            {"query": query or index_code, "indexCode": index_code, "size": size},
            referer="https://client.mysteel.com/search_ui/?ts=1776496593293",
        )
        if resp.get("resultCode") == 0:
            return resp.get("data", []) or []
        raise MysteelFetchError(
            f"listValue 失败 [code={resp.get('resultCode')}]: {resp.get('resultMsg', resp)}"
        )

    def quick_fetch_index(self, query: str, size: int = 15) -> list[dict[str, Any]]:
        """按关键词获取指标列表 + 最新值 (L3 搜索接口, 无需历史)。

        端点: POST /mysteelsearch/index/quickFetchIndex
        返回字段: breedName, metricName, indexCode, indexShortName, dataDate, dataValue, ...

        :param query: 关键词 (支持空格分隔多个), 如 "螺纹钢 FOB"
        :return: 指标列表 (每个元素含 indexCode 和 dataValue 最新值)
        """
        resp = self._post_encrypted(
            "/mysteelsearch/index/quickFetchIndex",
            {"query": query, "size": size},
        )
        if resp.get("resultCode") == 0:
            return resp.get("data", []) or []
        raise MysteelFetchError(
            f"quickFetchIndex 失败: {resp.get('resultMsg', resp)}"
        )

    def search_index2(
        self,
        query: str,
        page_no: int = 1,
        page_size: int = 50,
    ) -> dict[str, Any]:
        """全文搜索指标 (L3 高级搜索)。

        端点: POST /mysteelsearch/search/searchIndex2
        :param query: 搜索词
        :param page_no: 页码 (从 1 开始)
        :param page_size: 每页大小
        :return: 原始响应 (含 data / total / pagination)
        """
        return self._post_encrypted(
            "/mysteelsearch/search/searchIndex2",
            {
                "query": query,
                "pageNo": page_no,
                "pageSize": page_size,
                "isAll": False,
                "updateStatus": False,
                "isFilterLimit": False,
                "advancedSearch": True,
            },
            referer="https://client.mysteel.com/search_ui/?ts=1776496593293",
        )


# ═══════════════════════════════════════════════════════════════════════
#  凭证自动发现
# ═══════════════════════════════════════════════════════════════════════

def _read_device_fingerprint_live() -> dict[str, str]:
    """每次调用时从 ~/mySteel/liteshareinfo.json 实时读取设备指纹。

    App 运行时 machineCode 中的 MAC 地址可能因虚拟网卡变化,
    必须每次请求前实时读取, 保证与 App 完全一致。
    服务端通过 deviceid + terminalaccountid + source 三元组识别终端,
    任何不一致都会被视为新终端, 触发绑定上限。
    """
    import json as _json

    fp: dict[str, str] = {}
    shareinfo_path = Path.home() / "mySteel" / "liteshareinfo.json"
    if not shareinfo_path.exists():
        return fp

    try:
        data = _json.loads(shareinfo_path.read_text(encoding="utf-8"))
        machine_code = data.get("machineCode", "")
        account_id = data.get("accountid", "")
        if machine_code:
            fp["deviceid"] = machine_code
        if account_id:
            fp["terminalaccountid"] = str(account_id)
            fp["source"] = str(account_id)
    except Exception as e:
        logger.debug("读取设备指纹失败: %s", e)

    return fp


def _read_ini_credentials() -> dict[str, str]:
    """从 ~/mySteel/MysteelData.ini (Excel 插件配置) 读取凭证。"""
    ini_path = Path.home() / "mySteel" / "MysteelData.ini"
    if not ini_path.exists():
        return {}

    try:
        # INI 文件可能有 BOM
        content = ini_path.read_text(encoding="utf-8-sig")
        parser = configparser.ConfigParser()
        parser.read_string(content)

        username = parser.get("LoginInfo", "userName", fallback="").strip()
        password_raw = parser.get("LoginInfo", "password", fallback="").strip()

        if not username:
            return {}

        return {"username": username, "password": password_raw}
    except Exception as e:
        logger.debug("读取 MysteelData.ini 失败: %s", e)
        return {}


def _read_liteshareinfo_token() -> str:
    """从 ~/mySteel/liteshareinfo.json 读取 Client API token。

    伴侣 App 运行后会写入此文件，包含当前有效的 token。
    格式: {"accountid":"111672", "token":"111672.xxx.PD_01", ...}
    无需手动配置或 mitmproxy 抓包。
    """
    import json as _json

    shareinfo_path = Path.home() / "mySteel" / "liteshareinfo.json"
    if not shareinfo_path.exists():
        return ""

    try:
        data = _json.loads(shareinfo_path.read_text(encoding="utf-8"))
        return data.get("token", "")
    except Exception as e:
        logger.debug("读取 liteshareinfo.json 失败: %s", e)
        return ""


def _get_mysteel_config() -> dict[str, Any]:
    """从全局配置读取 mysteel 段。"""
    try:
        from data.pipeline.base.config import get_config
        cfg = get_config()
        mysteel_cfg = cfg.get("mysteel") or {}
        if isinstance(mysteel_cfg, str):
            return {}
        return mysteel_cfg if isinstance(mysteel_cfg, dict) else {}
    except (ImportError, Exception):
        return {}


# ── 工厂函数 ────────────────────────────────────────────────────────

def create_mysteel_mds_client(**overrides: Any) -> MysteelMdsClient:
    """从全局配置创建 MDS API 客户端。

    优先级: overrides > 环境变量 > config/settings.yaml > 默认值
    """
    import os
    cfg = _get_mysteel_config()

    access_token = (
        overrides.get("access_token")
        or os.environ.get("MYMCP__MYSTEEL__ACCESS_TOKEN", "")
        or cfg.get("access_token", "")
    )
    api_url = (
        overrides.get("api_url")
        or os.environ.get("MYMCP__MYSTEEL__API_URL", "")
        or cfg.get("api_url", "")
    )
    retry = int(overrides.get("retry") or cfg.get("retry", 3))
    rate_limit_sleep = float(overrides.get("rate_limit_sleep") or cfg.get("rate_limit_sleep", 0.3))

    return MysteelMdsClient(
        access_token=access_token,
        api_url=api_url,
        retry=retry,
        rate_limit_sleep=rate_limit_sleep,
    )


def create_mysteel_client_api(**overrides: Any) -> MysteelClientApi:
    """从全局配置创建 Client API 客户端。

    优先级: overrides > 环境变量 > config/settings.yaml > ~/mySteel/liteshareinfo.json

    Token 自动发现: 伴侣 App 运行后会写入 ~/mySteel/liteshareinfo.json,
    无需手动配置。也可通过 settings.yaml 或环境变量覆盖。
    """
    import os
    cfg = _get_mysteel_config()

    token = (
        overrides.get("client_token")
        or os.environ.get("MYMCP__MYSTEEL__CLIENT_TOKEN", "")
        or cfg.get("client_token", "")
        or _read_liteshareinfo_token()
    )
    base_url = (
        overrides.get("client_base_url")
        or cfg.get("client_base_url", "")
    )
    retry = int(overrides.get("retry") or cfg.get("retry", 3))
    rate_limit_sleep = float(overrides.get("rate_limit_sleep") or cfg.get("rate_limit_sleep", 0.3))

    return MysteelClientApi(
        token=token,
        base_url=base_url,
        retry=retry,
        rate_limit_sleep=rate_limit_sleep,
    )
