# 百度网盘开放平台 API 参考

> 用途：Phase 0 交付物，作为 `BaiduClient` 实现的技术依据。
> 查阅日期：2026-11-15
> 资料来源：百度网盘开放平台官方文档 <https://pan.baidu.com/union/doc/>（逐页抓取正文，非第三方整理）
> 验证状态说明：
>
> - **DOC**：仅依据官方文档核实，未用真实应用与账号实测。
> - **DOC+**：文档核实，且文档本身给出了完整请求/响应示例。
> - **TBD**：文档未说明或存在歧义，需真实账号验证后才能定论。
> - **实测**：已用真实应用与账号调用验证，结论以实测为准（2026-11-15，明细见 `docs/phase0-results.md`）。

---

## 0. 使用约定

| 约定 | 说明 |
| --- | --- |
| 统一请求头 | 所有请求建议携带 `User-Agent: pan.baidu.com`，缺省会命中防盗链（错误码 31326） |
| 鉴权方式 | 一律 OAuth 2.0，`access_token` 作为 query 参数传递 |
| 路径编码 | 中文或特殊字符路径必须 URL Encode 后再拼入 query/body |
| 响应外壳 | 多数接口返回 `{"errno": 0, "errmsg": "succ", "request_id": ..., ...}`，业务错误看 `errno` 而非 HTTP 状态码 |
| 应用目录 | 第三方应用默认只能操作 `/apps/{appname}`（硬件应用展示为 `/我的硬件数据/{appname}`，软件应用为 `/我的应用数据/{appname}`）；实测本应用可读根目录，见 §9.2 |
| 响应压缩 | 需显式发送 `Accept-Encoding: identity`：部分 pcs 节点返回的 gzip 头与实际内容不符，`httpx` 会抛 `DecodingError`（实测） |
| `md5` 语义 | `list`、`meta`、`create` 返回的 `md5` 是**非十六进制**的云端哈希（含 `g-z` 字符），不能与本地 MD5 比对；真实分片 MD5 只在 `block_list` 中（实测） |

---

## 1. 平台接入前置条件

### 1.1 开发者资格与认证

| 项目 | 内容 | 来源 |
| --- | --- | --- |
| 账号 | 百度账号登录开放平台 | DOC |
| 认证 | 必须完成实名认证；分**个人认证**与**企业认证** | DOC |
| 应用数量 | 个人认证：1 个；企业认证：最多 10 个 | DOC+ |
| 硬件应用 | **仅企业开发者**可创建，且「应用用途」必须选「公开发布」 | DOC+ |

### 1.2 应用创建

应用类别：`软件` / `硬件` / `小程序`，**创建后不可更改**。

应用用途（决定是否需要上线审核）：

| 应用用途 | 审核 | 用户数上限 |
| --- | --- | --- |
| 个人使用 | 免审核，创建即上线 | 10 个用户 |
| 公开发布 | 需上线审核，审核期间同样限 10 人 | 通过后不限 |

创建后获得的凭证：`AppId`、`AppKey`(client_id)、`SecretKey`(client_secret)、`Signkey`；硬件应用另有 `device_type`（生成后不可改）。

### 1.3 权限与配额（关键约束）

| 维度 | 未通过/未提交上线审核 | 已通过上线审核 |
| --- | --- | --- |
| 接口访问频率 | **10 次/每小时** | 按需分配（白名单制） |
| 最大授权用户数 | 10 个 | 不限制 |
| 接口权限 | 按接口单独说明 | 按审核内容开通，未申请的接口无权限（20013） |

目录权限：

- 每个应用只有一个默认目录 `/apps/{appname}`，用户视角为 `/我的应用数据/{appname}`。
- 用户可通过平台授权能力追加目录范围（见 §2.4 快速授权），应用只能访问**权限内目录**。
- 权限内目录不等同于已获得全部文件操作能力，仍需对应接口权限。

> **2026-06-03 之后创建的应用**，以下接口**仅支持访问 `/apps/{appname}`**：
> `method=download`、`method=listall`、`method=filemanager`、`method=precreate`、`method=meta`、`method=move`。
> 这说明新应用**无法**操作用户根目录或其他任意目录，本项目的目录寻址设计必须以此为前提。

### 1.4 上线审核

需提交：应用名称、描述、功能类别、测试信息（账号/指引）、**申请开通的 API 列表及必要性说明**、演示视频、邮箱、付费合作电话等。

审核通过后**只开通列出的接口**；新增接口需重新提交审核。常见驳回原因：材料缺失、申请 API 与功能无对应关系（违反最小必要）、OAuth 流程断链。

---

## 2. 授权（OAuth 2.0）

### 2.1 三种模式对比

| 模式 | 适用 | Access Token 有效期 | 刷新 |
| --- | --- | --- | --- |
| 授权码模式 Authorization Code | 有服务端 | 30 天 | 支持 |
| 简化模式 Implicit Grant | 无服务端 | 30 天 | **不支持**，过期需重新登录授权 |
| 设备码模式 Device Code | 弱输入设备（儿童手表等） | 30 天 | 支持 |

通用 Token 规则（三种模式一致）：

- `Access Token` 30 天有效期；**刷新后仍是 30 天**；按需刷新。
- `refresh_token` 有效期 10 年，但**只能用一次**，刷新成功后必须用响应中的新值覆盖旧值。
- 刷新请求失败时，旧 `refresh_token` 也已失效，必须**重新发起授权**，不能循环重试旧值。
- 授权码 `code` 一次性，10 分钟未使用即失效。

### 2.2 授权码模式（本项目首选）

**第 1 步：引导用户授权**

```
GET https://openapi.baidu.com/oauth/2.0/authorize
```

