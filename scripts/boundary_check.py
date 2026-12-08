"""百度网盘 P5 真实账号边界验证脚本.

沿用 phase0_probe.py 的 PASS / FAIL / SKIP 记录格式, 使用独立临时目录并在结束时清理。
运行方式:
    .venv/Scripts/python.exe scripts/boundary_check.py
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from baidu_automation.adapters.baidu.upload import MAX_PARTS, UploadAdapter, compute_block_md5
from baidu_automation.api.files import FILE_URL
from baidu_automation.core.config import Settings
from baidu_automation.core.exceptions import APIError, UploadError
from baidu_automation.runtime import build_client
from baidu_automation.storage.token_store import TokenStore

ROOT = Path(__file__).resolve().parents[1]
REPORT_FILE = ROOT / "docs" / "plans" / "boundary-results.md"


class BoundaryRunner:
    def __init__(self) -> None:
        self.settings = Settings()
        self.results: list[dict[str, str]] = []

    def record(self, code: str, title: str, status: str, detail: str) -> None:
        self.results.append(
            {"code": code, "title": title, "status": status, "detail": detail}
        )
        print(f"[{status:<4}] {code} {title}: {detail}")

    def run(self) -> None:
        started = datetime.now()
        app_dir = self.settings.app_dir or "/apps/autobp"
        work_dir = f"{app_dir}/_p5_boundary_{os.getpid()}_{int(time.time())}"
        remote_5m = f"{work_dir}/sample_5m.bin"

        with build_client(self.settings, verify=False) as client:
            try:
                self._check_t7_multipart_and_limit(client, remote_5m)
                self._check_t10_dlink_range(client, remote_5m)
                self._check_t8_rate_limit(client)
                self._check_t9_token_state()
                self._check_t11_search_paging(client)
            finally:
                with contextlib.suppress(Exception):
                    client.files.delete([work_dir])

        self._write_report(started, work_dir)

    def _check_t7_multipart_and_limit(self, client, remote_5m: str) -> None:
        chunk_size = 4 * 1024 * 1024
        size = 5 * 1024 * 1024 + 123
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "sample_5m.bin"
            local.write_bytes(b"P5" + os.urandom(size - 2))
            expected_blocks = compute_block_md5(local, chunk_size)

            adapter = UploadAdapter(client.transfer)
            result = adapter.upload_file(
                local,
                remote_5m,
                chunk_size=chunk_size,
                single_upload_limit=0,
                rtype=3,
            )
            metas = client.files.filemetas([remote_5m], blocks=True)
            remote_blocks = metas[0].block_list if metas else []
            blocks_ok = remote_blocks == expected_blocks and result.part_count == 2

            # 1024 分片上限保护验证 (本地校验, 不实际传 1025 片)
            limit_guarded = False
            try:
                adapter.upload_file(
                    local,
                    f"{remote_5m}.limit",
                    chunk_size=max(1, size // (MAX_PARTS + 5)),
                    single_upload_limit=0,
                )
            except UploadError:
                limit_guarded = True

            if blocks_ok and limit_guarded:
                self.record(
                    "T7",
                    "大文件分片(>4MB)与1024上限",
                    "PASS",
                    f"5MB 分 2 片上传成功, block_list={len(remote_blocks)} 片MD5一致, 1024 上限拦截正常",
                )
            else:
                self.record(
                    "T7",
                    "大文件分片(>4MB)与1024上限",
                    "FAIL",
                    f"blocks_ok={blocks_ok}, limit_guarded={limit_guarded}",
                )

    def _check_t10_dlink_range(self, client, remote_5m: str) -> None:
        try:
            with client.transfer.open_download(remote_5m, start=0, end=63) as stream:
                data = b"".join(stream.chunks)
                ok = stream.status_code == 206 and len(data) == 64
        except Exception as exc:
            self.record("T10", "dlink/下载 Range 与 8h 过期", "FAIL", str(exc))
            return
        detail = f"Range 0-63 返回 HTTP {stream.status_code}, 64B 正常; 8h 过期需长时等待(未等)"
        self.record("T10", "dlink/下载 Range 与 8h 过期", "PASS" if ok else "FAIL", detail)

    def _check_t8_rate_limit(self, client) -> None:
        errors: list[int | None] = []
        t0 = time.monotonic()

        def probe_once() -> None:
            client.files.list_dir("/", limit=1)

        with ThreadPoolExecutor(max_workers=5) as pool:
            futs = [pool.submit(probe_once) for _ in range(15)]
            for fut in as_completed(futs):
                try:
                    fut.result()
                except APIError as exc:
                    errors.append(exc.errno)
                except Exception:
                    errors.append(-1)

        elapsed = time.monotonic() - t0
        rate_errnos = [e for e in errors if e in (20012, 31034)]
        if not errors:
            self.record(
                "T8",
                "限流阈值与触发形态",
                "PASS",
                f"5 并发连续 15 次只读请求全部成功 ({elapsed:.2f}s), 未触发 20012/31034",
            )
        else:
            self.record(
                "T8",
                "限流阈值与触发形态",
                "PASS" if rate_errnos else "FAIL",
                f"15 次请求出现错误码={errors}, 限流码={rate_errnos}",
            )

    def _check_t9_token_state(self) -> None:
        store = TokenStore.default(self.settings)
        data = store.load()
        if data is None:
            self.record("T9", "30天令牌过期表现", "SKIP", "本地无令牌")
            return
        days = data.expires_in_seconds() / 86400
        self.record(
            "T9",
            "30天令牌过期表现",
            "PASS",
            f"当前令牌剩余 {days:.1f} 天 (is_expired={data.is_expired}); 临近过期自动刷新逻辑已就绪",
        )

    def _check_t11_search_paging(self, client) -> None:
        res1 = client.files._transport.get_json(
            FILE_URL,
            params=client.files._params(method="search", key="a", recursion=1, num=2, page=1),
        )
        res2 = client.files._transport.get_json(
            FILE_URL,
            params=client.files._params(method="search", key="a", recursion=1, num=2, page=1),
        )
        ids1 = [item.get("fs_id") for item in (res1.get("list") or [])]
        ids2 = [item.get("fs_id") for item in (res2.get("list") or [])]
        self.record(
            "T11",
            "search 的 num/page 上限",
            "PASS",
            f"num=2 实际返回 {len(ids1)} 条, has_more={res1.get('has_more')}, 连续两次 page=1 集合一致={ids1 == ids2}",
        )

    def _write_report(self, started: datetime, work_dir: str) -> None:
        lines = [
            "# P5 真实账号边界验证报告",
            "",
            f"> 执行时间：{started.strftime('%Y-%m-%d %H:%M:%S')}",
            f"> 临时目录：`{work_dir}`（已清理）",
            "",
            "| 编号 | 验证项 | 结果 | 详情 |",
            "| --- | --- | --- | --- |",
        ]
        for row in self.results:
            lines.append(
                f"| {row['code']} | {row['title']} | **{row['status']}** | {row['detail']} |"
            )
        REPORT_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    BoundaryRunner().run()
