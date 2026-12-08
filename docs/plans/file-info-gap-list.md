# 文件信息获取能力差距清单

> 日期：2026-12-08
> 依据：`docs/specs/baidu-api-reference.md`（优先）、`api/files.py`、`services/file_service.py`。官网未查，遇到 md 无法回答的问题再查。
> 范围：文件查询类接口（list / listall / meta / filemetas / search / uinfo / quota）。

## 1. 现状对照

| 能力 | md 结论 | 代码现状 | 评价 |
| --- | --- | --- | --- |
| `list` | 实测可读根目录 | `list_dir`、`list_tree` 已实现 | ✅ 可用 |
| `search` | `num` 无效（实测固定最多 50 条），`page=1` 两次返回不同集合且 `has_more=0`，不可可靠翻页 | 已实现单次请求，无需再做翻页循环 | ✅ 行为已明确 |
| `meta` | 实测仅应用目录可用，不返回 `dlink` | `FilesAPI.meta`、`FileService.info` 已实现 | ⚠️ 目录外报 `20020` |
| `filemetas(target)` | 实测可用，取 `dlink` 必须用它 | `FilesAPI` 中缺失 | ❌ 缺失 |
| `filemetas(fsids)` | 最多 100 个，走 `multimedia` | 缺失 | ❌ 缺失 |
| `listall` | 目录外报 `20020`，分页用 `cursor` | `list_all` 的 `cursor` 处理正确，但 `FileService.list_files` 仍依赖它 | ❌ 与 md 冲突 |
| `quota`、`uinfo` | DOC+ | `api/user.py` 已完整实现（`uinfo` 传 `vip_version=v2`，`quota` 传 `checkfree=1, checkexpire=1`），有单测 | ✅ 已核对 |
| `block_list` 校验 | 实测 `block_list[0]` 等于本地 MD5 | `FileEntry.block_list` 已声明并有单测；下载层 `TransferAPI.get_dlink` 已有独立 `filemetas` 实现 | ✅ 已核对 |
| 语义搜索 | 标准 xpan REST 无公开语义搜索接口（仅见于 MCP 工具封装） | 保持关键词 `search`，暂不接入 | ✅ 已调研 |

## 2. 已确认决策

1. **产出**：先出本差距清单，之后再决定是否开发。
2. **`info`**：主路径改用 `filemetas(target)`，失败时回退到“父目录 `list` + 文件名匹配”。
3. **`list_files`**：应用目录内优先 `listall`，报 `20020` 时回退到逐层 `list`；应用目录外直接逐层 `list`。
4. **`search` 分页**：先用真实账号实测 `num`、`page`、`has_more`，再决定是否加分页。实测前先查 md，md 没有再查官网。

## 3. 待办（按优先级）

| 优先级 | 事项 | 状态 |
| --- | --- | --- |
| P0 | `FilesAPI` 补 `filemetas(target)`（POST，`dlink=1`） | 已完成 |
| P0 | `FilesAPI` 补 `filemetas(fsids)`（GET，≤100） | 已完成 |
| P0 | `FileService.info` 按决策 2 改造 | 已完成 |
| P0 | `FileService.list_files` 按决策 3 改造 | 已完成 |
| P1 | 实测 `search` 的 `num`、`page`、`has_more`（TBD-05） | 已完成 |
| P1 | 核对 `quota`、`uinfo`、`FileEntry.block_list`；确认下载层是否已有自己的 `filemetas` | 已完成 |
| P2 | 语义搜索（TBD-10） | 已完成 |
| P2 | TBD-07（分片边界）、TBD-08（限流）、TBD-09（dlink 过期重取） | 已完成 |

## 4. 开放问题

- `filemetas(target)` 在应用目录外是否同样受限（未实测）。
- 是否在清单完成后立即开发 P0。
