# CLI JSON 输出契约

> 状态：schema 2 已实现；默认仍为 schema 1，计划 `0.3.0` 切换默认值
> 适用版本：`0.2.0`+
> 关联文档：[对外能力方案.md](../plans/external-capabilities.md)、[README.md](../../README.md)

## 1. 范围

本文约定 `bd` 所有带 `--json` 选项的命令在 schema 2 下的输出结构。
非 Python 项目通过 `subprocess` 调用时，应显式使用：

```bash
bd --json-version 2 <命令> --json
```

`--json-version` 是全局选项，必须放在子命令之前。

## 2. 输出流

| 内容 | 流 | 说明 |
|---|---|---|
| 成功结构体 | stdout | 可被 `jq` 等工具直接解析 |
| 失败结构体 | stderr | 同时以非零退出码表示失败 |
| 人类可读提示 | stderr | 例如「开始上传 N 个文件」；schema 2 下不会污染 stdout |
| 进度条 | 不输出 | `--json` 时跳过，避免破坏 stdout |

schema 1 保持历史行为：成功数据写 stdout，错误文本写 stderr，提示写在 stdout。

## 3. 成功结构

```json
{
  "ok": true,
  "schema": 2,
  "data": {}
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `ok` | `bool` | 固定为 `true` |
| `schema` | `int` | 固定为 `2` |
| `data` | 任意 | 各命令的结果，见第 5 节 |

## 4. 失败结构

```json
{
  "ok": false,
  "schema": 2,
  "error": {
    "code": "AUTHENTICATION",
    "exit_code": 3,
    "message": "尚未登录, 请执行 bd auth login",
    "detail": null
  }
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | `string` | 错误类别，见下表 |
| `exit_code` | `int` | 与进程退出码一致 |
| `message` | `string` | 面向用户的简短说明 |
| `detail` | `string \| null` | 可选的诊断信息，不含令牌等敏感值 |

`APIError` 额外包含：

| 字段 | 类型 | 说明 |
|---|---|---|
| `errno` | `int \| null` | 百度接口错误码，例如 `20012` |
| `request_id` | `string \| null` | 接口请求标识，便于排查 |

`HTTPError` 额外包含：

| 字段 | 类型 | 说明 |
|---|---|---|
| `status_code` | `int \| null` | HTTP 状态码 |

### 4.1 错误类别与退出码

| `code` | 退出码 | 含义 |
|---|---|---|
| `CONFIG` | 2 | 配置缺失或非法 |
| `AUTHENTICATION` | 3 | 未登录、令牌失效、授权失败 |
| `API` | 4 | 接口业务错误（带 `errno`） |
| `UPLOAD` | 5 | 上传失败 |
| `DOWNLOAD` | 6 | 下载失败 |
| `TASK` | 7 | 任务状态或操作非法 |
| `NETWORK` | 8 | 网络失败 |
| `HTTP` | 9 | HTTP 状态码异常 |
| `STORAGE` | 10 | 本地持久化失败 |
| `COMPRESS` | 11 | 本地压缩失败（7z 缺失、执行失败、校验不通过） |
| `ERROR` | 1 | 未分类错误 |

批量上传/下载/压缩部分失败时，命令仍输出成功结构体（`data.failed > 0`），随后以退出码 `1` 结束；
此时不会额外输出失败结构体。压缩被取消时 `data.cancelled` 为 `true`，同样以退出码 `1` 结束。

## 5. 各命令的 `data`

### 5.1 `account list --json`

数组，每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `alias` | `string` | 账户别名 |
| `uk` | `int` | 百度用户 ID，未绑定时为 `0` |
| `baidu_name` | `string \| null` | 百度账号名 |
| `app_name` | `string \| null` | 账户配置的应用名 |
| `active` | `bool` | 是否为当前默认账户 |
| `token` | `string` | 令牌状态描述 |
| `profile_dir` | `string` | 账户配置目录绝对路径 |

### 5.2 `files list --json`

数组，每项为 `FileEntry`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `fs_id` | `int \| null` | 文件 ID |
| `path` | `string` | 绝对路径 |
| `server_filename` | `string` | 文件名 |
| `size` | `int` | 字节数 |
| `isdir` | `int` | `1` 表示目录 |
| `category` | `int` | 文件分类 |
| `md5` | `string \| null` | 云端 MD5（非标准，校验请用 `block_list`） |
| `server_ctime` | `int` | 创建时间戳 |
| `server_mtime` | `int` | 修改时间戳 |
| `parent_path` | `string \| null` | 父目录 |
| `dlink` | `string \| null` | 下载链接，通常为 `null` |
| `block_list` | `string[]` | 分片 MD5 列表 |

### 5.3 `user info --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `baidu_name` | `string` | 百度账号名 |
| `netdisk_name` | `string` | 网盘账号名 |
| `avatar_url` | `string` | 头像地址 |
| `vip_type` | `int` | 会员类型，`2` 为超级会员 |
| `uk` | `int` | 用户 ID |

### 5.4 `user quota --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | `int` | 总容量（字节） |
| `used` | `int` | 已用（字节） |
| `free` | `int` | 可用（字节） |
| `expire` | `bool` | 是否有容量即将到期 |
| `used_percent` | `float` | 已用百分比，保留两位小数 |

### 5.5 `upload file --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `task` | `object` | 任务对象，见 5.9 |
| `path` | `string` | 上传后的远端绝对路径 |
| `size` | `int` | 文件字节数 |

### 5.6 `upload dir --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | `int` | 计划上传的文件数 |
| `succeeded` | `int` | 成功数 |
| `failed` | `int` | 失败数 |
| `failures` | `array` | 每项 `{"path": string, "error": string}` |

空目录也返回该结构，`total` 为 `0`。

### 5.7 `download file --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `task` | `object` | 任务对象，见 5.9 |
| `local_path` | `string` | 本地落盘路径 |

### 5.8 `download dir --json`

结构同 `upload dir`。

### 5.9 `task list --json` / `task show --json`

`task list` 为数组，`task show` 为单个对象。任务对象：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | `int \| null` | 任务 ID |
| `type` | `string` | `UPLOAD`、`DOWNLOAD` 或 `COMPRESS` |
| `source` | `string` | 本地路径或远端路径 |
| `target` | `string` | 对应目标 |
| `size` | `int` | 总字节数 |
| `transferred` | `int` | 已传输字节数 |
| `status` | `string` | `PENDING` / `RUNNING` / `PAUSED` / `COMPLETED` / `FAILED` / `CANCELLED` |
| `error` | `string` | 失败原因，成功时为空串 |
| `owner_pid` | `int` | 持有该任务的进程 ID |
| `created_at` | `string` | ISO 时间 |
| `updated_at` | `string` | ISO 时间 |
| `percent` | `float` | 进度百分比 |

### 5.10 `compress dir --json`

| 字段 | 类型 | 说明 |
|---|---|---|
| `total` | `int` | 第一层子项数 |
| `succeeded` | `int` | 压缩成功数（不含跳过） |
| `skipped` | `int` | 已存在压缩包而跳过的数量 |
| `failed` | `int` | 失败数 |
| `cancelled` | `bool` | 是否被取消 |
| `items` | `array` | 每项一个子项结果 |

`items` 每项：

| 字段 | 类型 | 说明 |
|---|---|---|
| `source` | `string` | 源子项绝对路径 |
| `target` | `string` | 压缩包基准路径（分卷时为 `.7z` 名） |
| `archives` | `string[]` | 实际压缩包文件；分卷包含全部 `.001` 等分卷 |
| `task_id` | `int \| null` | `COMPRESS` 任务 ID；跳过项为 `null` |
| `status` | `string` | 任务状态；跳过项为 `SKIPPED` |
| `skipped` | `bool` | 是否跳过 |
| `error` | `string` | 失败原因，成功时为空串 |
| `uploads` | `array` | 仅 `--upload` 时存在；每项 `{"path": string, "task_id": int, "status": string, "error": string}` |
| `deleted_source` | `bool` | 仅 `--upload` 时存在；源是否已删除 |

`uploads` 中每个分卷各对应一条 `UPLOAD` 任务；任一分卷失败时该子项 `error` 非空，源不会被删除。

## 6. schema 1 与 schema 2 的差异

| 项目 | schema 1 | schema 2 |
|---|---|---|
| 成功结构 | 直接输出 `data` | `{"ok": true, "schema": 2, "data": ...}` |
| 失败结构 | stderr 文本 | stderr JSON 结构体 |
| 批量计划提示 | stdout 文本 | stderr 文本 |
| 进度条 | 终端下输出 | 不输出 |
| `upload dir` / `download dir` 空目录 | stdout 文本 | JSON 结构体 |

schema 1 无版本字段，调用方无法自描述；新代码应使用 schema 2。

## 7. 示例

```bash
bd --json-version 2 files list /apps/autobp --json
```

```json
{
  "ok": true,
  "schema": 2,
  "data": [
    {
      "fs_id": 123,
      "path": "/apps/autobp/a.txt",
      "server_filename": "a.txt",
      "size": 1024,
      "isdir": 0,
      "category": 6,
      "md5": null,
      "server_ctime": 1700000000,
      "server_mtime": 1700000000,
      "parent_path": "/apps/autobp",
      "dlink": null,
      "block_list": []
    }
  ]
}
```

失败示例：

```bash
bd --json-version 2 task show 999 --json
```

```json
{
  "ok": false,
  "schema": 2,
  "error": {
    "code": "TASK",
    "exit_code": 7,
    "message": "任务不存在",
    "detail": "task_id=999"
  }
}
```

## 8. 兼容策略

- `0.2.x`：默认 schema 1；schema 2 需显式 `--json-version 2`；
- `0.3.0`：默认切换为 schema 2，schema 1 保留一个版本周期，可用 `--json-version 1` 临时回退；
- 任何 `data` 字段的增删都必须更新本文并提升 `schema` 版本。
