"""端到端验证: 用真实账号把 CLI 全链路跑一遍.

覆盖: 认证状态 -> 账号/容量 -> 建目录 -> 单文件上传(小/大) -> 目录上传
-> 列表/详情 -> 下载(整文件/目录/断点续传) -> 重命名/复制/移动/删除
-> 任务列表与详情 -> 清理。

用法(必须在已登录的终端里运行):
    .venv/Scripts/python.exe scripts/e2e_check.py

多账户场景可用 BD_ACCOUNT 指定账户:
    BD_ACCOUNT=work .venv/Scripts/python.exe scripts/e2e_check.py

脚本只在应用目录下创建临时子目录, 结束时删除; 失败时也会尽力清理。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".venv" / "Scripts" / "python.exe"
if not PYTHON.exists():  # 非 Windows 或未用 venv 时退回当前解释器
    PYTHON = Path(sys.executable)

results: list[tuple[str, bool, str]] = []


def record(step: str, ok: bool, detail: str = "") -> bool:
    results.append((step, ok, detail))
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {step}" + (f"  {detail}" if detail else ""))
    return ok


def run_cli(*args: str) -> tuple[int, str, str]:
    """调用 CLI, 返回 (退出码, stdout, stderr)."""
    completed = subprocess.run(
        [str(PYTHON), "-m", "baidu_automation", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        # 子进程按系统区域编码输出(Windows 下为 GBK), 这里跟随区域设置解码
        errors="replace",
        timeout=600,
        check=False,
    )
    return completed.returncode, completed.stdout, completed.stderr


def md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def settings_base_dir() -> str:
    sys.path.insert(0, str(ROOT / "src"))
    from baidu_automation.core.config import Settings

    return Settings().app_dir or "/apps/baidu-automation-e2e"


def main() -> int:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    remote = f"{settings_base_dir()}/_e2e_{stamp}"
    workspace = Path(tempfile.mkdtemp(prefix="bd_e2e_"))
    src = workspace / "src"
    out = workspace / "out"
    src.mkdir(parents=True)

    small = src / "small.bin"
    small.write_bytes(os.urandom(1024))
    big = src / "big.bin"
    big.write_bytes(os.urandom(40 * 1024 * 1024))
    tree = src / "tree"
    (tree / "sub").mkdir(parents=True)
    (tree / "a.txt").write_bytes(os.urandom(2048))
    (tree / "sub" / "b.txt").write_bytes(os.urandom(4096))

    print(f"远端测试目录: {remote}")
    print(f"本地工作目录: {workspace}\n")

    try:
        code, stdout, stderr = run_cli("auth", "status", "--remote")
        record(
            "auth status --remote",
            code == 0 and "当前账号" in stdout,
            stdout.strip().splitlines()[-1] if stdout.strip() else stderr.strip(),
        )

        code, stdout, _ = run_cli("user", "info", "--json")
        info = json.loads(stdout) if code == 0 else {}
        record("user info --json", code == 0 and bool(info.get("uk")), f"uk={info.get('uk')}")

        code, stdout, _ = run_cli("user", "quota", "--json")
        quota = json.loads(stdout) if code == 0 else {}
        record(
            "user quota --json",
            code == 0 and quota.get("total", 0) > 0,
            f"total={quota.get('total')}",
        )

        code, stdout, _ = run_cli("files", "mkdir", remote)
        record("files mkdir", code == 0, stdout.strip())

        code, stdout, stderr = run_cli("upload", "file", str(small), "--remote", remote, "--json")
        record(
            "upload file (1KB)",
            code == 0 and small.stat().st_size == 1024,
            (stdout + stderr).strip()[:80],
        )

        code, stdout, stderr = run_cli("upload", "file", str(big), "--remote", remote, "--json")
        uploaded = json.loads(stdout) if code == 0 else {}
        record(
            "upload file (40MB)",
            code == 0 and uploaded.get("size") == big.stat().st_size,
            f"size={uploaded.get('size')}",
        )

        code, stdout, stderr = run_cli("upload", "dir", str(tree), "--remote", f"{remote}/tree")
        record(
            "upload dir (2 files)",
            code == 0 and "成功 2" in stdout,
            stdout.strip().splitlines()[-1] if stdout.strip() else stderr.strip(),
        )

        code, stdout, _ = run_cli("files", "list", remote, "--json")
        entries = json.loads(stdout) if code == 0 else []
        names = {entry.get("server_filename") for entry in entries}
        record(
            "files list",
            code == 0 and {"small.bin", "big.bin", "tree"} <= names,
            f"条目={sorted(names)}",
        )

        code, stdout, _ = run_cli("files", "info", f"{remote}/big.bin")
        record(
            "files info",
            code == 0 and "分片数" in stdout,
            stdout.strip().splitlines()[2] if stdout.strip() else "",
        )

        code, stdout, stderr = run_cli(
            "download", "file", f"{remote}/small.bin", "--local", str(out)
        )
        downloaded = out / "small.bin"
        record(
            "download file",
            code == 0 and downloaded.exists() and md5(downloaded) == md5(small),
            f"md5={'一致' if downloaded.exists() and md5(downloaded) == md5(small) else '不一致'}",
        )

        code, stdout, stderr = run_cli(
            "download", "dir", f"{remote}/tree", "--local", str(out / "tree")
        )
        tree_ok = all(
            (out / "tree" / rel).exists() and md5(out / "tree" / rel) == md5(tree / rel)
            for rel in (Path("a.txt"), Path("sub/b.txt"))
        )
        record(
            "download dir", code == 0 and tree_ok, "两个文件 md5 一致" if tree_ok else "md5 不一致"
        )

        downloaded.write_bytes(downloaded.read_bytes()[:100])
        code, stdout, stderr = run_cli(
            "download", "file", f"{remote}/small.bin", "--local", str(out)
        )
        resumed = "续传" in stdout and md5(downloaded) == md5(small)
        record(
            "download resume",
            code == 0 and resumed,
            "从断点续传且 md5 一致" if resumed else (stdout + stderr).strip()[:120],
        )

        code, _, _ = run_cli("files", "rename", f"{remote}/small.bin", "small2.bin")
        code2, stdout, _ = run_cli("files", "list", remote, "--json")
        renamed = code == 0 and any(
            e.get("server_filename") == "small2.bin" for e in json.loads(stdout)
        )
        record("files rename", renamed)

        code, _, _ = run_cli(
            "files", "copy", f"{remote}/small2.bin", remote, "--name", "small3.bin"
        )
        code2, stdout, _ = run_cli("files", "list", remote, "--json")
        copied = code == 0 and any(
            e.get("server_filename") == "small3.bin" for e in json.loads(stdout)
        )
        record("files copy", copied)

        code, _, _ = run_cli(
            "files", "move", f"{remote}/small3.bin", f"{remote}/tree", "--name", "small4.bin"
        )
        code2, stdout, _ = run_cli("files", "list", f"{remote}/tree", "--json")
        moved = code == 0 and any(
            e.get("server_filename") == "small4.bin" for e in json.loads(stdout)
        )
        record("files move", moved)

        code, _, _ = run_cli("files", "delete", f"{remote}/small2.bin", "--yes")
        code2, stdout, _ = run_cli("files", "list", remote, "--json")
        deleted = code == 0 and not any(
            e.get("server_filename") == "small2.bin" for e in json.loads(stdout)
        )
        record("files delete", deleted)

        code, stdout, _ = run_cli("task", "list", "--json", "--limit", "20")
        tasks = json.loads(stdout) if code == 0 else []
        recent = [
            t
            for t in tasks
            if remote in (t.get("source") or "") or remote in (t.get("target") or "")
        ]
        all_done = bool(recent) and all(t["status"] == "COMPLETED" for t in recent)
        record(
            "task list",
            code == 0 and all_done,
            f"本次任务 {len(recent)} 条, 全部 COMPLETED={all_done}",
        )

        if recent:
            code, stdout, _ = run_cli("task", "show", str(recent[0]["id"]), "--json")
            shown = json.loads(stdout) if code == 0 else {}
            record("task show", code == 0 and shown.get("id") == recent[0]["id"])

    finally:
        code, stdout, stderr = run_cli("files", "delete", remote, "--yes")
        cleaned = code == 0
        if not cleaned:
            print(f"清理远端目录失败: {(stdout + stderr).strip()[:200]}")
        record("cleanup remote", cleaned, remote)
        shutil.rmtree(workspace, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    failed = len(results) - passed
    print("\n" + "=" * 60)
    print(f"总计 {len(results)} 项: 通过 {passed}, 失败 {failed}")
    if failed:
        for step, ok, detail in results:
            if not ok:
                print(f"  失败: {step}  {detail}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
