# 钢联 Client API 协议复用手册

> 记录在授权账号范围内复用官方 App Client API 协议的完整流程，方便换设备/换账号时复现。
> **授权提示**：用户已合规订阅 Mysteel 数据服务，持有合法账号；本手册仅描述如何让自研脚本复用官方 App 的 Client API 协议，与服务端通信走用户自己的合法 token，不访问任何未订阅的数据、不破解账号、不绕过计费。
> 2026-04-16 首次完成。

## 1. 前置条件

- macOS (已验证) 或 Windows
- 已安装**钢联智能版终端LITE** App (`/Applications/钢联智能版终端LITE.app/`)
- 已安装**钢联 Excel 插件** (`/Applications/MysteelAddinLite/mysteel_lite.xlam`)
- 已有钢联账号并能在 App 中登录

## 2. 组件架构

```
Excel VBA (薄壳)
  ↓ Declare PtrSafe Function → libMysteelAddin.dylib (原生 Objective-C)
  ↓ IPC via localhost:8500 (fmtp, 自定义 socket)
钢联智能版终端LITE (Qt + QCefView/Chromium 108)
  ↓ HTTPS
client.mysteel.com (Tengine CDN/WAF)
```

关键文件:
| 文件 | 位置 | 作用 |
|------|------|------|
| `libMysteelAddin.dylib` | `/Applications/MysteelAddinLite/` | Excel 插件核心库 (8.5MB) |
| `mysteel_lite.xlam` | 同上 | Excel 加载项 (VBA 调用 dylib) |
| `钢联智能版终端LITE` | `/Applications/钢联智能版终端LITE.app/Contents/MacOS/` | 伴侣 App 主程序 (Qt, 15MB) |
| `MysteelData.ini` | `~/mySteel/` | 登录凭证 (userName + base64 password) |
| `mysteeldata.ini` | App 内 `Contents/MacOS/config/` | App 内部配置 |
| `Cookies` (SQLite) | App 内 `Contents/MacOS/webcache/` | Chromium cookie 存储 (加密) |

## 3. Token 获取

### 3.0 最简方式: 从 liteshareinfo.json 自动读取 (推荐)

伴侣 App 登录后会将 token 写入 `~/mySteel/liteshareinfo.json`:

```json
{
  "accountid": "111672",
  "token": "111672.fb36429bbc6a42793ef0c98a62679bea.PD_01",
  "machineCode": "...",
  "loginNumber": 1
}
```

`create_mysteel_client_api()` 会自动读取此文件，**无需任何手动配置**。

优先级: `settings.yaml` > 环境变量 > `liteshareinfo.json`

**前提**: 伴侣 App 至少登录过一次。Token 会随 App 重新登录刷新。

### 3.1 备选方式: mitmproxy 抓包 (仅当 liteshareinfo.json 不存在时)

### 3.1 安装 mitmproxy

```bash
uv add mitmproxy
# 或
brew install mitmproxy
```

### 3.2 修改抓包脚本的 REAL_IP

```bash
# 查找 client.mysteel.com 的实际 IP (可能经过 VPN)
dig +short client.mysteel.com
# 输出: 198.18.0.249 (VPN) 或真实 IP
```

将 IP 写入 `scripts/mysteel_mitm_capture.py` 的 `REAL_IP` 变量。

### 3.3 执行抓包

```bash
# 终端 1: 启动抓包 (需 sudo，修改 /etc/hosts + 监听 443)
sudo .venv/bin/python3 scripts/mysteel_mitm_capture.py start

# 终端 2: 操作
# 1. 退出钢联 App
# 2. 重新打开 App (让它重新 DNS 解析到 127.0.0.1)
# 3. 等 App 自动登录
# 4. 在 App 中操作 (搜索等)
# 5. 回到终端 1 按 Ctrl+C 停止
```

**注意:** 因为 mitmproxy 反向代理的 TLS SNI 问题，抓到的请求会返回 400/403，但**请求头和请求体是完整的**。

### 3.4 提取 token

从抓包结果 `/tmp/mysteel_capture/capture.jsonl` 中找到 `token` header:

```bash
.venv/bin/python3 -c "
import json
with open('/tmp/mysteel_capture/capture.jsonl') as f:
    for line in f:
        e = json.loads(line)
        token = e.get('request_headers', {}).get('token', '')
        if token and '.' in token and len(token) > 20:
            print(f'Token: {token}')
            break
"
```

Token 格式: `{accountId}.{hash}.{suffix}` (如 `111672.4cd2b6c5c70a2b29c8de415cfca0bd73.PD_01`)

