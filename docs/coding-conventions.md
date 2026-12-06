# 核心代码规范、状态管理与 API 调用约定

## 1. 代码风格与静态检查规范

以 [pyproject.toml](../pyproject.toml) 为准，提交代码前必须通过 `ruff` 与 `mypy`：

- **Python 版本与语法**：目标版本 `py313`。模块顶部统一使用 `from __future__ import annotations`，使用现代联合类型 `X | None` 与 Python 3.12+ 泛型语法（如 `def run_batch[T, R](...)`）。
- **格式化**：行宽上限 `100`，双引号风格（`quote-style = "double"`）。
- **Ruff 规则集**：启用 `E4`、`E7`、`E9`、`F`、`I`（isort 排序）、`UP`、`B`、`SIM`。
  - 仅 `src/baidu_automation/cli/*.py` 与 `src/baidu_automation/server/*.py` 允许 `B008`（Typer `Option`/`Argument` 与 FastAPI `Depends`/`Header`/`Query` 必须在参数默认值位置调用）。
- **Mypy 类型检查**：覆盖 `src` 与 `tests`，强制 `check_untyped_defs`、`no_implicit_optional`、`warn_redundant_casts`、`warn_unused_ignores`。
  - 仅 `storage/token_store.py` 与 `core/process.py` 对 `attr-defined` 做了 override（用于兼容 Windows `ctypes.WinDLL` 在 Linux CI 上的 typeshed 差异）。
- **文档与注释**：模块、类及公开方法均使用中文 docstring；注释侧重说明**约束与原因**而非复述代码。
- **日志与异常脱敏**：
  - 严禁在异常消息（`BaiduAutomationError` 及子类）或日志中拼接 `access_token`、`refresh_token`、`BD_APP_SECRET`、`BD_7Z_PASSWORD`、`BD_SERVER_TOKEN` 等敏感值。
  - 日志通过 `core/logging.py` 的 filter 阶段脱敏。

## 2. 分层与公共边界约定

- **公开 API 边界**：仅 [\_\_init\_\_.py](../src/baidu_automation/__init__.py) 导出的符号承诺稳定；外部调用方应通过 `Baidu` 门面（[sdk.py](../src/baidu_automation/sdk.py)）访问能力，不得直接依赖 `adapters/`、`api/`、`services/`、`storage/`、`tasks/`。
- **CLI 与编排分离**：`cli/` 只做参数解析与输出（支持 `output.py` 的 JSON v1/v2 契约）；业务逻辑集中在 `services/`；客户端与任务管理器装配统一走 [runtime.py](../src/baidu_automation/runtime.py)。
- **保留的 3 处包级回边**（不可随意扩大）：
  1. `adapters ↔ api`：接口封装与协议适配器互用模型/传输层，但 `api/` 不得反向依赖 `BaiduClient`。
  2. `services ↔ runtime`：仅限 `runtime` 装配 `AuthService`/`UserService` 及 `BatchService` 调用 `runtime.run_batch`。
  3. `tasks ↔ storage`：`tasks/__init__.py` 刻意不导入 `manager`，避免包初始化循环导入。

## 3. 状态管理约定

### 3.1 任务状态机（`tasks/states.py`、`tasks/manager.py`）

- **任务类型（`TaskType`）**：`UPLOAD`、`DOWNLOAD`、`COMPRESS`。
- **状态流转**：仅允许通过 `TaskManager` 与 `can_transition(current, target)` 推进状态，不可直接绕过状态机修改 `TaskStore`。
- **进程中断恢复（`recover=True`）**：
  - `build_tasks(settings, recover=True)` 会检查 `RUNNING` 任务关联的 PID（`core/process.py`），仅当进程已退出时将其标为 `PAUSED`。
  - **关键约定**：只读命令（如 `task list`、`files list`）**禁止**开启 `recover=True`，防止误判其他终端正在运行的任务。
- **恢复与取消差异**：
  - **下载任务**：支持从本地已写入字节按 HTTP `Range` 续传。
  - **上传任务**：官方分片协议不保留会话，`task resume` 会重新上传。
  - **压缩任务（`COMPRESS`）**：不支持 `bd task resume`，重新执行 `bd compress dir` 会自动跳过已生成的压缩包。
  - **跨进程取消**：`bd task cancel <id>` 在账户目录写入 `cancel/<task_id>.cancel` 标记文件；运行中任务轮询该标记后终止。

### 3.2 多账户与并发锁（`core/config.py`、`core/lock.py`、`storage/`）

- **账户解析优先级**：`--account` / 显式参数 > `BD_ACCOUNT` > `active_profile` 文件 > `default`。
- **令牌刷新互斥**：`refresh_token` 为一次性有效；刷新必须在账户级 `FileLock`（`token.lock`）内完成，后拿到锁的进程直接复用新令牌。
- **身份绑定校验**：登录后将 `uk` 绑定至 `profile.toml`，后续构建客户端时校验令牌 `uk` 与账户档一致，防止跨账号误操作。

## 4. API 调用约定

### 4.1 百度开放平台 HTTP 协议（`adapters/baidu/`、`api/`）

- **传输层强制约束**：[transport.py](../src/baidu_automation/adapters/baidu/transport.py) 强制设置 `Accept-Encoding: identity`，并统一解析官方三类错误外壳。
- **文件列表与递归**：`listall` 接口受目录限制，全盘或任意目录递归必须使用 `FilesAPI.list_dir` 逐层展开（配合 `--depth` 控制请求量）。
- **上传三阶段**：必须遵守 `precreate` → `locate_upload`（使用下发的上传域名）→ `upload_part` → `create_file`；分片大小按会员身份选择（普通 4 MB / 会员 16 MB / 超会 32 MB），且总分片数不得超过 `1024`。
- **直链下载**：`FilesAPI.meta(dlink=True)` 不返回有效直链，必须通过 `TransferAPI.get_dlink`（`filemetas`）获取，且链接失效（如 `errno 31360`）时需重新取链。

### 4.2 对外服务调用约定（HTTP / MCP / JSON）

- **CLI JSON 契约**：机器消费场景统一传 `--json-version 2`（成功 `{"ok": true, "schema": 2, "data": ...}`，失败输出结构体至 stderr，详情见 [specs/cli-json-contract.md](specs/cli-json-contract.md)）。
- **HTTP 服务**：仅监听回环地址（`127.0.0.1` / `localhost` / `::1`），业务接口强制校验 `Authorization: Bearer <BD_SERVER_TOKEN>`，并通过 `X-BD-Account` 指定账户；上传/下载返回 `202` + `task_id` 异步执行。
- **MCP Server**：工具均为 `Baidu` 门面的薄封装；破坏性操作（如 `delete_files`）必须显式传入 `confirm=true`。