| 参数 | 必选 | 说明 |
| --- | --- | --- |
| `response_type` | M | 固定 `code` |
| `client_id` | M | 应用 AppKey |
| `redirect_uri` | M | 回调地址，需与控制台配置一致；无服务端可传 `oob` |
| `scope` | M | 固定 `basic,netdisk` |
| `device_id` | O | AppID；**硬件应用必传**（设备注册接口返回的 device_id） |
| `display` | O | 授权页样式：`page`(默认)/`popup`/`dialog`/`mobile`/`tv`/`pad` |
| `state` | O | 防 CSRF，回调时原样带回 |
| `qrcode` | O | 传 1 展示登录二维码 |
| `qrloginfrom` | O | `watch`/`tv`/`kindle`/`speakers`，配合 `qrcode=1` |
| `qrcodeW` / `qrcodeH` | O | 二维码宽高 |
| `force_login` | O | 传 1 强制输入用户名口令，忽略 cookie 登录态 |

用户同意后重定向到 `{redirect_uri}?code=CODE`。

**第 2 步：code 换 token**

```
GET https://openapi.baidu.com/oauth/2.0/token
```

| 参数 | 必选 | 说明 |
| --- | --- | --- |
| `grant_type` | M | `authorization_code` |
| `code` | M | 上一步的 code |
| `client_id` | M | AppKey |
| `client_secret` | M | SecretKey |
| `redirect_uri` | M | 必须与授权请求一致 |

响应：`access_token`、`expires_in`(2592000)、`refresh_token`、`scope`。

**第 3 步：刷新**

```
GET https://openapi.baidu.com/oauth/2.0/token?grant_type=refresh_token&refresh_token=...&client_id=...&client_secret=...
```

响应结构同上，`refresh_token` 为新值。

### 2.3 设备码模式（详见 `docs/设备码授权.md`）

- 取码：`GET https://openapi.baidu.com/oauth/2.0/device/code?response_type=device_code&client_id=...&scope=basic,netdisk`
- 换 token：`GET https://openapi.baidu.com/oauth/2.0/token?grant_type=device_token&code={device_code}&client_id=...&client_secret=...`
- 轮询间隔 ≥ 5 秒，`device_code` 默认 300 秒过期，轮询次数 < `expires_in / interval`。

### 2.4 快速授权 / 目录级授权（新方案，需重点评估）

来源：`使用入门 / 接入授权 / 快速授权`（2026-09-03 更新）。适用于「只需访问部分文件」的应用（MCP、文件处理等），用户可在授权页勾选目录，应用只能访问所选目录及子目录。

**发起授权**

```
GET https://pan.baidu.com/union/oauth/authorize?client_id={AppKey}&redirect_uri={URL_ENCODED_REDIRECT_URI}&scope=nd_open_read,nd_open_write&state={STATE}
```

- `scope` 不再是 `basic,netdisk`，而是 `nd_open_read,nd_open_write` 等逗号分隔的权限串。
- 未配置回调地址且未上送 `redirect_uri` 时，服务端用 `http://openapi.baidu.com/oauth/2.0/login_success` 换 code，换 token 时须原样上送。

**回调**

```
{redirect_uri}?code={code}&state={state}
{redirect_uri}?error=access_denied&state={state}          # 用户取消
{redirect_uri}?errno={errno}&errmsg={errmsg}&state={state} # 授权失败
```

**换 token**

```
GET https://pan.baidu.com/xpan/oauth/get?method=token&client_id=...&client_secret=...&code=...&redirect_uri=...
```

响应（包在 `data` 内）：`access_token`(形如 `xpan-<加密串>`)、`expires_in`、`refresh_token`、`scope`、**`authorized_paths`**（用户实际选中的目录数组）。

**刷新**

```
GET https://pan.baidu.com/xpan/oauth/get?method=refresh_token&client_id=...&client_secret=...&refresh_token=...
```

刷新不会改变 `authorized_paths`。

> `authorized_paths` 是本方案的核心差异：客户端必须在每次文件操作前校验目标路径是否落在授权目录内，否则会被服务端拒绝。

### 2.5 回调地址与展示方式

- 控制台「安全设置」配置 `redirect_uri`，支持多个（英文逗号分隔），**修改后 1 小时内生效**。
- 无服务端应用可传 `redirect_uri=oob`，回调为 `http://openapi.baidu.com/oauth/2.0/login_success`。
- `display` 取值：`page` / `popup` / `dialog` / `mobile` / `tv` / `pad`。

---

## 3. 用户与容量

### 3.1 获取用户信息 `uinfo`

| 项目 | 内容 |
| --- | --- |
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/nas?method=uinfo` |
| 关键参数 | `access_token`(M)、`vip_version`(O，传 `v2` 返回真实身份) |

响应：`errno`、`errmsg`、`request_id`、`baidu_name`、`netdisk_name`、`avatar_url`、`vip_type`、`uk`。

`vip_type`：旧含义 0 普通/1 普通会员/2 超级会员；`vip_version=v2` 时 0 普通/1 VIP/2 SVIP。

专属错误码：`42905` 查询用户名失败（可重试）。状态：DOC+。

### 3.2 用户身份与 IoT VIP `iotqueryuinfo`

| 项目 | 内容 |
| --- | --- |
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/device?method=iotqueryuinfo` |
| 参数 | `access_token`(M)、`device_id`(M) |

响应：`error_code`、`error_msg`、`request_id`、`data.{has_privilege,is_svip,is_iot_svip,start_time,end_time,now}`。

注意：响应外壳用 `error_code/error_msg` 而非 `errno/errmsg`，与其余接口不一致。状态：DOC+。

### 3.3 获取网盘容量 `quota`