### 3.5 配置 token

```yaml
# config/settings.yaml
mysteel:
  client_token: "111672.4cd2b6c5c70a2b29c8de415cfca0bd73.PD_01"
```

### 3.6 验证

```bash
.venv/bin/python3 -c "
from data.pipeline.clients.mysteel_client import create_mysteel_client_api
client = create_mysteel_client_api()
info = client.get_user_info()
print(f'用户: {info[\"name\"]} ({info[\"username\"]})')
results = client.search_frame('螺纹钢', size=3)
for r in results:
    print(f'  {r[\"fullPath\"]}')
"
```

### 3.7 恢复 /etc/hosts

抓包脚本正常退出时自动恢复。如果异常退出:

```bash
# 检查
grep mysteel /etc/hosts
# 手动删除含 "# mysteel-mitm-capture" 的行
sudo sed -i '' '/mysteel-mitm-capture/d' /etc/hosts
sudo dscacheutil -flushcache && sudo killall -HUP mDNSResponder
```

## 4. 逆向分析方法

### 4.1 从 dylib 提取字符串

```bash
# API 端点
strings /Applications/MysteelAddinLite/libMysteelAddin.dylib | grep -iE '/api/' | sort -u

# URL
strings /Applications/MysteelAddinLite/libMysteelAddin.dylib | grep -iE 'https?://' | sort -u

# 认证相关
strings /Applications/MysteelAddinLite/libMysteelAddin.dylib | grep -iE 'login|token|auth|encrypt' | sort -u
```

### 4.2 从 VBA 提取函数签名

```bash
# 安装 oletools
pip install oletools

# 提取 VBA
python -m oletools.olevba /Applications/MysteelAddinLite/mysteel_lite.xlam
```

VBA 的 `model1.bas` 包含所有 dylib 导出函数:
```vba
Public Declare PtrSafe Function showLogin Lib "libMysteelAddin.dylib" () As Integer
Public Declare PtrSafe Function onGetData Lib "libMysteelAddin.dylib" () As Integer
' ... 约 20 个函数
```

### 4.3 从前端 JS 提取加密逻辑

```bash
# 下载 main.js
curl -o /tmp/mysteel_main.js 'https://client.mysteel.com/mysteel-client-data-ui/main.*.js'

# 搜索加密/API 相关代码
grep -oP 'encrypt\([^)]{0,200}\)' /tmp/mysteel_main.js
grep -oP 'searchPost[^}]{0,500}' /tmp/mysteel_main.js
grep -oP 'getTokenWithSM2Key[^}]{0,500}' /tmp/mysteel_main.js
```

关键类:
- `class ol` — AES/SM2 加密工具 (encrypt/decrypt/sm2EncryptForReRRequest)
- `class Qs` (http service) — 请求拦截器 (get/post/searchPost 添加加密头)
- `class Zm` — 数据服务 (recommendedAllIndex/listFrameByCnName/getIndexByCategoryId)

### 4.4 从伴侣 App 二进制提取

```bash
# 伴侣 App 的 URL 和 API 路径
strings "/Applications/钢联智能版终端LITE.app/Contents/MacOS/钢联智能版终端LITE" | grep -iE 'https://' | sort -u

# 登录参数
strings "..." | grep -iE 'login|account|password|deviceId' | sort -u
```

## 5. SM2 签名 (Re-R-Request) 打通过程

### 5.1 发现加密机制

从前端 JS `class ol` 找到:
```javascript
sm2EncryptForReRRequest(xt, Ae) {
    return "04" + p.sm2.doEncrypt(String(xt), Ae)  // xt=timestamp, Ae=SM2公钥
}
```

JS 的 SM2 公钥来自 `CefViewQuery("GetSm2PublicKeyForRpa")` — 仅存在于伴侣 App 进程内存。

### 5.2 从进程内存提取 SM2 公钥 (lldb)

```bash
# 1. 找到 App PID
ps aux | grep "钢联智能版终端LITE.app/Contents/MacOS/钢联智能版终端LITE$" | awk '{print $2}'

# 2. 找到 Sm2TimeStampEncrypt 的符号
nm "/Applications/钢联智能版终端LITE.app/Contents/MacOS/钢联智能版终端LITE" | grep Sm2

# 3. lldb attach → breakpoint → 读取公钥参数 (x1 = &key QString)
# Sm2TimeStampEncrypt(const QString& timestamp, const QString& key)
# 在 ret 处 (偏移 +612) 设断点或在入口读 x1
# x1 的 data_ptr (offset +8) 指向 UTF-16 编码的 PEM 公钥
# 已知 data_ptr = 0x93009c790, size = 0xb2 (178 UTF-16 chars)
```

