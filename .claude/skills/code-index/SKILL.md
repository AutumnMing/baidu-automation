---
name: code-index
description: 扫描项目源码与测试，生成或增量更新代码功能索引、实现架构快照（含 Mermaid 图）、开发踩坑记录、安装指南与归档汇总。适用于项目结构变化后同步文档、新成员熟悉代码库或阶段性归档；支持 dry_run 预览差异而不改动文件。
---

# Skill: code-index

- **ID**: `code-index`
- **名称**: 项目代码索引与开发记录归档
- **版本**: `2.0`

## 硬性规则

1. **禁止修改业务逻辑代码**：仅新增或更新文档，不修改 `src/`、`tests/`、`config/`、`pyproject.toml` 等业务与配置代码。
2. **保护历史设计与人工文档**：
   - 不得覆盖根目录 `ARCHITECTURE.md`（保留为历史设计与阶段计划文档）。
   - `README.md` 与 `docs/guides/dev-troubleshoot.md` **仅做增量更新**，严禁覆盖已有的人工编写章节与历史踩坑记录。
3. **dry_run 预览模式**：`dry_run=true`（默认）时仅运行扫描并输出差异报告，**不创建或修改任何文件**。
4. **敏感信息与缓存目录隔离**：
   - 扫描必须排除 `.venv/`、`venv/`、`build/`、`dist/`、`*.egg-info/`、`__pycache__/`、`.git/`、`.mypy_cache/`、`.pytest_cache/`、`.ruff_cache/`、`.phase0/`、`.claude/`。
   - **严禁读取或写入** `.env`、`.env.*`、令牌、密钥或任何凭据文件。
5. **不做越界操作**：不做代码风险扫描、不做项目脚手架初始化、不自动修复代码、不移动源码、不清理缓存、不自动下载外部模型或数据集。

## 入参

- `project_root`: 字符串，默认 `"."`
- `src_dir`: 字符串，默认 `"src/baidu_automation"`
- `tests_dir`: 字符串，默认 `"tests"`
- `dry_run`: 布尔值，默认 `true`

## 执行顺序（严格按顺序执行）

### 阶段 1：确定性 AST 扫描与代码功能索引

1. 优先运行内置扫描脚本获取一致的统计口径与模块元数据：
   ```bash
   python .claude/skills/code-index/scripts/scan_codebase.py --root <project_root> --src <src_dir> --tests <tests_dir> --format markdown
   ```
   （需要结构化数据时可使用 `--format json`。）
2. 基于扫描结果补充各模块职责说明、关键入参/输出与依赖关系，按包分组。
3. 若 `dry_run=true`，将本次扫描的文件数、行数、包统计、新增/移除模块与现有 `docs/guides/code-index.md` 对比，输出差异报告后**在此停止或仅继续生成只读预览**。
4. 若 `dry_run=false`，写入输出：`docs/guides/code-index.md`。

### 阶段 2：梳理项目架构与 Mermaid 图

1. 基于阶段 1 的包级依赖边与源码调用关系，梳理分层架构、目录职责、关键数据流与扩展点。
2. 生成或更新独立 Mermaid 源文件：`docs/guides/architecture.mmd`。
3. 生成或更新实现快照文档：`docs/guides/architecture.md`（需内嵌或引用 `architecture.mmd`，并在文首注明与根目录 `ARCHITECTURE.md` 的分工）。

### 阶段 3：增量整理开发问题与踩坑记录

1. 检索代码注释、现有文档与近期变更，提取新发现的问题现象、根因、处理方案与备注。
2. 与现有 `docs/guides/dev-troubleshoot.md` 比对，**仅追加或更新受影响条目**，保留原有编号与人工维护模板。
3. 输出：`docs/guides/dev-troubleshoot.md`。

### 阶段 4：检查与增量更新基础文档

1. 检查根目录 `README.md` 中的文档索引、命令说明与当前实现是否一致，仅增量补充缺失或变更部分。
2. 核对并更新环境依赖、安装方式、配置与验证步骤。
3. 输出：根目录 `README.md`（增量）、`docs/guides/install.md`。

### 阶段 5：归档汇总清单

生成或更新 `docs/plans/code-index-summary.md`，记录本次扫描口径（源码文件数、行数、测试文件数、包数量、包级依赖边）、产物清单、未修改的遗留观察项与验证状态：

- [ ] 代码功能索引已完成（`docs/guides/code-index.md`）
- [ ] 项目架构文档 + Mermaid 图已生成（`docs/guides/architecture.md`、`docs/guides/architecture.mmd`）
- [ ] 开发踩坑记录已增量核对（`docs/guides/dev-troubleshoot.md`）
- [ ] README 增量核对完成、INSTALL 文档齐全（`README.md`、`docs/guides/install.md`）
- [ ] 模块依赖关系与归档汇总已完成（`docs/plans/code-index-summary.md`）