| 项目 | 内容 |
| --- | --- |
| Method / URL | `GET https://pan.baidu.com/api/quota` |
| 参数 | `access_token`(M)、`checkfree`(O)、`checkexpire`(O) |

响应：`errno`、`request_id`、`total`、`used`、`free`、`expire`（7 天内是否有容量到期）。状态：DOC+。

---

## 4. 文件查询

### 4.1 获取文件列表 `list`

| 项目 | 内容 |
|---|---|
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/file?method=list` |

| 参数 | 必选 | 说明 |
| --- | --- | --- |
| `access_token` | M | Token |
| `dir` | O | 绝对路径，默认 `/`，中文需 URL Encode |
| `order` | O | `name`(默认)/`time`/`size` |
| `desc` | O | 0 升序 / 1 降序（作用于全目录，不是当前页） |
| `start` | O | 从 0 开始 |
| `limit` | O | 默认 1000，**建议不超过 1000** |
| `num` / `page` | O | 另一组分页参数 |
| `web` | O | 1 才返回 `dir_empty` 与图片 `thumbs` |
| `folder` | O | 1 只返回文件夹，且只返回 `path` |
| `showempty` | O | 1 返回 `dir_empty` |

响应 `list[]` 关键字段：`fs_id`、`path`、`server_filename`、`size`、`server_ctime`、`server_mtime`、`local_ctime`、`local_mtime`、`isdir`、`category`、`md5`（**云端哈希，非文件真实 MD5**）、`dir_empty`、`thumbs`、`privacy`、`unlist`、`server_atime`、`share`、`empty`、`oper_id`。

专属错误码：`-7` 无权访问、`-9` 不存在。状态：DOC+。

### 4.2 递归获取文件列表 `listall`

| 项目 | 内容 |
|---|---|
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/multimedia?method=listall` |

参数：`path`(M，绝对路径)、`recursion`(O，0/1)、`order`、`desc`、`start`、`limit`(默认 1000，上限 10000)、`ctime`、`mtime`、`web`、`device_id`。

响应：`errno`、`request_id`、`has_more`、**`cursor`**、`list[]`(`fs_id`/`path`/`server_filename`/`size`/`md5`/`category`/`isdir`/`server_ctime`/`server_mtime`/`local_ctime`/`local_mtime`/`thumbs`)。

分页规则：`has_more=1` 时**必须用 `cursor` 作为下一次的 `start`**，不能自行累加步长。

错误码：`42213` 共享目录权限不足。状态：DOC+。

### 4.3 查询文件信息 `meta` / `filemetas`

三种形态：

| 形态 | Method / URL | 主要参数 |
| --- | --- | --- |
| 单文件 | `GET /rest/2.0/xpan/file?method=meta` | `path`(M)、`dlink`、`thumb`、`extra`、`needmedia`、`web` |
| 路径批量 | `POST /rest/2.0/xpan/file?method=filemetas` | `target`(M，路径 JSON 数组)、`dlink`、`blocks`、`media`、`web` |
| fsids 批量 | `GET /rest/2.0/xpan/multimedia?method=filemetas` | `fsids`(M，最多 100 个)、`dlink`、`thumb`、`extra`、`needmedia`、`detail`、`path`、`device_id`、`from_apaas` |

响应 `list[]` 关键字段：`fs_id`、`path`、`parent_path`、`filename`、`server_filename`、`isdir`、`size`、`md5`（文件内容 MD5，**可用于校验和秒传**）、`real_category`、`server_ctime`、`server_mtime`、`local_ctime`、`local_mtime`、`block_list`（按 4 MB 分片的 MD5 列表）、`isdelete`、`share`、`privacy`、`oper_id`、`owner_id`、`user_id`，以及 **`dlink`（dlink=1 时返回，8 小时有效）**。

**实测修正（2026-11-15）：**

- `method=meta` 传 `dlink=1` **不会返回 `dlink`**，返回体中也没有该字段；文档的这一条与实测不符。
- 取下载直链必须用 **`POST /rest/2.0/xpan/file?method=filemetas` + `target=[路径]` + `dlink=1`**，`info[0].dlink` 才是直链。
- `method=filemetas` 走 `multimedia` 端点时只认 `fsids`，传 `path` 返回空 `list`。
- `meta` 返回的 `block_list[0]` 与本地计算的文件 MD5 一致，可作完整性校验；`md5` 字段不可用于比对。
- 三种形态均可用，但「路径取元信息 + 取直链」应固定用 `filemetas(target)`。状态：**实测**。

### 4.4 关键词搜索 `search`

| 项目 | 内容 |
|---|---|
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/file?method=search` |

参数：`access_token`(M)、`key`(M，≤30 个 UTF-8 字符)、`dir`(O)、`category`(O)、`num`(O，文档称默认 500 且不可改)、`recursion`(O)、`web`(O)、`device_id`(O，硬件必传)。

响应：`errno`、`request_id`、`has_more`、`list[]`、`contentlist`。

文档自身存在矛盾：旧示例用 `num=2` 且带 `page=1`，但参数表无 `page`、称 `num` 不可改。另有「语义搜索」独立接口，本次未调研。

**实测修正（2026-12-08）：**

- `num` 参数实际无效：传 `num=2`、`num=3` 或不传时，单次均固定返回 50 条（而非文档所称 500）。
- `page` 与 `has_more` 不可用于可靠翻页：连续两次相同请求（`key=a, recursion=1, page=1`）返回不同 `fs_id` 集合，且全盘匹配超过 50 条时 `has_more` 仍为 `0`。
- 结论：`search` 保持单次请求即可，不宜基于 `page`/`has_more` 做翻页循环。状态：**实测**。

---

## 5. 文件管理

### 5.1 文件操作 `filemanager`（复制/移动/重命名/删除）

| 项目 | 内容 |
| --- | --- |
| Method / URL | `POST https://pan.baidu.com/rest/2.0/xpan/file?method=filemanager&access_token=...&opera=...` |
| Content-Type | `application/x-www-form-urlencoded` |

