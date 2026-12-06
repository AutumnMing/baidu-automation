# Phase 0 实测结果

> 执行时间：2026-11-15T17:25:26
> 应用目录：`/apps/autobp`
> 本文件由 `scripts/phase0_probe.py run` 生成, 内容为真实接口返回, 不含任何密钥。

| 编号 | 探测项 | 结果 | 说明 |
|---|---|---|---|
| C01 | 用户信息 method=uinfo | PASS | baidu_name=HelpLineage5w vip_type=2 uk=2125833979 |
| C02 | 网盘容量 api/quota | PASS | total=6164.0GB used=3599.8GB |
| C04 | 根目录列表(预期受限) | SKIP | 根目录可读, 说明该应用未被 2026-06-03 目录限制覆盖 |
| C06 | 创建目录 method=create | PASS | fs_id=473096399277927 |
| C03 | 应用目录列表 method=list | PASS | 2 个条目 |
| C05 | 递归列表 method=listall | PASS | {"errno": 0, "errmsg": "succ", "request_id": "474627595476243292"} |
| C07a | 三阶段上传 precreate | PASS | uploadid=N1-MjQwZTozYTY6NWEyMDpmNDE6ZTVjYzo0MmRiOjlmNzA6YTZjOToxNzk0NzM0NzI5OjQ3NDYyNzY4Njc5MDI2MjM3Mw== 待传分片=[0] |
| C07b | 获取上传域名 locateupload | PASS | servers=['https://xafj-ct11.pcs.baidu.com', 'https://c7.pcs.baidu.com'] |
| C07c | 分片上传 superfile2 | PASS | md5=d8feb0d3cf4082e85fabd3c439530707 |
| C07d | 创建文件 method=create | PASS | fs_id=1062290231058675 云端 md5=ce63c78f5h557d3c38704260d6001e2b |
| C07e | 云端 md5 与本地 MD5 对照 | PASS | 本地=d8feb0d3cf4082e85fabd3c439530707 云端=ce63c78f5h557d3c38704260d6001e2b (算法不同, 仅记录) |
| C08 | 查询文件信息 method=meta | PASS | size=1024 云端md5=ce63c78f5h557d3c38704260d6001e2b block_list与本地MD5一致=True dlink=无 |
| C09a | filemetas(file 端点, target) | PASS | dlink=有 {"errno": 0, "request_id": 474628197291236028} |
| C09b | filemetas(multimedia 端点, fsids) | PASS | {"errno": 0, "errmsg": "succ", "request_id": "474628283275303297"} |
| C10 | 关键词搜索 method=search | PASS | 命中 2 条 |
| C13 | dlink Range 请求 | PASS | HTTP 206 长度=100 |
| C14 | 完整下载与内容比对 | PASS | HTTP 200 字节=1024/1024 内容一致 |
| C16a | 下载源接口 method=download | PASS | HTTP 200 直接返回文件 字节=1024 内容一致=True |
| C16b | method=download + Range | PASS | HTTP 206 长度=100 |
| C11 | 文件管理 rename | PASS | {"errno": 0, "request_id": 474629043212960549} |
| C12 | 删除文件 filemanager delete | PASS | {"errno": 0, "request_id": 474629154315980733} |
| C15 | 单步上传 pcs/file | PASS | fs_id=775419759147117 |
| C17 | 清理测试目录 | PASS | {"errno": 0, "request_id": 474629767140511873} |