提取到的 PEM 公钥:
```
-----BEGIN PUBLIC KEY-----
MFkwEwYHKoZIzj0CAQYIKoEcz1UBgi0DQgAE+/dAWuvHBECLNzilp/v3UGoigndK
voq2AxCJckAFLc2hyeppAyp0QscSK3TNFRrCmyIAhd0rUdGxVdr+cGi7+g==
-----END PUBLIC KEY-----
```

OID: `1.2.156.10197.1.301` (sm2p256v1 曲线)

### 5.3 发现原生代码使用 OpenSSL (不是 gmssl)

从反汇编发现函数内部调用 `EVP_PKEY_encrypt` (OpenSSL)，不是 gmssl 的 SM2。

关键: `parseSm2DerToRaw` 将 DER 格式转为 raw (C1||C3||C2)。

gmssl 的 Python 库输出的 raw 格式虽然长度正确 (220 chars)，但服务端拒绝——因为 OpenSSL 和 gmssl 的 SM2 实现细节有差异。

### 5.4 使用 App 自带 libcrypto 解决

**最终方案: 通过 ctypes 调用 App 自带的 libcrypto.1.1.dylib**

```python
# 核心流程
crypto = ctypes.CDLL("/Applications/钢联智能版终端LITE.app/Contents/Frameworks/libcrypto.1.1.dylib")
# PEM → EVP_PKEY → set_alias_type(NID_SM2=1172)
# EVP_PKEY_encrypt → DER ciphertext
# pyasn1 解析 DER → C1(x,y) + C3(hash) + C2(cipher)
# 输出: "04" + hex(x || y || c3 || c2)
```

验证: `getCategoryTree` 从 500 变为成功返回 10 个根节点 ✅

实现: `mysteel_client.py` → `_generate_re_r_request()` 函数

## 6. 安全层级总结

| 层级 | 机制 | 状态 |
|------|------|------|
| L1: Token 认证 | Header `token` (明文) | ✅ 自动从 liteshareinfo.json 读取 |
| L2: Re-R-Request | SM2 加密时间戳 | ✅ 通过 ctypes + App libcrypto 实现 |
| **L3: 加密 token** | Header `token` = AES-GCM(明文 token, publicKey) | **✅ SSLKEYLOG + tcpdump 抓取 (2026-04-18)** |
| L4: 登录密码 | SM2 加密 (国密) | ❌ 不需要 (liteshareinfo.json 绕过) |

**全部 API 已可用**: 搜索 + 浏览 + 指标发现 + 最新值 + **历史时序**。

### L3 最终方案 (2026-04-18 攻克)

#### 关键认知颠覆

之前以为的攻关方向 **全错**:
- ❌ "body 需要 AES/SM4 加密" — 实际 body **永远明文**
- ❌ "需要拿到 publicKey 在本地加密 body" — 实际我们只要从 App 抓加密 token 复用
- ❌ "需要攻破 KMS 认证" — 实际完全不需要自己调 KMS

**真相**: L3 端点 `/mysteelsearch/*` 只校验 header `token` 是否为有效的 AES-GCM 密文:
- body 完全明文 (`{"query":"螺纹钢","indexCode":"ID00337161","size":9999}`)
- header `token` = AES-GCM(明文 token, session publicKey) → 73 字节 base64
- 不同 IV 产生不同密文, 但同一 session 内互换可用

#### 最终工作流 (SSLKEYLOG + tcpdump)

```
1. launchctl setenv SSLKEYLOGFILE /tmp/mysteel_sslkeys.log   # 一次性
2. 退出 App → tcpdump 抓 mysteel IP 段 → 启动 App
3. App 登录时自动发若干 /mysteelsearch/* POST 请求, 每个都带加密 token
4. tshark 解密 pcap (用 SSLKEYLOG 里的 TLS session key)
5. 从 HTTP header 提取 token: <加密串>
6. 写入 ~/mySteel/encrypted_token.txt
7. mysteel_client.py 的 _post_encrypted() 实时读取, 注入 listValue 请求
```

实现: `skills/mysteel/scripts/refresh_encrypted_token.py`

#### 为什么不走"本地生成加密 token"

