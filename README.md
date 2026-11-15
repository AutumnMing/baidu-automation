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

认证（令牌用 Windows DPAPI 加密后存放于用户配置目录）：

```bash
bd auth login
```

```bash
bd auth status
```

```bash
bd auth logout
```

**多账号**：设备码授权会沿用浏览器当前登录的百度账号。要指定授权哪个账号，改用授权码模式
——它会加 `force_login=1`，强制在授权页输入账号密码：

```bash
bd auth login --code
```

```bash
bd auth status --remote
```

`--remote` 会联网查询当前令牌对应的账号名，用来确认授权的是不是目标账号。

账号与容量：

```bash
bd user info
```

```bash
bd user quota
```

文件操作（路径默认锚定应用目录 `/apps/{BD_APP_NAME}`）：

```bash
bd files list
```

```bash
bd files search 关键词
```

```bash
bd files mkdir /apps/autobp/新目录
```

```bash
bd files rename /apps/autobp/a.txt b.txt
```

```bash
bd files move /apps/autobp/a.txt /apps/autobp/sub
```

```bash
bd files copy /apps/autobp/a.txt /apps/autobp/sub
```

```bash
bd files delete /apps/autobp/a.txt --yes
```

上传（默认落在 `/apps/{BD_APP_NAME}`，可用 `--remote` 指定其他目录）：

```bash
bd upload file D:\data\a.zip
```

```bash
bd upload file D:\data\a.zip --remote /apps/autobp/backup --name b.zip --overwrite
```

```bash
bd upload dir D:\data\photos
```

分片大小按账号身份自动选择（普通 4 MB / 会员 16 MB / 超会 32 MB），单文件分片数上限 1024。

查看远端文件详情（大小、云端 MD5、分片 MD5）：

```bash
bd files info /apps/autobp/a.zip
```

下载（默认流式写入，支持断点续传；已存在同名文件会从断点继续）：

```bash
bd download file /apps/autobp/a.zip --local D:\Downloads
```

```bash
bd download dir /apps/autobp/photos --local D:\photos
```

```bash
bd download file /apps/autobp/a.zip --local D:\Downloads --no-resume
```

配置与版本：

```bash
bd config show
```

```bash
bd version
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