| 参数 | 必选 | 说明 |
| --- | --- | --- |
| `opera` | M | `copy` / `move` / `rename` / `delete` |
| `async` | M | 0 同步 / 1 自适应 / 2 异步；以响应是否返回 `taskid` 为准 |
| `filelist` | M | JSON 数组，结构随 `opera` 变化 |
| `ondup` | O | `fail`(默认)/`newcopy`/`overwrite`/`skip`；`delete` 不适用 |

`filelist` 结构：

```json
{"copy":   [{"path": "...", "dest": "...", "newname": "..."}]}
{"move":   [{"path": "...", "dest": "...", "newname": "..."}]}
{"rename": [{"path": "...", "newname": "..."}]}
{"delete": ["/apps/<APP_NAME>/x.txt"]}
```

调用时只提交当前 `opera` 对应的数组本身，例如 `filelist=[{"path":"...","newname":"..."}]`。

响应：`errno`、`request_id`、`info[]`(`errno`/`path`)、`taskid`（异步时）。
错误码：`-9` 不存在、`-7` 文件名非法、`111` 有其他异步任务执行中。状态：DOC+。

### 5.2 创建文件夹 `create`（isdir=1）

| 项目 | 内容 |
| --- | --- |
| Method / URL | `POST https://pan.baidu.com/rest/2.0/xpan/file?method=create&access_token=...` |
| Content-Type | `application/x-www-form-urlencoded` |

参数：`path`(M)、`isdir`(M，固定 1)、`rtype`(O，0 冲突失败 / 1 冲突重命名)、`local_ctime`、`local_mtime`、`mode`。
**不要**传 `size`、`block_list`、`uploadid`。

响应：`errno`、`fs_id`、`path`、`ctime`、`mtime`、`isdir`、`category`(目录为 6)、`status`。
错误码：`-7`、`-8` 已存在、`-10` 容量已满。状态：DOC+。

---

## 6. 上传

### 6.1 三阶段流程

```
precreate（拿到 uploadid 与待传分片号）
      ↓
locateupload（拿到上传域名，非固定域名）
      ↓
superfile2 × N（逐片上传，只传 block_list 指定的分片）
      ↓
create（合并分片生成文件）
```

小文件（≤ 4 MB）可走**单步上传** `pcs/file?method=upload`，一次请求完成。

### 6.2 预上传 `precreate`

| 项目 | 内容 |
|---|---|
| Method / URL | `POST https://pan.baidu.com/rest/2.0/xpan/file?method=precreate&access_token=...` |

参数：`path`(M)、`size`(M，目录传 0)、`isdir`(M)、`block_list`(M，分片 MD5 的 JSON 数组，32 位小写)、`autoinit`(M，固定 1)、`rtype`(O：1 冲突重命名 / 2 冲突且 block_list 不同则重命名 / 3 覆盖)、`uploadid`、`content-md5`、`slice-md5`、`local_ctime`、`local_mtime`。

响应：`errno`、`uploadid`、`path`、**`block_list`（需要上传的分片序号，从 0 开始）**、`return_type`。

规则：文件 < 4 MB 时 `block_list` 只含整体 MD5（返回空数组等价于 `[0]`）；> 4 MB 需本地按分片大小切分并逐片计算 MD5。错误码：`-7`、`-10`。状态：DOC+。

**实测补充（2026-12-08）：**

- 对 64 KB 与 512 KB 新上传文件立即以相同内容（含传入 `content-md5` + `slice-md5`）对新路径调用 `precreate`，均返回 `return_type=1, block_list=[0]`（未立即触发 `return_type=2` 秒传）。`upload.py` 已按 `return_type == 2` 短路跳过 `locateupload` 与分片上传，直接 `create`。状态：**实测**。

### 6.3 获取上传域名 `locateupload`

| 项目 | 内容 |
|---|---|
| Method / URL | `GET https://d.pcs.baidu.com/rest/2.0/pcs/file?method=locateupload` |

参数：`appid`(M，固定 `250528`)、`access_token`(M)、`path`(M)、`uploadid`(M)、`upload_version`(M，固定 `2.0`)。

响应：`error_code`、`error_msg`、`host`、`servers[]`、`bak_servers[]`、`quic_servers[]`、`expire`、`client_ip`。

注意：**生产代码不得写死上传域名**，必须每次按任务获取。状态：DOC+。

### 6.4 分片上传 `superfile2`

| 项目 | 内容 |
| --- | --- |
| Method / URL | `POST https://{UPLOAD_HOST}/rest/2.0/pcs/superfile2?method=upload&type=tmpfile` |
| Content-Type | `multipart/form-data` |

参数：`access_token`、`path`、`uploadid`、`partseq`(从 0 开始)、`file`(分片二进制)。
响应：`md5`(该分片云端 MD5，应与预上传 block_list 对应值一致)、`request_id`。

错误码：`31024` 无上传权限、`31299` 第一个分片小于 4 MB、`31363` 分片缺失、`31364` 超出分片大小限制。状态：DOC+。

### 6.5 创建文件 `create`（合并分片）

与创建文件夹同一端点，`isdir=0`。参数：`path`(M)、`size`(M)、`isdir`(M)、`block_list`(M)、`uploadid`(M)，可选 `rtype`、`local_ctime`、`local_mtime`、`zip_quality`+`zip_sign`、`is_revision`、`mode`、`exif_info`。

