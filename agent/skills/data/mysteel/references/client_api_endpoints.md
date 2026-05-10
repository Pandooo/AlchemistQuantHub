# 钢联 Client API 端点清单

> 逆向自钢联 Excel 插件 (libMysteelAddin.dylib) + 钢联智能版终端LITE + 前端 JS (mysteel-client-data-ui)。
> 2026-04-17 更新。非官方接口，可能随版本更新变化。

## 认证方式

**Header `token` 认证** — 自动从 `~/mySteel/liteshareinfo.json` 读取 (零配置)。

Token 格式: `{accountId}.{hash}.{suffix}`，例如 `111672.4cd2b6c5c70a2b29c8de415cfca0bd73.PD_01`

Token 来源 (优先级):
1. `config/settings.yaml` → `mysteel.client_token`
2. 环境变量 `AQH__MYSTEEL__CLIENT_TOKEN`
3. `~/mySteel/liteshareinfo.json` (伴侣 App 登录后写入，**推荐**)

Token 有效期: ~15 天 (从 `getLoginUserInfo.expireTime` 确认)。App 重新登录自动续期。

## 安全层级

| 层级 | 机制 | 状态 | 需要的端点 |
|------|------|------|-----------|
| **L1**: Token | Header `token` | ✅ 零配置 | 搜索/浏览/指标发现/保活 |
| **L2**: SM2 签名 | Header `Re-R-Request` | ✅ ctypes+libcrypto | getCategoryTree 等 |
| **L3**: Body 加密 | AES/SM4 加密请求体 | ⏳ 攻关中 | dataValue 历史数据 |
| **L4**: 登录密码 | SM2 加密 | ❌ 不需要 | 用 liteshareinfo.json 绕过 |

## L1 层端点 (仅需 token)

### 1. 框架搜索 (核心搜索能力)

```
POST /mysteel-api/intelligent/data/framework/listFrameByCnName
Body: {"query": "螺纹钢 上海 现货", "size": 20}
Headers: token, Content-Type: application/json;charset=utf-8
```

返回匹配的框架节点列表:
```json
{
  "success": true,
  "data": [
    {
      "id": "D20D20989FE49375E053152E12AC3B12",
      "fullPath": "黑色|钢铁数据库|螺纹钢|价格|市场价格|螺纹钢|上海|HRB400：Φ20",
      "frameIds": ["286819", "462495", "463242", "463243", "463246", "463385", "463800", "463801"]
    }
  ]
}
```

### 2. 展开子节点

```
GET /mysteel-api/intelligent/data/framework/tree/new/{frameId}?hideStop=1&frameIdTwo=0
Headers: token
```

返回子节点列表，每个含 `title`/`key`/`isLeaf`/`data.hasIndex`。

### 3. 获取节点下的指标 (关键！含最新值)

```
GET /mysteel-api/intelligent/data/framework/index?frameId={frameId}&filter=0
Headers: token
```

**注意: `filter=0` 是必须的，空字符串会返回 500。**

返回指标列表 (含最新值):
```json
{"success": true, "data": [
  {
    "index": {
      "code": "ID00337161",
      "name": "螺纹钢：B500B：Φ20-40：出口：FOB价：土耳其（日）",
      "unitNameZh": "美元/吨",
      "dataTypeName": "日",
      "beginDate": "2005-07-01",
      "lastDate": "2026-04-17",
      "dataValue": 595,
      "status": 1,
      "updateDate": "2026-04-17 13:41:54",
      "publishRuleName": "当日发布",
      "categoryName": "行业数据|钢铁|钢铁数据库|价格|汇总价格|螺纹钢"
    }
  }
]}
```

### 4. 获取分类 ID 列表

```
POST /mysteel-api/intelligent/data/framework/getCategoryIdsByToken
Headers: token
Body: {} (空对象)
```

返回 `firstLevelList` (一级) 和 `allLevelList` (全部, 7089 个)。

### 5. 用户信息 (token 有效性验证)

```
POST /mysteel-api/api/common/getLoginUserInfo
Headers: token
Body: {} (空对象)
```

### 6. 保活

```
GET /mysteel-api/api/common/keepalive?from=ts
Headers: token
```

