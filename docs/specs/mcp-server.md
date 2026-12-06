# MCP Server

> 状态：已实现（阶段 4）
> 适用版本：`0.2.0`+
> 关联文档：[对外能力方案.md](../plans/external-capabilities.md)、[http-server.md](http-server.md)

## 1. 定位

`bd mcp` 以 MCP(Model Context Protocol) stdio server 运行，让 Claude Code、
Claude Desktop 等客户端直接调用网盘能力。所有工具都是 SDK 门面 `Baidu` 的薄封装，
不重复业务逻辑。

服务使用 stdio 传输，不监听端口，不额外暴露网络接口。

## 2. 安装与启动

```bash
.venv/Scripts/python.exe -m pip install -e ".[mcp]"
```

```bash
bd mcp
```

选择一个账户：

```bash
bd --account work mcp
```

命令会一直等待客户端消息，按 `Ctrl-C` 退出。

## 3. 客户端配置

### 3.1 Claude Code

```bash
claude mcp add baidu-automation -- bd mcp
```

或写入项目 `.mcp.json`：

```json
{
  "mcpServers": {
    "baidu-automation": {
      "command": "bd",
      "args": ["mcp"],
      "env": {
        "BD_APP_KEY": "控制台 AppKey",
        "BD_APP_SECRET": "控制台 SecretKey",
        "BD_APP_NAME": "autobp"
      }
    }
  }
}
```

### 3.2 Claude Desktop

在 `claude_desktop_config.json` 的 `mcpServers` 中写入同样的结构。

Windows 下如果 `bd` 不在 PATH 中，把 `command` 指向虚拟环境里的
`bd.exe` 绝对路径：

```json
"command": "D:/coding/py_projects/baidu-automation/.venv/Scripts/bd.exe"
```

环境变量至少需要 `BD_APP_KEY`、`BD_APP_SECRET`、`BD_APP_NAME`，并且本机已经执行过
`bd auth login`。也可以只依赖用户目录中的 `.env`，但客户端进程的工作目录未必是仓库根目录，
显式传 `env` 更可靠。

## 4. 工具

| 工具 | 作用 | 破坏性 |
|---|---|---|
| `list_files` | 列出目录，可递归、只看目录、限制层级 | 否 |
| `search_files` | 按关键词搜索 | 否 |
| `file_info` | 文件或目录详情 | 否 |
| `mkdir` | 创建目录 | 否 |
| `rename` | 重命名 | 否 |
| `move` | 移动到目标目录 | 否 |
| `copy` | 复制到目标目录 | 否 |
| `delete_files` | 删除到回收站 | 是，必须 `confirm=true` |
| `upload_file` | 上传本地文件并记录任务 | `overwrite=true` 时是 |
| `download_file` | 下载远端文件并记录任务 | 否 |
| `list_tasks` | 任务列表，可按状态过滤 | 否 |
| `get_task` | 单个任务详情 | 否 |
| `cancel_task` | 取消任务 | 否 |
| `auth_status` | 本地登录状态 | 否 |

通用参数：

| 参数 | 说明 |
|---|---|
| `path` | 网盘绝对路径；空字符串表示应用目录 `/apps/{BD_APP_NAME}` |
| `depth` | 递归层级，`0` 表示不限；直接子项为 `1` |
| `account` | 临时指定账户，空字符串表示使用启动时的默认账户 |

## 5. 安全边界

1. **不额外保存令牌**：沿用本机 `bd auth login` 的结果，MCP 层不引入新的凭据存储。
2. **破坏性操作显式确认**：`delete_files` 缺少 `confirm=true` 时直接拒绝；
   `upload_file` 默认不覆盖同名文件。
3. **无网络监听**：stdio 只与启动它的客户端通信。
4. **错误不泄露敏感值**：工具异常以 MCP 错误返回，消息中不包含访问令牌。

## 6. 典型调用

```text
用户: 列出 /apps/autobp 下的文件
模型: list_files(path="/apps/autobp")

用户: 把 D:/data/a.zip 上传到 /apps/autobp
模型: upload_file(local_path="D:/data/a.zip", remote_dir="/apps/autobp")

用户: 删除刚才上传的文件
模型: delete_files(paths=["/apps/autobp/a.zip"], confirm=true)
```

## 7. 限制

1. **同步执行**：上传与下载在工具调用内完成，长任务会让调用等待；
   需要异步行为时改用 HTTP 服务的 `/transfers`。
2. **每次调用独立客户端**：首次调用会做账户一致性校验，后续命中进程内缓存。
3. **无进度回调**：工具只返回最终结果，任务进度可通过 `get_task` 查询。
4. **环境依赖**：需要 Python 3.13、已安装 `[mcp]` extra，并且本机已完成百度授权。