我们有明文 token (45B), 需要 AES-GCM key 才能加密。key 来源只有 KMS 响应。
但 KMS 请求被 App 缓存后极少触发, 且响应用主密钥 `KsP60YSvpe1OwL3cMkKNWA==` 解出的是 `{publicKey, privateKey, appCode}` — 本质上这就是 session key。
结论: **要么抓 KMS 响应解出 publicKey (触发不可靠), 要么直接抓已加密的 token (简单可靠)**。
工程 ROI 上后者完胜, 所以放弃本地生成。

#### 仍保留的逆向细节 (供参考/未来若需本地生成)

- 主解密密钥 `KsP60YSvpe1OwL3cMkKNWA==` 在 App 二进制 strings 中 (用于解密某些服务端响应)
- KMS 端点: `kms_api/kms/generateKey` + `kms_api/kms/authKey` (直接调返回 code=100001)
- 密钥懒加载: App 启动时不调 `InitEncryptKeyFromServer`, 用户触发数据加载才拉取
- JS 加密类: `class ol` 在前端 main.js (9.7MB bundle) 里

#### 关键符号 (如果未来要 hook native 层)

```
# 主 App 二进制
CServerEncryptKey::InitEncryptKeyFromServer()
CGetEncryptKey::DoHandle()
CReGetEncryptKey::DoHandle()

# QCefView framework
QCefQuery::setResponseResult(bool, QString const&, int)
QCefConfig::setRemoteDebuggingPort(short)   @ QCefView 0x972c
```

尝试过的路径及结论:
- lldb attach 主进程 hook `EVP_EncryptInit_ex` → 只捕获到埋点加密, 业务加密在 renderer
- lldb attach renderer 扫内存 `"publicKey":"` → 0 命中 (V8 对象存储非明文 JSON)
- DevTools port patch (`--remote-debugging-port=0` → `9222`) → App 硬编码从配置读, 配置又用另一把加密
- 配置文件 `mysteeldata.ini` 解密 → 主密钥解不开, 有自己的密钥

## 7. Token 有效期与续期

- Token 有效期: ~15 天 (从 `getLoginUserInfo.expireTime` 确认)
- 自动读取: `~/mySteel/liteshareinfo.json` (App 登录后写入)
- 续期: App 重新登录后自动更新文件

## 7. 关键发现时间线