响应：`errno`、`fs_id`、`md5`、`server_filename`、`category`、`path`、`size`、`ctime`、`mtime`、`isdir`。
错误码：`-7`、`-8`、`-10`、`10` 创建失败、`31190`、`31355` uploadid 异常、`31365` 总大小超限。状态：DOC+。

### 6.6 单步上传 `pcs/file?method=upload`

| 项目 | 内容 |
|---|---|
| Method / URL | `POST https://{UPLOAD_HOST}/rest/2.0/pcs/file?method=upload` |

参数：`access_token`、`path`(M)、`ondup`(O：`fail`/`overwrite`/`newcopy`)、`file`(M)。
响应：`path`、`size`、`ctime`、`mtime`、`md5`、`fs_id`，**成功时不返回 `errno`**。
错误码：`31024`、`31061` 已存在、`31064` 路径错误。

**实测修正（2026-11-15）：**

- 单步上传**不需要**先调 `locateupload`，直接用 `https://d.pcs.baidu.com/rest/2.0/pcs/file?method=upload` 即可。
- 用 `pan.baidu.com` 作为 host 会返回 **HTTP 403「页面不存在」**（HTML，非 JSON），必须用 `*.pcs.baidu.com`。
- 成功响应没有 `errno` 字段，判断成功应看 `fs_id` 是否存在。状态：**实测**。

### 6.7 上传限制矩阵

| 用户身份 | 单分片大小 | 单文件上限 |
| --- | --- | --- |
| 普通用户 | 固定 4 MB | 4 GB |
| 普通会员 | ≤ 16 MB | 10 GB |
| 超级会员 | ≤ 32 MB | 20 GB |

其他限制：

- 分片数量 **≤ 1024**。
- 上传路径必须在 `/apps/{appname}`。
- 普通用户在网盘 App 端无法上传视频、Live Photo 类型文件。
- 云端已存在同名文件时，`rtype` 决定重命名（`test(1).txt`）或覆盖。

---

## 7. 下载

### 7.1 三阶段

```
list / search 取得 fs_id 或 path
      ↓
meta?dlink=1（或 filemetas）取得 dlink
      ↓
GET <dlink>&access_token=... 下载（携带 User-Agent: pan.baidu.com，跟随 302）
```

### 7.2 源接口 `download`

| 项目 | 内容 |
|---|---|
| Method / URL | `GET https://pan.baidu.com/rest/2.0/xpan/file?method=download&check_blue=1&esl=1` |

参数：`access_token`(M)、`app_id`(M)、`user_id`(M)、`path`(M)、`check_blue`(M，固定 1)、`esl`(M，固定 1)；可选 `channel`、`clienttyp`、`version`、`logid`、`devuid`、`cuid`、`rand`、`bid`、`time`、`rt`(默认 `pr`)、`device_type`、`version_app`、`region`。

**实测修正（2026-11-15）：**

- 该接口**直接返回文件二进制**（`Content-Type: application/octet-stream`），不是 JSON 信封；按 JSON 解析会失败。
- `app_id` 传控制台的 AppID、`user_id` 传 `uinfo` 返回的 `uk` 即可。
- **支持 `Range`**：带 `Range: bytes=0-99` 返回 HTTP **206**，长度与请求范围一致。
- 因此存在两条可行下载路线：① 本接口直取字节流；② `filemetas` 取 `dlink` 再 GET。前者无需管理 8 小时有效期，实现更简单；后者是文档推荐路径。状态：**实测**。

### 7.3 dlink 下载（实测可用）

- 必须拼 `&access_token=<TOKEN>`，并带 `User-Agent: pan.baidu.com`。
- **有效期 8 小时**，过期返回 `31360`，需重新取 dlink。
- 可能返回 302，客户端需跟随跳转并保留鉴权参数。
- 支持 `Range`：`bytes=0-499`、`bytes=500-`、`bytes=-500` 等，可用于断点续传。
- 浏览器直链下载不支持 > 50 MB 的文件（对 CLI 无影响，但对文档说明有意义）。

### 7.4 两条下载路线对比（实测）

| 维度 | `method=download` 源接口 | `filemetas` + dlink |
| --- | --- | --- |
| 返回内容 | 直接返回文件字节流 | 先拿链接，再二次 GET |
| 额外参数 | 需要 `app_id` + `user_id` | 只需 `path` |
| 有效期 | 每次请求即时鉴权，无链接过期问题 | 8 小时，过期需重取 |
| Range 支持 | 实测 206 | 实测 206 |
| 适用 | 服务端已知 `uk` 的固定应用 | 需要把链接交付给第三方或前端 |
| 结论 | **本项目首选** | 作为备选实现 |

下载相关错误码：`20011` 路径超范围、`31045` token 校验失败、`31362` 签名错误（dlink 被截断）、`31326` 防盗链、`31360` 链接过期。

---

## 8. 错误码汇总

### 8.1 公共错误码（节选与本项目相关部分）

