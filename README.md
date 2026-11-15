# Baidu Automation

百度网盘自动化 CLI。底层自行实现官方开放平台 HTTP API 客户端，不依赖第三方 SDK，
也不通过 `subprocess` 调用任何网盘 CLI。

## 环境要求

- Python 3.13+
- Windows 10/11（其他平台未验证）

## 安装

```bash
python -m venv .venv
```

```bash
.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

## 配置

```bash
cp .env.example .env
```

在 `.env` 中填写：

| 变量 | 说明 |
|---|---|
| `BD_APP_KEY` | 控制台应用的 AppKey |
| `BD_APP_SECRET` | 控制台应用的 SecretKey |
| `BD_APP_NAME` | 应用名称，对应网盘目录 `/apps/{名称}` |
| `BD_APP_ID` | 可选，用于下载源接口 |

配置优先级：命令行参数 > 环境变量 / `.env` > `config/default.toml` > 代码默认值。

```bash
bd config show
```

```bash
bd config check
```

## 命令

当前处于 Phase 1（工程骨架），可用命令：

```bash
bd version
```

```bash
bd config show
```

```bash
bd config check
```

## 开发

```bash
.venv/Scripts/python.exe -m pytest
```

```bash
.venv/Scripts/python.exe -m ruff check src tests
```

```bash
.venv/Scripts/python.exe -m mypy
```

## 文档

- [ARCHITECTURE.md](ARCHITECTURE.md)：架构与阶段计划
- [docs/Baidu-api-reference.md](docs/Baidu-api-reference.md)：官方 API 参考（含实测修正）
- [docs/phase0-results.md](docs/phase0-results.md)：Phase 0 实测结果
- [docs/设备码授权.md](docs/设备码授权.md)：设备码授权流程
