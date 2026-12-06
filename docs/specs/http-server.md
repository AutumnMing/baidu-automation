# 本地 HTTP 服务

> 状态：已实现（阶段 3）
> 适用版本：`0.2.0`+
> 关联文档：[对外能力方案.md](../plans/external-capabilities.md)、[cli-json-contract.md](cli-json-contract.md)

## 1. 定位

`bd serve` 把 SDK 能力暴露为本地 HTTP 接口，适合非 Python 调用方、跨进程访问，
以及不希望调用方直接持有百度令牌的场景。

服务默认只监听 `127.0.0.1`，**不提供公网部署支持**。

## 2. 安装与启动

```bash
.venv/Scripts/python.exe -m pip install -e ".[server]"
```

生成访问令牌：

```bash
.venv/Scripts/python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
```

写入 `.env`（或系统环境变量）：

```text
BD_SERVER_TOKEN=上一步生成的字符串
```

启动：

```bash
bd serve --port 8765
```

启动后：

- 服务地址：`http://127.0.0.1:8765`
- OpenAPI 文档：`http://127.0.0.1:8765/docs`

`--host` 只接受 `127.0.0.1`、`localhost` 与 `::1`。

## 3. 安全边界

| 项目 | 约定 |
|---|---|
| 监听地址 | 仅回环地址，跨机访问需自行承担风险 |
| 传输加密 | 无 TLS；本地回环内使用 |
| 访问控制 | 所有业务端点要求 `Authorization: Bearer <BD_SERVER_TOKEN>` |
| 令牌来源 | 服务自己管理百度令牌；调用方只持有 `BD_SERVER_TOKEN` |
| 登录入口 | 不提供；先用 `bd auth login` 完成百度授权 |
| 文件传输 | 只接受服务端本地路径，不接收 multipart 文件内容 |

服务端不会把百度 `access_token`、`refresh_token` 返回给客户端。

## 4. 认证与多账户

```bash
curl -H "Authorization: Bearer $BD_SERVER_TOKEN" \
  http://127.0.0.1:8765/auth/status
```

多账户通过请求头选择，缺省时按 `BD_ACCOUNT` / `active_profile` / `default` 解析：

```bash
curl -H "Authorization: Bearer $BD_SERVER_TOKEN" \
  -H "X-BD-Account: work" \
  "http://127.0.0.1:8765/files?path=/apps/autobp"
```

## 5. 端点

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/health` | 存活探测，不需要令牌 |
| `GET` | `/auth/status` | 本地登录状态 |
| `GET` | `/user/info` | 账号信息 |
| `GET` | `/user/quota` | 容量 |
| `GET` | `/files?path=&recursive=&dirs_only=&depth=&order=&desc=&limit=` | 列表与递归 |
| `GET` | `/files/search?q=&dir_path=&recursion=` | 搜索 |
| `GET` | `/files/info?path=` | 文件详情 |
| `POST` | `/files/mkdir` | 创建目录 |
| `POST` | `/files/rename` | 重命名 |
| `POST` | `/files/move` | 移动 |
| `POST` | `/files/copy` | 复制 |
| `DELETE` | `/files` | 删除（JSON body: `{"paths": [...]}`） |
| `POST` | `/transfers` | 创建上传/下载任务，返回 `202` |
| `GET` | `/tasks?status=&limit=` | 任务列表 |
| `GET` | `/tasks/{task_id}` | 任务详情 |
| `POST` | `/tasks/{task_id}/cancel` | 取消任务 |

请求与响应模型可在 `/docs` 中查看。

## 6. 传输任务

上传与下载是异步任务：`POST /transfers` 只创建任务记录并立即返回任务 ID，
实际传输在线程池中执行。

上传：

```bash
curl -X POST http://127.0.0.1:8765/transfers \
  -H "Authorization: Bearer $BD_SERVER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "upload",
    "local_path": "D:/data/a.zip",
    "remote_dir": "/apps/autobp",
    "overwrite": false
  }'
```

```json
{"task_id": 12, "status": "PENDING"}
```

下载：

```bash
curl -X POST http://127.0.0.1:8765/transfers \
  -H "Authorization: Bearer $BD_SERVER_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "type": "download",
    "remote_path": "/apps/autobp/a.zip",
    "local_dir": "D:/Downloads",
    "resume": true
  }'
```

轮询：

```bash
curl -H "Authorization: Bearer $BD_SERVER_TOKEN" \
  http://127.0.0.1:8765/tasks/12
```

任务状态流转与 CLI 一致，写入账户级 SQLite，因此 `bd task list` 也能看到服务创建的任务。

## 7. 错误格式

所有错误统一为：

```json
{
  "ok": false,
  "error": {
    "code": "TASK",
    "message": "任务不存在",
    "detail": "task_id=999"
  }
}
```

`APIError` 会额外包含 `errno` 与 `request_id`，`HTTPError` 会包含 `status_code`。

| 异常 | HTTP 状态码 |
|---|---|
| `ConfigError` | 400 |
| `AuthenticationError` | 401 |
| `TaskError` | 404 |
| `APIError` | 502 |
| `HTTPError` | 502 |
| 其他 `BaiduAutomationError` | 500 |
| 请求体校验失败 | 422（`code: VALIDATION`） |
| Bearer 校验失败 | 401（`code: HTTP`） |

## 8. Python 调用示例

```python
import httpx

headers = {"Authorization": "Bearer <BD_SERVER_TOKEN>"}

with httpx.Client(base_url="http://127.0.0.1:8765", headers=headers) as client:
    task = client.post(
        "/transfers",
        json={"type": "upload", "local_path": "D:/data/a.zip"},
    ).json()
    print(task["task_id"])
```

## 9. 限制

1. **只支持服务端本地路径**。服务与调用方应同机；跨机调用需要共享文件系统，
   或等待后续版本增加流式 multipart。
2. **无 TLS**，不要绑定到非回环地址，也不要在不可信网络中使用。
3. **后台任务不跨进程恢复**。服务进程退出时正在传输的任务会中断，
   下次 CLI 启动或 `bd task resume` 会把它标为 PAUSED。
4. **不提供百度登录端点**。首次使用仍需执行 `bd auth login`。
5. **任务状态不是实时推送**。客户端通过轮询 `GET /tasks/{id}` 获取进度；
   SSE/WebSocket 未实现。
