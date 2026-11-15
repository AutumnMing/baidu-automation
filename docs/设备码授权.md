# 百度网盘设备码模式授权(Device Code)

> 来源：百度网盘开放平台 · 使用入门 / 接入授权 / 设备码模式授权
> <https://pan.baidu.com/union/doc/使用入门/接入授权/设备码模式授权/>

## 1. 适用场景

设备码模式(Device Code Grant)用于**不支持浏览器或输入能力受限的弱输入设备**，例如儿童手表、智能音箱、电视盒子等。

核心思路：

1. 应用向百度 OAuth 服务器申请一对码：`device_code`(设备码) 与 `user_code`(用户码)；
2. 应用把二维码或用户码展示给用户，用户在自己的手机/电脑上完成授权；
3. 应用用 `device_code` 轮询换取 `Access Token`。

## 2. 关键约束(务必先读)

| 项目 | 说明 |
|---|---|
| `Access Token` 有效期 | **30 天**(`expires_in` = 2592000 秒) |
| 刷新后的 `Access Token` 有效期 | 仍为 **30 天** |
| `refresh_token` 有效期 | 10 年，但**只能使用一次**，用后立即失效 |
| 刷新失败 | 旧 `refresh_token` 同时失效，必须**重新发起设备码授权**，不可反复重试旧值 |
| 轮询间隔 | 用 `device_code` 换 `Access Token` 时，两次请求间隔**不得少于 5 秒** |
| 刷新策略 | 建议**按需刷新**(过期前再刷)，不要持续刷新 |

## 3. 授权流程图

```
开发者应用                    百度 OAuth 服务器              用户
    |                                |                        |
    |-- 1. 请求 device_code/user_code ->|                       |
    |<-- 2. 返回 device_code、user_code、|                       |
    |       verification_url、qrcode_url |                       |
    |                                |                        |
    |-- 3. 展示二维码 / 用户码 ------------------------------>|
    |                                |<-- 4. 扫码或输入 user_code，登录并授权 --|
    |                                |                        |
    |-- 5. 周期性轮询(>=5s)用 device_code 换 token -->|         |
    |<-- 6. 返回 access_token、refresh_token、scope ---|        |
```

说明：

- 扫码设备若已登录百度账号，可直接完成授权，无需再次登录；
- 在用户完成授权之前，轮询会返回"授权等待中"类错误，应继续按 `interval` 轮询直到超时。

## 4. 第一步：获取设备码与用户码

### 接口

```
GET https://openapi.baidu.com/oauth/2.0/device/code
```

### 请求参数

| 参数 | 类型 | 必选 | 说明 |
|---|---|---|---|
| `response_type` | string | M | 固定值 `device_code` |
| `client_id` | string | M | 应用的 `AppKey` |
| `scope` | string | M | 固定值 `basic,netdisk` |

### 请求示例

```bash
curl -L -X GET 'https://openapi.baidu.com/oauth/2.0/device/code?response_type=device_code&client_id=您的AppKey&scope=basic,netdisk' \
  -H 'User-Agent: pan.baidu.com'
```

### 响应字段

| 参数 | 类型 | 说明 |
|---|---|---|
| `device_code` | string | 设备码，用于换取单次 `Access Token` |
| `user_code` | string | 用户码，用户码方式授权时需展示给用户 |
| `verification_url` | string | 用户输入 `user_code` 完成授权的页面 |
| `qrcode_url` | string | 二维码图片 URL，用户扫码完成授权 |
| `expires_in` | int | `device_code` 过期时间(秒)，过期后不能再换 token |
| `interval` | int | 轮询间隔(秒)；轮询次数应小于 `expires_in / interval` |

### 响应示例

```json
{
  "device_code": "984c2459ec41415c9f5b0137a017fc49",
  "user_code": "8drp69hk",
  "verification_url": "https://openapi.baidu.com/device",
  "qrcode_url": "https://openapi.baidu.com/device/qrcode/a52610ef0eec30da5e45870872317478/8drp69hk",
  "expires_in": 300,
  "interval": 5
}
```

### 二维码内容拼接规则

若需自行生成二维码(而不是直接展示 `qrcode_url` 图片)，内容按如下规则拼接：

```
https://openapi.baidu.com/device?display=mobile&code={user_code}
```

示例：`user_code` 为 `u6rgnvp4` 时，二维码内容为

```
https://openapi.baidu.com/device?display=mobile&code=u6rgnvp4
```

## 5. 第二步：引导用户授权

任选一种方式展示给用户：

1. **扫码授权**：直接用 `qrcode_url` 展示二维码，用户可用百度 App、百度网盘、微信等扫码，并以百度账号授权。
2. **用户码授权**：展示 `user_code`，并提供 `verification_url` 页面（`https://openapi.baidu.com/device`），让用户在任意有浏览器的设备上输入用户码完成授权。

## 6. 第三步：轮询换取 Access Token

### 接口

```
GET https://openapi.baidu.com/oauth/2.0/token
```

### 请求参数

| 参数 | 类型 | 必选 | 说明 |
|---|---|---|---|
| `grant_type` | string | M | 固定值 `device_token` |
| `code` | string | M | 第一步拿到的 `device_code` |
| `client_id` | string | M | 应用的 `AppKey` |
| `client_secret` | string | M | 应用的 `SecretKey` |

### 请求示例

```bash
curl -L -X GET 'https://openapi.baidu.com/oauth/2.0/token?grant_type=device_token&code=您的device_code&client_id=您的AppKey&client_secret=您的SecretKey' \
  -H 'User-Agent: pan.baidu.com'
```

### 响应字段