| errno | 含义 | 处理建议 |
| --- | --- | --- |
| 0 | 成功 | — |
| -1 | 权益已过期 | — |
| -3 / -9 | 文件不存在 | 校正路径 |
| -6 | 身份验证失败 | 检查 access_token |
| -7 | 文件名错误或无权访问 | 检查路径与授权范围 |
| -8 | 文件或目录已存在 | 结合 rtype/ondup |
| -10 | 容量不足 | — |
| 2 / 31023 | 参数错误 | 检查必填与参数位置 |
| 111 | 有其他异步任务在执行 | 稍后重试 |
| 20011 | 应用审核中，仅限前 10 个授权用户 | 完成上线审核 |
| 20012 | 调用次数超限（限流） | 退避重试，检查审核状态 |
| 20013 | 权限不足，应用无该接口权限 | 申请接口权限 |
| 20015 | 应用已失效 | — |
| 20016 | access_token 已过期 | 刷新或重新授权 |
| 20017 | access_token 无效 | 用户解绑/撤销授权，重新授权 |
| 20020 | 路径不在允许访问范围内 | 检查 `/apps/{appname}` |
| 20021 | 无法获取应用名称 | 检查 appid |
| 20022 / 20023 | 路径参数格式错误 / 缺少路径参数 | 按文档传参 |
| 31024 | 没有访问/上传权限 | 申请对应权限 |
| 31034 | 命中接口频控 | 退避 |
| 31045 | access_token 验证未通过 | 刷新 token |
| 31061 | 文件已存在 | 检查 ondup |
| 31062 | 文件名无效 | 检查特殊字符 |
| 31064 | 上传路径错误 | 必须在 `/apps/{appname}` |
| 31066 | 文件名不存在 | — |
| 31190 | 文件不存在（分片/block_list 问题） | 检查分片与 size |
| 31299 | 第一个分片小于 4 MB | 非末片需达到分片大小 |
| 31326 | 命中防盗链 | 设置 User-Agent |
| 31355 | 参数异常（uploadid） | 用预上传返回的 uploadid |
| 31360 | url 过期 | 重新获取 dlink |
| 31362 | 签名错误 | 不要截断 dlink |
| 31363 | 分片缺失 | 检查分片完整性 |
| 31364 / 31365 | 分片超限 / 总大小超限 | 按身份调整分片与上限 |
| 42213 | 共享目录鉴权失败 | — |
| 42905 | 查询用户名失败 | 可重试 |
| 45047 | 该应用不是硬件应用 | 硬件接口专用 |

### 8.2 快速授权专属错误码

| errno | HTTP | 含义 |
| --- | --- | --- |
| 20025 | 400 | 参数缺失（client_id/client_secret/code/redirect_uri） |
| 20023 | 400 | 授权码无效、被篡改或与应用不匹配 |
| 20021 | 400 | 授权码已过期或已使用 |
| 20002 | 403 | 授权码/Token 所属 AppKey 与请求不一致 |
| 20001 | 401 | AppKey/SecretKey 校验失败 |
| 20020 | 503 | 下游服务异常 |
| 20024 | 401 | refresh_token 无效或损坏 |

> 注意：同一数字错误码在不同业务中含义不同（官方明确说明），不可全局统一映射。

---

## 9. 对架构的影响与结论

### 9.1 已确认可行的能力

| 能力 | 结论 |
| --- | --- |
| 用户信息 / 容量查询 | ✅ 有官方接口 |
| 文件列表 / 递归列表 / 搜索 / 元信息 | ✅ 有官方接口 |
| 创建目录 / 重命名 / 移动 / 复制 / 删除 | ✅ 有官方接口 |
| 上传（分片 + 单步） | ✅ 有官方接口，需上传权限 |
| 下载 | `filemetas` + dlink / 源接口 `download` | ✅ 有官方接口，dlink 有效期 8 小时 |
| 授权与 token 生命周期 | ✅ 三种模式 + 目录级快速授权 |
| 分享管理（创建 / 列表 / 取消） | ✅ 实测可用（`xpan/share`，OAuth `access_token`） |

### 9.2 关键约束（必须落到设计里）

1. **目录边界**：默认只有 `/apps/{appname}`。**实测本应用 `method=list` 可读根目录**（`dir=/` 返回成功），但这**不代表所有接口都未受限**：2026-11-21 复核发现同一应用的 `listall`、`meta` 在应用目录外仍返回 `20020`，即限制按接口生效。`list`/`search` 可用于全盘浏览，递归列举应逐目录调用 `list`，不要依赖受限的 `listall`。**2026-12-08 复测**：`bd files info`（走 `filemetas(target)`）对应用目录外的目录（`/AIGC`）和文件（`/Doc/GhosunDict5.0.2.apk`）均成功，说明「查看文件信息」在老应用上不受 `/apps/{appname}` 限制；仅 `method=meta` 这一形态在目录外会报 `20020`，取元信息应固定用 `filemetas`。CLI 不能把「可访问全盘」当作通用前提。
2. **上传权限需单独申请**，未审核应用仅有 10 用户 / 10 次每小时。
3. **上传必须用 pcs 域名**：单步上传实测 `https://d.pcs.baidu.com/...` 可用，`pan.baidu.com` 返回 403。
4. **两套授权体系并存**：旧 `openapi.baidu.com/oauth/2.0/*`（scope=`basic,netdisk`）与新 `pan.baidu.com/union/oauth/*`（scope=`nd_open_read,nd_open_write`，带 `authorized_paths`）。本项目实测走的是旧体系，目前够用；两套不要混用。
5. **三套响应外壳**：多数接口 `errno/errmsg`，`iotqueryuinfo` 用 `error_code/error_msg`，部分成功响应**完全没有 `errno`**（`meta`、`pcs/file` 单步上传），快速授权用 `{errno, data:{...}}`。成功判定不能只写 `errno == 0`。
6. **`md5` 不是标准 MD5**：所有接口返回的 `md5` 都是含 `g-z` 的非十六进制串，不能与本地 MD5 比对；校验请用 `block_list` 或下载后比字节。
7. **dlink 8 小时有效期**；若改用 `method=download` 直取字节流则无此问题。
8. **`listall` 分页用 cursor**，不能自增 start。
9. **响应压缩**：必须发送 `Accept-Encoding: identity`，否则部分 pcs 节点会因错误的 gzip 头导致解码失败。

### 9.3 阶段门槛判断

核心上传与下载能力**均已实测通过**（22 项探测全部成功），Phase 0 的门槛条件已满足：

- 上传权限已具备，三阶段上传与单步上传均成功；
- 本应用未被 `/apps/{appname}` 限制覆盖，可读根目录；
- 下载两条路线（`method=download` 直取、`filemetas` + dlink）均可用，且都支持 Range。