| 日期 | 发现 |
|------|------|
| 2026-04-16 18:00 | 在 `/Applications/MysteelAddinLite/` 找到 Excel 插件 |
| 2026-04-16 18:30 | 从 dylib strings 提取到所有 API 端点路径 |
| 2026-04-16 19:00 | VBA 分析确认所有逻辑在 dylib 中，VBA 只是薄壳 |
| 2026-04-16 19:10 | 从伴侣 App 二进制确认登录 URL 和 SM2 加密 |
| 2026-04-16 19:30 | mitmproxy 第一次抓包: 全 403 (Host 头缺失) 但获取了 token |
| 2026-04-16 19:35 | 用抓到的 token 直接调 API: getLoginUserInfo/keepalive ✅ |
| 2026-04-16 19:40 | listFrameByCnName 搜索 ✅, getCategoryIdsByToken ✅ |
| 2026-04-16 19:50 | mitmproxy 第二次抓包 (修复 Host): 全 400 (TLS SNI 问题) 但获取了完整请求格式 |
| 2026-04-16 20:00 | 从抓包发现 mysteelsearch 用加密 token, 普通 API 用明文 token |
| 2026-04-16 20:10 | 下载前端 JS, 找到 AES/SM2 加密逻辑和所有服务方法 |
| 2026-04-16 20:20 | 发现 getCategoryTree ✅, tree/new 展开子节点 ✅ |
| 2026-04-16 20:25 | **关键突破:** `getIndexByCategoryId(frameId, filter='0')` 返回完整指标列表 ✅ |
| 2026-04-16 20:30 | 端到端验证: 搜索 "螺纹钢 出口 国际" → 找到 ID00337152 (黑海FOB独联体) ✅ |
| 2026-04-16 23:00 | **关键突破:** 发现 `~/mySteel/liteshareinfo.json` 存有明文 token，无需 mitmproxy 抓包 ✅ |
| 2026-04-16 23:05 | 实现零配置 token 自动发现: `create_mysteel_client_api()` 自动读取 liteshareinfo.json ✅ |
| 2026-04-17 00:00 | 从 dylib nm 发现 `_Sm2HexpublicKeyForRpa` 全局变量和 `EVP_PKEY_encrypt` 调用 |
| 2026-04-17 00:15 | lldb attach → breakpoint Sm2TimeStampEncrypt → 从 x1 (QString& key) 读取 PEM 公钥 ✅ |
| 2026-04-17 00:30 | 确认原生代码用 OpenSSL EVP_PKEY_encrypt + parseSm2DerToRaw，非 gmssl |
| 2026-04-17 00:40 | gmssl 加密结果被服务端拒绝 — OpenSSL 和 gmssl 的 SM2 实现有差异 |
| 2026-04-17 00:50 | **关键突破:** ctypes 调用 App 自带 libcrypto.1.1.dylib → EVP_PKEY_encrypt 成功 ✅ |
| 2026-04-17 01:00 | getCategoryTree 从 500 变为成功 (带正确 Re-R-Request) → SM2 签名打通 ✅ |
| 2026-04-17 01:10 | `_generate_re_r_request()` 集成到 mysteel_client.py，`_get_signed` / `_post_signed` 自动注入签名 |
| 2026-04-17 14:00 | 下载前端 JS bundle (main.a1769817f0263819.js, 9.7MB)，提取完整加密流程 |
| 2026-04-17 14:10 | 确认 dataValue body 需 AES/SM4 加密 (L3)，非参数格式问题 |
| 2026-04-17 14:20 | 发现 `class ol` AES-CBC 实现: key=base64, IV=random16, output=IV:CT |
| 2026-04-17 14:30 | 从二进制 strings 发现主解密密钥 `KsP60YSvpe1OwL3cMkKNWA==` (16 bytes AES-128) |
| 2026-04-17 14:35 | **验证:** 主密钥成功解密 `getRpaSm2PublicKey` 响应 → SM2 公钥 hex 原文 |
| 2026-04-17 14:40 | 发现 KMS 端点 `kms_api/kms/generateKey` + `authKey`，但返回 100001 |
| 2026-04-17 14:50 | 确认主密钥不是 body 加密密钥: 用主密钥加密 body 发送仍返回 500 |
| 2026-04-17 15:00 | 确认密钥懒加载: App 启动时不调 `InitEncryptKeyFromServer`，需用户触发数据加载 |
| 2026-04-18 12:00 | lldb attach renderer 扫 `"publicKey":"` 0 命中 (V8 存储非明文 JSON) |
| 2026-04-18 12:30 | 尝试 DevTools port patch (`--remote-debugging-port=0` → `9222`) 失败: App 硬编码配置 |
| 2026-04-18 13:00 | 转向**旁路由方案**: `SSLKEYLOGFILE + tcpdump + tshark` 被动解密 HTTPS |
| 2026-04-18 13:15 | 排查网络代理: clash 透明代理劫持 mysteel 流量到 fakeip, 关闭后直连 |
| 2026-04-18 13:30 | 关闭代理、关掉 App, 重启后 SNI 中出现 `client.mysteel.com` ✅ |
| 2026-04-18 14:20 | **颠覆性发现**: pcap 解密后, mysteelsearch/* 请求 body 全部**明文**! 只有 header token 加密 |
| 2026-04-18 14:40 | 用从 pcap 抓到的加密 token (`TtVG...yw==`) 直接调 listValue ✅ 返回 5212 行历史 |
| 2026-04-18 14:45 | 发现 `/mysteelsearch/index/listValue` 是 dataValue 的真实端点 (之前走了假路径) |
| 2026-04-18 14:50 | 3 把不同 IV 的 token 全部可用, 证明无 session 绑定 (同账号内互换) |
| 2026-04-18 15:00 | L3 完全打通, 放弃本地生成方案, 走 tcpdump 定期抓取 |
| 2026-04-18 15:30 | 集成到 `MysteelClientApi.list_value()` + `refresh_encrypted_token.py` |

## 8. 换设备/换账号操作清单

1. 安装钢联智能版终端LITE + Excel 插件
2. 用新账号登录 App
3. 验证 `~/mySteel/liteshareinfo.json` 存在且包含 `token` 字段
4. 运行: `.venv/bin/python3 skills/mysteel/scripts/probe_client_api.py --all` (L1/L2)
5. `launchctl setenv SSLKEYLOGFILE /tmp/mysteel_sslkeys.log` (一次性)
6. `sudo .venv/bin/python3 skills/mysteel/scripts/refresh_encrypted_token.py` (L3)
7. 验证 L3: `.venv/bin/python3 skills/mysteel/scripts/fetch_data.py --codes ID00337161 --verify`

如果 token 自动发现失败 (L1), 备选 mitmproxy 抓包方案 (见上方 3.1)。
