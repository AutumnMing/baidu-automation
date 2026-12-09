# 贡献指南（Contributing Guide）

感谢关注并参与 **Baidu Automation** 的开发与完善！在提交 Issue 或 Pull Request 前，请阅读以下说明。

## 开发环境准备

1. **环境要求**：Python `3.13+`，建议使用虚拟环境。
2. **克隆与安装开发依赖**：

```bash
git clone https://github.com/AutumnMing/baidu-automation.git
cd baidu-automation
python -m venv .venv
```

Windows（PowerShell / Git Bash）或 Linux / macOS 下安装可编辑模式及全部开发/扩展依赖：

```bash
# Windows
.venv/Scripts/python.exe -m pip install -e ".[dev,server,mcp]"

# Linux / macOS
.venv/bin/python -m pip install -e ".[dev,server,mcp]"
```

3. **本地配置（仅运行需要真实账号的集成测试时需要）**：

```bash
cp .env.example .env
```

> 请勿将 `.env` 或任何真实令牌、密钥提交到版本库中；单元测试全部基于 Mock/Fake 运行，无需真实百度网盘账号。

## 代码规范与质量检查

在提交代码前，请确保以下检查全部通过（与 [`.github/workflows/ci.yml`](.github/workflows/ci.yml) 保持一致）：

```bash
# 代码检查与格式校验
ruff check src tests scripts
ruff format --check src tests scripts

# 类型检查
mypy

# 运行单元测试（跳过需要真实账号的集成测试）
python -m pytest -q -m "not integration"
```

如需自动格式化代码，可执行：

```bash
ruff format src tests scripts
```

## 编码约定

更详细的架构与编码约束请参考：

- [docs/tech-stack-and-structure.md](docs/tech-stack-and-structure.md)：四层架构与模块职责
- [docs/coding-conventions.md](docs/coding-conventions.md)：代码风格、日志脱敏、异常体系与 API 调用约定
- [docs/protected-configs.md](docs/protected-configs.md)：核心配置与敏感边界说明

核心原则：
- 保持分层清晰：`cli` / `server` / `mcp` 不直接拼接百度 HTTP 请求，业务逻辑收敛在 `services` 与 `api` 层。
- 严禁在日志、异常信息或测试提交中暴露 `access_token`、`refresh_token`、`BD_APP_SECRET` 等敏感字段。
- 新增或修改功能时，应补充对应的单元测试。

## 提交与 Pull Request 流程

1. 从 `master` 分支切出特性或修复分支（例如 `feat/xxx`、`fix/xxx`、`docs/xxx`）。
2. 遵循 [Conventional Commits](https://www.conventionalcommits.org/) 风格编写提交信息（如 `feat(upload): ...`、`fix(cli): ...`、`docs: ...`）。
3. 提交 PR 前在本地跑通 `ruff check`、`ruff format --check`、`mypy` 与 `pytest -m "not integration"`。
4. 按照 PR 模板填写变更说明、影响范围与验证方式；若涉及公开 CLI 输出（`--json-version 2`）或 SDK 接口变更，请同步更新文档与测试。