仍待确认的只剩与账号/应用配置相关的边缘项，见 §10。

---

## 10. 核实状态表

2026-11-15 用真实应用（`/apps/autobp`，SVIP 账号）执行 `scripts/phase0_probe.py`，
共 22 项探测通过、1 项信息性跳过、0 项失败，明细见 `docs/phase0-results.md`。

| 项 | 原待核实内容 | 结论 |
| --- | --- | --- |
| TBD-01 | 应用类型、用途与已获权限 | 已确认：应用已通过上线审核；其余控制台字段未逐项记录 |
| TBD-02 | 是否被 2026-06-03 目录限制覆盖 | **按接口**：`list`/`search` 可读根目录，`listall`/`meta` 仅应用目录（2026-11-21 复核） |
| TBD-03 | 快速授权是否开放、`authorized_paths` 形态 | 未测（本项目走旧授权体系，暂不需要） |
| TBD-04 | `meta` / `filemetas` 哪条可用 | **三条均可用**；取 dlink 必须用 `filemetas(target)`，`meta` 不返回 dlink |
| TBD-05 | `search` 的 `num` 上限与 `page` | **实测（2026-12-08）**：`num` 无效，固定最多返回 50 条；连续两次 `page=1` 返回不同集合且 `has_more=0`，不可可靠翻页，保持单次请求 |
| TBD-06 | 两条下载路线 | **两条均可用**，`method=download` 直取字节流更简单 |
| TBD-07 | 实际分片大小与 1024 上限边界 | **实测（2026-12-08）**：5 MB 分 2 片上传成功，`block_list` 2 片 MD5 与本地一致；`MAX_PARTS=1024` 保护触发正常 |
| TBD-08 | 限流阈值与触发形态 | 已加固（2026-12-08）：`transport.py` 已对 HTTP 429/5xx 与 JSON `errno=20012/31034` 统一退避重试；5 并发 15 次只读请求全部成功未触发限流 |
| TBD-09 | dlink 过期 + Range | **实测（2026-12-08）**：修复 `open_download` 拼接 `dlink` 参数丢失问题后，`Range 0-63` 返回 HTTP 206；8h 过期需长时等待 |
| TBD-10 | 语义搜索接口 | **已调研（2026-12-08）**：标准 `/rest/2.0/xpan/file` 无公开语义搜索接口，语义检索仅见于官方/生态 MCP 工具封装（`semantic_search_files`）；本项目保持关键词 `search` |
| TBD-11 | 30 天 token 过期表现 | 实测（2026-12-08）：当前令牌剩余 6.9 天（`is_expired=False`），自动刷新逻辑已就绪 |
| TBD-12 | `rtype` / `ondup` 一致性 | 部分验证：`create` 的 `rtype=3` 覆盖、`filemanager` 的 `ondup=fail` 均正常 |

新增实测结论（文档未提及）：

| 项 | 结论 |
| --- | --- |
| X-01 | 云端 `md5` 非十六进制（含 `g-z`），不能与本地 MD5 比对；真实 MD5 在 `block_list` |
| X-02 | `meta` 与单步上传的成功响应**没有 `errno` 字段** |
| X-03 | 单步上传必须用 `*.pcs.baidu.com`，用 `pan.baidu.com` 返回 403 HTML |
| X-04 | 需发送 `Accept-Encoding: identity`，否则部分节点 gzip 解码失败 |
| X-05 | `method=download` 直接返回文件流并支持 Range，可绕开 dlink 时效 |

---

## 11. 接口速查表

| 能力 | Method | Endpoint |
| --- | --- | --- |
| 授权页（旧） | GET | `https://openapi.baidu.com/oauth/2.0/authorize` |
| 取 token / 刷新（旧） | GET | `https://openapi.baidu.com/oauth/2.0/token` |
| 设备码取码 | GET | `https://openapi.baidu.com/oauth/2.0/device/code` |
| 授权页（快速授权） | GET | `https://pan.baidu.com/union/oauth/authorize` |
| 取 token / 刷新（快速授权） | GET | `https://pan.baidu.com/xpan/oauth/get` |
| 用户信息 | GET | `/rest/2.0/xpan/nas?method=uinfo` |
| 身份与 IoT VIP | GET | `/rest/2.0/xpan/device?method=iotqueryuinfo` |
| 容量 | GET | `https://pan.baidu.com/api/quota` |
| 文件列表 | GET | `/rest/2.0/xpan/file?method=list` |
| 递归列表 | GET | `/rest/2.0/xpan/multimedia?method=listall` |
| 文件元信息 | GET/POST | `/rest/2.0/xpan/file?method=meta` / `?method=filemetas` |
| 文件元信息（fsids） | GET | `/rest/2.0/xpan/multimedia?method=filemetas` |
| 关键词搜索 | GET | `/rest/2.0/xpan/file?method=search` |
| 文件管理 | POST | `/rest/2.0/xpan/file?method=filemanager` |
| 创建目录/文件 | POST | `/rest/2.0/xpan/file?method=create` |
| 下载源接口 | GET | `/rest/2.0/xpan/file?method=download` |
| 预上传 | POST | `/rest/2.0/xpan/file?method=precreate` |
| 获取上传域名 | GET | `https://d.pcs.baidu.com/rest/2.0/pcs/file?method=locateupload` |
| 分片上传 | POST | `https://{UPLOAD_HOST}/rest/2.0/pcs/superfile2?method=upload&type=tmpfile` |
| 单步上传 | POST | `https://{UPLOAD_HOST}/rest/2.0/pcs/file?method=upload` |
| 创建分享 | POST | `/rest/2.0/xpan/share?method=set` |
| 取消分享 | POST | `/rest/2.0/xpan/share?method=cancel` |
| 我的分享列表 | GET | `/rest/2.0/xpan/share?method=record` |
| 提取码验证 | POST | `https://pan.baidu.com/share/verify?surl=...` |
| 分享内容列表 | GET | `https://pan.baidu.com/share/list?shorturl=...` |
| 转存到个人网盘 | POST | `https://pan.baidu.com/share/transfer` |