| 参数 | 类型 | 说明 |
|---|---|---|
| `access_token` | string | 调用网盘开放 API 的用户授权凭证 |
| `expires_in` | int | `Access Token` 有效期(秒)，通常为 2592000 |
| `refresh_token` | string | 用于刷新 `Access Token`，有效期 10 年 |
| `scope` | string | 用户实际授权的权限列表 |

### 响应示例

```json
{
  "expires_in": 2592000,
  "refresh_token": "127.e4971f7944a192c9023bf054ec66c091.YHe2H-QUlWRoj7RmX_F-PeKiQtjKKruvkQgBmfY.PtsH-Q",
  "access_token": "126.ee2ca5592d5289e2885eeba126bc98ff.YHmyFbqEz_EUyG0EnsTXREp9VqDJmyIDpxeA1zw.EzfneA",
  "session_secret": "",
  "session_key": "",
  "scope": "basic netdisk"
}
```

> 参数说明中可能同时出现 `response_type=token` 的表述，但**实际请求 URL 与示例使用的是 `grant_type=device_token`**，实现时以 URL 为准。

## 7. 第四步：刷新 Access Token

### 接口

```
GET https://openapi.baidu.com/oauth/2.0/token
```

### 请求参数

| 参数 | 类型 | 必选 | 说明 |
|---|---|---|---|
| `grant_type` | string | M | 固定值 `refresh_token` |
| `refresh_token` | string | M | 上一次响应返回的 `refresh_token` |
| `client_id` | string | M | 应用的 `AppKey` |
| `client_secret` | string | M | 应用的 `SecretKey` |

### 请求示例

```bash
curl -L -X GET 'https://openapi.baidu.com/oauth/2.0/token?grant_type=refresh_token&refresh_token=您的refresh_token&client_id=您的AppKey&client_secret=您的SecretKey' \
  -H 'User-Agent: pan.baidu.com'
```

### 响应字段

与换取 `Access Token` 的响应结构一致：返回新的 `access_token`、`expires_in`、**新的** `refresh_token` 与 `scope`。

```json
{
  "expires_in": 2592000,
  "refresh_token": "122.51265f007055bc895cb02c639410a90d.YDLFcE2nee3Cyu-Bsn7SAFVCAfdCkvSm4EnCdkO.Zs_FiF",
  "access_token": "121.60bf4c9911cb554aac39a1c701a4dae8.YDjwYds0zFgbM1rifQhjMLwsfb6xYus5tUhNEoA.XNNoOW",
  "session_secret": "",
  "session_key": "",
  "scope": "basic netdisk"
}
```

> **必须持久化每次返回的新 `refresh_token`**：旧值用一次即失效，拿旧值刷新会直接失败，失败后只能重新走设备码授权。

## 8. 请求要点汇总

- 全部接口均为 **GET** 请求，参数走 query string。
- 建议统一带上请求头 `User-Agent: pan.baidu.com`。
- `client_secret` 属于敏感信息，不应出现在前端或日志中。
- 轮询必须遵守间隔(`interval`，默认 5 秒)与总时长(`expires_in`，默认 300 秒)限制。

## 9. Python 实现示例

依赖：`pip install requests`

```python
import time
import requests

DEVICE_CODE_URL = "https://openapi.baidu.com/oauth/2.0/device/code"
TOKEN_URL = "https://openapi.baidu.com/oauth/2.0/token"
HEADERS = {"User-Agent": "pan.baidu.com"}


def get_device_code(client_id: str) -> dict:
    """获取 device_code 与 user_code"""
    params = {
        "response_type": "device_code",
        "client_id": client_id,
        "scope": "basic,netdisk",
    }
    resp = requests.get(DEVICE_CODE_URL, params=params, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    return resp.json()


def poll_access_token(device_code: str, client_id: str, client_secret: str,
                      interval: int, expires_in: int) -> dict:
    """按 interval 轮询换取 access_token，直到成功或 device_code 过期"""
    deadline = time.time() + expires_in
    while time.time() < deadline:
        time.sleep(interval)  # 两次请求间隔不得少于 5 秒
        params = {
            "grant_type": "device_token",
            "code": device_code,
            "client_id": client_id,
            "client_secret": client_secret,
        }
        resp = requests.get(TOKEN_URL, params=params, headers=HEADERS, timeout=10)
        data = resp.json()
        if "access_token" in data:
            return data
        # 用户尚未授权时继续轮询，其他错误按需中断
        if data.get("error") not in ("authorization_pending", "slow_down"):
            raise RuntimeError(f"token 获取失败: {data}")
    raise TimeoutError("device_code 已过期，需重新发起授权")


def refresh_access_token(refresh_token: str, client_id: str, client_secret: str) -> dict:
    """刷新 access_token，返回体中包含新的 refresh_token"""
    params = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    resp = requests.get(TOKEN_URL, params=params, headers=HEADERS, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    if "error" in data:
        # 刷新失败后旧 refresh_token 已失效，只能重新走设备码授权
        raise RuntimeError(f"刷新失败，请重新授权: {data}")
    return data
```

## 10. 常见坑位

1. **复用旧 `refresh_token`**：每次刷新都会下发新的 `refresh_token`，务必落库覆盖。
2. **轮询过快**：间隔小于 5 秒可能被限流，按响应中的 `interval` 执行。
3. **轮询超时不重来**：`device_code` 过期(`expires_in`)后无法再换 token，必须重新获取一对码。
4. **刷新失败后死循环重试**：旧 `refresh_token` 在失败请求后即失效，应回到第一步重新授权。
5. **`scope` 写错**：获取设备码时必须是固定值 `basic,netdisk`。

## 11. 错误码

官方该页未提供设备码模式专属的错误码表。轮询阶段若用户尚未完成授权，返回体通常包含 `error` 字段(如 `authorization_pending`)，实现时应将其视为"继续轮询"而非失败。通用的 OAuth 错误码请参考开放平台其他授权文档。
