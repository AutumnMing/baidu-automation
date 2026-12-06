# 文档归档汇总

> `code_index` 技能执行记录。扫描根目录 `.`，本次为正式生成（非 dry_run）。
> 文档生成阶段未修改业务代码；之后已按 [p4-task-plan.md](p4-task-plan.md) 实施本地批量压缩，并同步更新本文计数。

## 1. 完成清单

- [x] 代码功能索引已完成　→ [code_index.md](../guides/code-index.md)
- [x] 项目架构文档 + Mermaid 图已生成　→ [architecture.md](../guides/architecture.md)、[architecture.mmd](../guides/architecture.mmd)
- [x] 开发踩坑记录文档已创建　→ [dev_troubleshoot.md](../guides/dev-troubleshoot.md)
- [x] README、INSTALL 文档齐全　→ [README.md](../../README.md)（已存在，追加索引）、[INSTALL.md](../guides/install.md)
- [x] 模块依赖关系梳理完成　→ [architecture.md](../guides/architecture.md) 第 4、7 节
- [x] 归档汇总清单已生成　→ 本文

## 2. 本次产物

| 文件 | 类型 | 说明 |
| --- | --- | --- |
| `docs/code_index.md` | 新增 | 67 个源码模块的包级统计、逐文件符号、接口与依赖 |
| `docs/architecture.md` | 新增 | 实现快照：分层、目录、依赖图、7 条关键数据流、扩展点 |
| `docs/architecture.mmd` | 新增 | 模块依赖图源文件（Mermaid `graph TD`） |
| `docs/dev_troubleshoot.md` | 新增 | 9 类共 45 条问题的现象 / 根因 / 处理 / 备注 |
| `docs/INSTALL.md` | 新增 | 环境要求、安装、配置、登录、验证、可选组件、升级卸载 |
| `docs/p4-task-plan.md` | 修改 | 从 PikPak 方案改写为本项目的批量压缩计划，并记录实施状态 |
| `README.md` | 修改 | 文档索引、压缩命令、配置项与故障排查 |
| `docs/index_summary.md` | 新增 | 本汇总 |

压缩特性实施阶段改动了 `src/`、`tests/`、`config/default.toml` 与 `.env.example`；
`ARCHITECTURE.md` 仍未改动（保留其原有未提交修改）。

## 3. 扫描口径

| 项目 | 值 |
| --- | --- |
| 源码文件 | 67 个 `.py`，7577 行 |
| 测试文件 | 50 个 `test_*.py` |
| 包数量 | 9 个（含根目录模块） |
| 包级依赖边 | 38 组 |
| 排除项 | `.venv/`、`build/`、`*.egg-info/`、`__pycache__/`、cache、`.env`、`.phase0/` |

## 4. 文档关系

```text
README.md
├── docs/INSTALL.md                 安装与部署
├── docs/architecture.md            当前实现架构（快照）
│   └── docs/architecture.mmd       依赖图源文件
├── docs/code_index.md              逐文件索引
├── docs/dev_troubleshoot.md        问题与踩坑
├── docs/p4-task-plan.md            本地批量压缩的设计与实施状态
├── ARCHITECTURE.md                 历史设计与阶段计划
└── docs/对外能力方案.md            后续演进方案
```

`ARCHITECTURE.md` 与 `docs/architecture.md` 分工：

- `ARCHITECTURE.md`：为什么这样设计、阶段计划、历史风险与决策。
- `docs/architecture.md`：代码现在实际怎么分层、怎么调用，随代码更新。

## 5. 生成过程中发现、但未修改的问题

以下为文档整理时的观察，均未改动代码，供后续单独处理：

1. **`account remove --purge` 帮助文本与实现不一致**：帮助写作「同时删除任务库与日志」，实现只删除 `profiles/<alias>/`；日志位于 `logs/<alias>/`，不会被清除。已记录在 `dev_troubleshoot.md` 7.3。
2. **3 处包级循环依赖**：`adapters ↔ api`、`services ↔ runtime`、`tasks ↔ storage`。模块粒度上不阻断导入，且 `tasks` 的循环是有意设计，已记录在 `architecture.md` 第 7 节。
3. **`bd files list` 的 Git Bash 路径转换**：属于环境行为，已在 README 与 `dev_troubleshoot.md` 记录规避方式。

## 6. 验证情况

- [x] 扫描结果与实际文件清单一致（67 个源码文件、50 个测试文件）
- [x] 新文档中的相对链接指向存在的文件
- [x] 未读取或写入任何令牌、密钥、`.env`
- [x] `docs/architecture.mmd` 与 `architecture.md` 中的依赖图一致
- [x] 全量单元测试：419 通过、1 跳过，覆盖率 88%；`ruff`、`mypy` 无告警
- [x] 真实 7-Zip 24.08 验收：7z / zip、跳过、覆盖、分卷、校验、删源
- [ ] Mermaid 渲染未在浏览器中实际验证（语法按标准 `graph TD` / `sequenceDiagram` / `flowchart` 编写）
- [ ] 真实百度账号下的「压缩后上传」未验证（上传链路使用假上传器做单元测试）

## 7. 后续维护建议

1. 代码结构变化后重新运行 `code_index`，优先更新 `code_index.md` 与 `architecture.md`。
2. 新增踩坑记录使用 `dev_troubleshoot.md` 第 10 节的模板。
3. 修复第 5 节列出的不一致后，同步更新对应文档条目。