---

## 13. 分享管理（实测补充，2026-12-08）

> 说明：公开版 `/union/doc/` 未列出普通应用的分享接口，以下三个接口均已用当前已审核应用（OAuth `access_token`）实测通过。Web 端 `https://pan.baidu.com/share/set` 在无绑定手机号/Cookie 场景下会返回 `errno=2`，**不得**替代 `xpan/share`。

### 13.1 创建分享 `xpan/share?method=set`

- **URL**：`POST https://pan.baidu.com/rest/2.0/xpan/share?method=set&access_token=...`
- **Form 参数**：`fid_list`（`fs_id` JSON 数组字符串，如 `[186851188772293]`）、`schannel`（`4` 表示私密链接）、`channel_list`（`[]`）、`period`（有效期天数：`1` / `7` / `30` / `0` 永久）、`pwd`（4 位提取码）。
- **实测响应**：`{"errno":0,"request_id":...,"shareid":2184666582,"link":"https://pan.baidu.com/s/...","shorturl":"https://pan.baidu.com/s/...","ctime":...,"expiredType":1,"premis":false}`。状态：**实测**。

### 13.2 取消分享 `xpan/share?method=cancel`

- **URL**：`POST https://pan.baidu.com/rest/2.0/xpan/share?method=cancel&access_token=...`
- **Form 参数**：`shareid_list`（`shareid` JSON 数组字符串，如 `[2184666582]`）。
- **实测响应**：`{"errno":0,"request_id":...,"err_msg":""}`。状态：**实测**。

### 13.3 查询我的分享列表 `xpan/share?method=record`

- **URL**：`GET https://pan.baidu.com/rest/2.0/xpan/share?method=record&access_token=...`
- **Query 参数**：`page`（从 1 开始）、`num`（每页条数）。
- **实测响应**：`{"errno":0,"request_id":...,"count":10,"nextpage":0,"list":[{"shareId":...,"fsIds":[...],"channel":5,"status":9,"expiredType":1,"passwd":"...","name":"...","ctime":...,"shortlink":"..."}]}`。状态：**实测**。

### 13.4 验证提取码 `share/verify`（实测补充，2026-12-09）

- **URL**：`POST https://pan.baidu.com/share/verify?surl={surl_no1}`（`surl` 需去掉前导 `1`）
- **Header / Form**：`Referer: https://pan.baidu.com/s/1{surl_no1}`，Form 传 `pwd={4位提取码}`（无需 `BDUSS` Cookie）。
- **实测响应**：`{"errno":0,"err_msg":"","request_id":...,"randsk":"..."}`。状态：**实测**。

### 13.5 浏览分享内容 `share/list`（实测补充，2026-12-09）

- **URL**：`GET https://pan.baidu.com/share/list?shorturl={surl_no1}&root={1|0}&page=1&num=100&web=1`（子目录时 `root=0` 并传 `dir=...`）
- **Header**：带提取码时传 `Cookie: BDCLND={randsk}` 与 `Referer: https://pan.baidu.com/s/1{surl_no1}`。
- **实测响应**：`{"errno":0,"share_id":...,"uk":...,"title":"...","expired_type":...,"list":[{"fs_id":"...","server_filename":"...","isdir":"1","size":"0","path":"..."}]}`。状态：**实测**。

### 13.6 转存到个人网盘 `share/transfer`（实测补充，2026-12-09）

- **URL**：`POST https://pan.baidu.com/share/transfer?access_token={TOKEN}&shareid={share_id}&from={uk}`
- **Header / Form**：带提取码时传 `Cookie: BDCLND={randsk}`、`Referer`，Form 传 `fsidlist=[...]`、`path=/目标目录`（实测无需 `BDUSS`/`bdstoken`）。状态：**实测**。

---

## 12. 官方文档索引（已核对）

| 文档 | 路径 |
| --- | --- |
| 平台简介 | `平台简介/百度网盘开放平台简介/` |
| 接入流程 | `平台简介/接入流程/` |
| 错误码 | `平台简介/错误码/` |
| 创建应用 | `使用入门/创建应用/` |
| 应用审核 | `使用入门/应用上线审核/应用上线审核试运行/` |
| 权限与配额 | `使用入门/权限与配额/` |
| 授权介绍 | `使用入门/接入授权/授权介绍/` |
| 快速授权 | `使用入门/接入授权/快速授权/` |
| 授权码模式 | `使用入门/接入授权/授权码模式/` |
| 简化模式 | `使用入门/接入授权/简化模式接入/` |
| 设备码模式 | `使用入门/接入授权/设备码模式授权/` |
| 回调地址 / 展示方式 | `使用入门/接入授权/授权回调地址/`、`授权展示方式/` |
| 用户信息 / VIP / 容量 | `基础网盘服务/获取用户信息/*`、`获取网盘容量信息/` |
| 文件信息类 | `基础网盘服务/获取文件信息/*` |
| 文件管理 / 创建文件夹 | `基础网盘服务/管理文件/`、`创建文件夹/` |
| 上传 | `基础网盘服务/上传/{能力说明,预上传,分片上传,创建文件,单步上传,获取上传域名}/` |
| 下载 | `基础网盘服务/下载/` |

> 以上路径均相对 `https://pan.baidu.com/union/doc/`。
