# 本地构建、运行与测试命令

> 命令以 Windows PowerShell / Git Bash 为例，假设虚拟环境位于 `.venv/`。详细安装与故障排查见 [guides/install.md](guides/install.md) 与 [guides/dev-troubleshoot.md](guides/dev-troubleshoot.md)。

## 1. 环境初始化与安装

```powershell
# 创建虚拟环境
python -m venv .venv

# 安装基础包 + 开发测试工具（pytest / ruff / mypy）
.venv/Scripts/python.exe -m pip install -e ".[dev]"

# 按需安装可选扩展（HTTP 服务 / MCP Server）
.venv/Scripts/python.exe -m pip install -e ".[dev,server,mcp]"
```

配置本地凭据：

```powershell
cp .env.example .env
# 在 .env 中填写 BD_APP_KEY、BD_APP_SECRET、BD_APP_NAME
```

## 2. 构建 Wheel

```powershell
.venv/Scripts/python.exe -m pip wheel . --no-deps -w dist
```

## 3. 运行方式

### 3.1 CLI 命令

```powershell
# 配置与版本检查
bd config show
bd config check
bd version

# 认证与多账户管理
bd auth login                  # 设备码授权
bd --account work auth login --code   # 授权码登录并绑定 work 账户
bd auth status --remote
bd account list

# 常用网盘操作（等价于 python -m baidu_automation ...）
bd files list
bd files list / --recursive --dirs-only --depth 2 --order name --asc
bd upload file D:\data\a.zip
bd download file /apps/autobp/a.zip --local D:\Downloads
bd compress dir D:\data\photos --upload
bd task list

# 机器可读 JSON 输出（v2 统一外壳）
bd --json-version 2 files list /apps/autobp --json
```

### 3.2 本地 HTTP 服务（需 `[server]`）

```powershell
# 需先在 .env 设置 BD_SERVER_TOKEN（至少 16 个字符）
bd serve --port 8765
# OpenAPI 文档地址：http://127.0.0.1:8765/docs
```

### 3.3 MCP Server（需 `[mcp]`）

```powershell
# 以 stdio 传输运行
bd mcp
```

### 3.4 作为 Python 库使用

```python
from baidu_automation import Baidu

with Baidu.from_account("default") as bd:
    res = bd.files.list_dir()
    for entry in res.entries:
        print(entry.path, entry.size)
```

## 4. 静态检查与测试命令

> 与 [.github/workflows/ci.yml](../.github/workflows/ci.yml) `quality` job 保持一致：

```powershell
# Ruff 代码检查与格式校验
.venv/Scripts/python.exe -m ruff check src tests scripts
.venv/Scripts/python.exe -m ruff format --check src tests scripts

# Mypy 静态类型检查
.venv/Scripts/python.exe -m mypy

# 运行单元测试（排除需要真实账号的 integration 用例）
.venv/Scripts/python.exe -m pytest -q -m "not integration"

# 单元测试 + 分支覆盖率报告
.venv/Scripts/python.exe -m pytest -m "not integration" --cov=baidu_automation --cov-report=term-missing
```

## 5. 集成测试与端到端验证（需真实账号令牌）

```powershell
# 集成测试（未登录时自动跳过）
.venv/Scripts/python.exe -m pytest tests/integration -q -m integration

# 全链路端到端检查（自动创建并清理远端/本地测试数据）
.venv/Scripts/python.exe scripts/e2e_check.py
```