### 7. 关键词搜索 (URL redirect，不推荐直接使用)

```
GET /mysteel-api/api/search/index?keyword=螺纹钢
Headers: token, deviceid, _req_time
```

返回搜索页面 URL (含加密 param)，不直接返回指标数据。**用 listFrameByCnName 代替。**

## L2 层端点 (需 SM2 签名)

**SM2 签名已打通 (2026-04-17)** — 通过 ctypes 调用 App 自带 libcrypto.1.1.dylib。
`MysteelClientApi` 的 `_get_signed()` / `_post_signed()` 自动注入 Re-R-Request 头。

```python
from data.pipeline.clients.mysteel_client import _generate_re_r_request
re_r = _generate_re_r_request()  # "04..." 220 chars
# 底层: ctypes → libcrypto → EVP_PKEY_encrypt(SM2) → DER → ASN.1 → C1||C3||C2 hex
```

### 分类树根节点

```
GET /mysteel-api/intelligent/data/framework/tree?hideStop=1
Headers: token, Re-R-Request
```

返回 10 个根节点 (SM2 签名不可用时 fallback 到硬编码列表)。

## L3 层端点 (加密 token, 2026-04-18 攻克)

### 关键发现

**推翻之前的假设**: 之前以为"L3 body 需要加密", 实际上:
- **body 永远明文** (JSON 或 JSON 数组)
- **加密的只是 header `token`** = AES-GCM(明文token, publicKey)
- publicKey 由 KMS 动态分发, 本地无法生成 → 从 pcap 抓一把复用

### L3 端点清单 (全部 body 明文 + header `token` = 加密 token)

| 端点 | Body | 用途 | 返回关键字段 |
|------|------|------|------------|
| **`POST /mysteelsearch/index/listValue`** | `{"query":"...","indexCode":"IDxx","size":9999}` | **指标完整历史时序** | `data: [{code,dateTime,value,publishTime}]` |
| `POST /mysteelsearch/index/quickFetchIndex` | `{"query":"螺纹钢"}` | 关键词 → 多指标最新值 | `data: [{indexCode,indexShortName,dataValue,dataDate,...}]` |
| `POST /mysteelsearch/index/recommendedAllIndex` | `{"query":"螺纹钢","size":15}` | 全部指标搜索建议 | 同 quickFetchIndex |
| `POST /mysteelsearch/index/recommendedIndex` | `{"query":"螺纹钢","size":8}` | TOP-N 指标推荐 | 同上 |
| `POST /mysteelsearch/search/searchIndex2` | `{"query":"...","pageNo":1,"pageSize":50,...}` | 高级搜索 | 分页响应 |
| `POST /mysteelsearch/search/promptWord` | `{"query":"螺纹钢"}` | 搜索建议词 | `autoCompleteWords`, `recommendWords` |
| `POST /mysteelsearch/search/recommendNews` | `{"query":"螺纹钢"}` | 相关新闻推荐 | 新闻标题列表 |
| `POST /mysteelsearch/query/queryPopularSearch` | `{"type":6}` | 热门搜索词 | 词列表 |
| `POST /mysteelsearch/query/queryHistorySearch` | `{...}` | 历史搜索词 | 词列表 |

### listValue 响应示例

```json
{
  "resultCode": 0,
  "resultMsg": "",
  "total": 5212,
  "data": [
    {"code":"ID00337161","dateTime":"2005-07-01","value":"380","publishTime":"2014-05-24 00:34:15"},
    {"code":"ID00337161","dateTime":"2005-07-04","value":"380","publishTime":"2014-05-24 00:34:15"},
    ...
    {"code":"ID00337161","dateTime":"2026-04-17","value":"595","publishTime":"2026-04-17 13:41:30"}
  ]
}
```

指标 `ID00337161` (螺纹钢 B500B Φ20-40 出口 FOB 土耳其) 返回 **5212 个日度数据点 (2005-07-01 ~ 2026-04-17)**。

### 加密 token 格式

```
base64 串 ≈ 98 字符, padding "=="
解码后 73 字节 = IV(12) + CT(45) + Tag(16)     ← 标准 AES-GCM
明文 = "111672.xxxxxxxxxxx.PD_01" (45 字节, 与 liteshareinfo.json 的 token 完全一致)
算法 = AES-128-GCM, key = publicKey (KMS 分发, 每 session 一把)
```

不同请求的加密 token 不同 (IV 随机), 但都能互换使用 (服务端只校验 AES 解密正确)。

### 请求头对齐 (基础 + 必需设备指纹)

```
sec-ch-ua: "Chromium";v="109"
Accept: application/json, text/plain, */*
Content-Type: application/json
sec-ch-ua-mobile: ?0
User-Agent: Mozilla/5.0 ... Chrome/108.0.0.0 Safari/537.36
token: <加密 token>
sec-ch-ua-platform: "Mac OS X"
Sec-Fetch-Site: same-origin
Sec-Fetch-Mode: cors
Sec-Fetch-Dest: empty
Referer: https://client.mysteel.com/search_ui/?ts=...
Accept-Encoding: gzip, deflate, br
Accept-Language: zh-CN,zh;q=0.9
deviceId: <liteshareinfo.json machineCode>        ← 必需 (设备指纹)
terminalAccountId: <accountid>                    ← 必需
source: <accountid>                               ← 必需
_req_time: <当前毫秒时间戳>                         ← 必需
Re-R-Request: 04<220 hex>                         ← 建议 (App 自己也带)
```

**⚠️ 设备指纹修正 (2026-04-18)**: 早期 pcap 分析误判 "iframe 请求不需要设备指纹"。
实际测试显示: 缺指纹时服务端会把每次 Python 调用识别为"新设备登录",
快速耗尽账号设备名额 (3-5 次即触发), 导致 App 登录被拒 (101 错误)。
`_post_encrypted()` 已强制注入这四个头, 对齐 App WebView 的设备身份。

**Re-R-Request 修正 (2026-04-21)**: 早期以为 L3 不需要 SM2 签名,
2026-04-21 二次抓包发现 App 发 `/mysteelsearch/*` 时**也带 `Re-R-Request`**。
服务端目前未强制校验 (不带签名也返回 200), 但为 100% 对齐 App 行为降低
未来风控收紧的风险, `_post_encrypted()` 已注入该头。
生成方式同 L2: ctypes 调 App 自带 libcrypto.1.1.dylib 做 SM2 加密时间戳。

### logout 端点 (2026-04-18 新增, 兜底释放设备槽)

```
GET /mysteel-api/api/common/logout           # L1 当前 session (明文 token)
GET /uniuser-api/v2/common/logout            # 统一认证层 (明文 token)
```

**⚠️ 必须使用 GET 方法, POST 返回 404/405**。

请求头只需 `token` (明文) + 基础 UA/Accept。Body 为空。

响应:
- L1:  `{"success": true, "ts": 1776748579855}`
- v2:  `{"code": "200", "success": true, "message": null, "data": null}`

双重 logout 效果: 两个端点都调, 任一成功即可释放槽位 (推荐)。

## 不可用的端点 (已确认)

| 端点 | 错误 | 原因 |
|------|------|------|
| `POST /uniuser-api/v2/common/login` | 请求参数不合法 | L4 密码加密 (不需要, 有 liteshareinfo.json) |
| `POST /mysteel-api/api/index/data/{id}` | `success: false` | 已废弃, 用 listValue |
| `POST /indexcalculate_pre_api/datarequest/mysteelMall/dataValue` | 404 | 端点不存在 |
| `POST /indexcalculate_pre_api/datarequest/encryption/data_terminal` | 404 | 端点不存在 |
| `GET /.../getVarietiesData` | 500 | 参数格式未知, 不再研究 |

## App 技术细节

- **App 架构**: Qt + QCefView/Chromium 108
- **JS bridge**: `--bridge-obj-name=CallBridge` (`window.CallBridge.query()`)
- **网络**: `--no-proxy-server` (绕过系统代理)
- **DevTools**: `--remote-debugging-port=0` (端口未绑定)
- **libcrypto**: `Contents/Frameworks/libcrypto.1.1.dylib` (SM2 加密)
- **SM2 公钥**: 从 `CEncryptUtil::Sm2TimeStampEncrypt` 的 x1 参数提取
- **本地缓存**: `Contents/MacOS/frameData/` (加密的分类树缓存)
