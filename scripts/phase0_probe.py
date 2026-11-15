"""Phase 0 冒烟验证脚本：用真实应用与账号核实 docs/Baidu-api-reference.md 中的待实测项.

本脚本只是 Phase 0 的一次性验证工具, 不属于最终产品代码, 也不应被 package 引用.

用法:
    python scripts/phase0_probe.py login            # 设备码授权登录
    python scripts/phase0_probe.py login --code     # 授权码模式(oob)登录
    python scripts/phase0_probe.py refresh          # 刷新 access_token
    python scripts/phase0_probe.py status           # 查看本地 token 状态
    python scripts/phase0_probe.py run              # 执行全部探测项并生成报告
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / ".phase0"
TOKEN_FILE = STATE_DIR / "token.json"
REPORT_FILE = ROOT / "docs" / "phase0-results.md"

OAUTH_BASE = "https://openapi.baidu.com/oauth/2.0"
PAN = "https://pan.baidu.com"
LOCATE_URL = "https://d.pcs.baidu.com/rest/2.0/pcs/file"
# Accept-Encoding 固定 identity: 部分 pcs 节点返回的 gzip 头与实际内容不符, 会导致解码失败
HEADERS = {"User-Agent": "pan.baidu.com", "Accept-Encoding": "identity"}
TIMEOUT = 30.0


# ---------------------------------------------------------------- 基础工具


def load_env() -> None:
    """读取仓库根目录 .env, 不覆盖已有的环境变量."""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"缺少环境变量 {name}, 请在 .env 中配置(参考 .env.example)")
    return value


def new_client() -> httpx.Client:
    return httpx.Client(headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)


def save_token(payload: dict) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    data = {
        "access_token": payload.get("access_token", ""),
        "refresh_token": payload.get("refresh_token", ""),
        "scope": payload.get("scope", ""),
        "expires_at": int(time.time()) + int(payload.get("expires_in", 0) or 0),
        "saved_at": datetime.now().isoformat(timespec="seconds"),
    }
    TOKEN_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"token 已保存到 {TOKEN_FILE.relative_to(ROOT)}")


def load_token() -> dict:
    if not TOKEN_FILE.exists():
        raise SystemExit("本地没有 token, 请先执行: python scripts/phase0_probe.py login")
    return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))


def token_state(data: dict) -> str:
    expires_at = data.get("expires_at", 0)
    if expires_at > time.time():
        left = int((expires_at - time.time()) / 86400)
        return f"有效, 剩余约 {left} 天"
    return "已过期, 需要 refresh 或重新 login"


# ---------------------------------------------------------------- 授权


def cmd_login(use_code: bool) -> None:
    client_id = require_env("BD_APP_KEY")
    secret = require_env("BD_APP_SECRET")
    if use_code:
        _login_with_code(client_id, secret)
    else:
        _login_with_device_code(client_id, secret)


def _login_with_device_code(client_id: str, secret: str) -> None:
    """设备码模式: 适合无浏览器的本地 CLI 验证."""
    with new_client() as client:
        resp = client.get(
            f"{OAUTH_BASE}/device/code",
            params={
                "response_type": "device_code",
                "client_id": client_id,
                "scope": "basic,netdisk",
            },
        )
        data = resp.json()
        if "device_code" not in data:
            print("获取设备码失败:", json.dumps(data, ensure_ascii=False))
            print("如果提示不支持设备码, 可改用: python scripts/phase0_probe.py login --code")
            return

        print("=" * 60)
        print("请在任意浏览器打开下面地址并登录百度账号完成授权:")
        print(f"  授权页: {data.get('verification_url')}")
        print(f"  用户码: {data.get('user_code')}")
        print(f"  二维码: {data.get('qrcode_url')}")
        print("=" * 60)

        deadline = time.time() + int(data.get("expires_in", 300))
        interval = max(5, int(data.get("interval", 5)))
        while time.time() < deadline:
            time.sleep(interval)
            resp = client.get(
                f"{OAUTH_BASE}/token",
                params={
                    "grant_type": "device_token",
                    "code": data["device_code"],
                    "client_id": client_id,
                    "client_secret": secret,
                },
            )
            payload = resp.json()
            if payload.get("access_token"):
                save_token(payload)
                print("授权成功, scope =", payload.get("scope"))
                return
            print("等待用户授权...", json.dumps(payload, ensure_ascii=False)[:160])
        print("设备码已过期, 请重新执行 login")


def _login_with_code(client_id: str, secret: str) -> None:
    """授权码模式(oob): 浏览器回调页拿到 code 后手工粘贴."""
    url = (
        f"{OAUTH_BASE}/authorize?response_type=code&client_id={client_id}"
        "&redirect_uri=oob&scope=basic,netdisk&display=page"
    )
    print("=" * 60)
    print("请在浏览器打开下面地址并完成授权:")
    print(f"  {url}")
    print("授权后浏览器会跳到 login_success 页面, 请从地址栏复制 code 参数的值")
    print("=" * 60)
    code = input("粘贴 code: ").strip()
    if not code:
        raise SystemExit("未输入 code")
    with new_client() as client:
        resp = client.get(
            f"{OAUTH_BASE}/token",
            params={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "client_secret": secret,
                "redirect_uri": "oob",
            },
        )
        payload = resp.json()
        if not payload.get("access_token"):
            print("换取 token 失败:", json.dumps(payload, ensure_ascii=False))
            return
        save_token(payload)
        print("授权成功, scope =", payload.get("scope"))


def cmd_refresh() -> None:
    data = load_token()
    client_id = require_env("BD_APP_KEY")
    secret = require_env("BD_APP_SECRET")
    with new_client() as client:
        resp = client.get(
            f"{OAUTH_BASE}/token",
            params={
                "grant_type": "refresh_token",
                "refresh_token": data["refresh_token"],
                "client_id": client_id,
                "client_secret": secret,
            },
        )
        payload = resp.json()
        if not payload.get("access_token"):
            # 刷新失败后旧 refresh_token 已失效, 只能重新授权
            print("刷新失败, 需要重新授权:", json.dumps(payload, ensure_ascii=False))
            return
        save_token(payload)
        print("刷新成功, refresh_token 已更新")


def cmd_status() -> None:
    data = load_token()
    print("scope      :", data.get("scope"))
    print("保存时间   :", data.get("saved_at"))
    print("状态       :", token_state(data))
    print("access_token: 已保存(不在终端打印)")


# ---------------------------------------------------------------- 探测


class Probe:
    """按顺序执行探测项, 汇总为报告."""

    def __init__(self) -> None:
        self.token = load_token()["access_token"]
        self.app_name = os.environ.get("BD_APP_NAME", "").strip()
        self.app_dir = f"/apps/{self.app_name}" if self.app_name else ""
        self.work_dir = f"{self.app_dir}/_phase0_probe" if self.app_dir else ""
        self.results: list[dict] = []
        self.uk = 0
        self.sample_file = f"{self.work_dir}/probe_{int(time.time())}.bin"
        self.file_fsid: int | None = None
        self.upload_host = "https://d.pcs.baidu.com"
        self.payload = b""
        self.payload_md5 = ""
        self.dlink: str | None = None
        self.client = new_client()

    # --- 记录与输出

    def record(self, cid: str, title: str, ok: bool | None, detail: str) -> None:
        status = "PASS" if ok is True else ("FAIL" if ok is False else "SKIP")
        self.results.append({"id": cid, "title": title, "status": status, "detail": detail})
        print(f"[{status}] {cid} {title}")
        if detail:
            print(f"        {detail}")

    def _request(self, method: str, url: str, **kwargs) -> tuple[int, dict]:
        resp = self.client.request(method, url, **kwargs)
        try:
            payload = resp.json()
        except ValueError:
            payload = {"_raw": resp.text[:200]}
        return resp.status_code, payload

    def _get(self, url: str, params: dict) -> tuple[int, dict]:
        params = {**params, "access_token": self.token}
        return self._request("GET", url, params=params)

    def _post(self, url: str, params: dict, data: dict | None = None, files=None):
        params = {**params, "access_token": self.token}
        return self._request("POST", url, params=params, data=data, files=files)

    @staticmethod
    def _ok(data: dict, *expected_keys: str) -> bool:
        """判定业务是否成功.

        部分接口(如 meta、单步上传)成功时不返回 errno, 因此不能只看 errno==0.
        """
        for key in ("errno", "error_code"):
            if key in data:
                return data[key] == 0
        if "error" in data:
            return False
        if not data:
            return False
        return all(k in data for k in expected_keys) if expected_keys else True

    @staticmethod
    def _brief(payload: dict) -> str:
        keep = {
            k: payload[k]
            for k in (
                "errno",
                "errmsg",
                "error_code",
                "error_msg",
                "error",
                "error_description",
                "request_id",
            )
            if k in payload
        }
        return json.dumps(keep, ensure_ascii=False)

    # --- 各项探测

    def check_uinfo(self) -> None:
        code, data = self._get(f"{PAN}/rest/2.0/xpan/nas", {"method": "uinfo", "vip_version": "v2"})
        ok = data.get("errno") == 0
        self.uk = int(data.get("uk") or 0)
        detail = self._brief(data)
        if ok:
            detail = (
                f"baidu_name={data.get('baidu_name')} vip_type={data.get('vip_type')} uk={self.uk}"
            )
        self.record("C01", "用户信息 method=uinfo", ok, detail)

    def check_quota(self) -> None:
        code, data = self._get(f"{PAN}/api/quota", {"checkfree": 1, "checkexpire": 1})
        ok = data.get("errno") == 0
        detail = self._brief(data)
        if ok:
            total = data.get("total", 0) / 1024**3
            used = data.get("used", 0) / 1024**3
            detail = f"total={total:.1f}GB used={used:.1f}GB"
        self.record("C02", "网盘容量 api/quota", ok, detail)

    def check_app_dir_list(self) -> None:
        if not self.app_dir:
            self.record("C03", "应用目录列表 method=list", None, "未配置 BD_APP_NAME")
            return
        code, data = self._get(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "list", "dir": self.app_dir, "order": "time", "desc": 1, "limit": 10},
        )
        ok = data.get("errno") == 0
        detail = self._brief(data)
        if ok:
            detail = f"{len(data.get('list') or [])} 个条目"
        self.record("C03", "应用目录列表 method=list", ok, detail)

    def check_root_list(self) -> None:
        """根目录访问属于预期受限, 用于核实目录边界."""
        if not self.app_dir:
            self.record("C04", "根目录列表(预期受限)", None, "未配置 BD_APP_NAME")
            return
        code, data = self._get(
            f"{PAN}/rest/2.0/xpan/file", {"method": "list", "dir": "/", "limit": 5}
        )
        errno = data.get("errno")
        if errno == 0:
            self.record(
                "C04",
                "根目录列表(预期受限)",
                None,
                "根目录可读, 说明该应用未被 2026-06-03 目录限制覆盖",
            )
        else:
            self.record("C04", "根目录列表(预期受限)", True, f"按预期被拒绝: {self._brief(data)}")

    def check_listall(self) -> None:
        if not self.app_dir:
            self.record("C05", "递归列表 method=listall", None, "未配置 BD_APP_NAME")
            return
        code, data = self._get(
            f"{PAN}/rest/2.0/xpan/multimedia",
            {"method": "listall", "path": self.app_dir, "recursion": 0, "limit": 10},
        )
        ok = data.get("errno") == 0
        self.record("C05", "递归列表 method=listall", ok, self._brief(data))

    def check_mkdir(self) -> None:
        if not self.work_dir:
            self.record("C06", "创建目录 method=create", None, "未配置 BD_APP_NAME")
            return
        code, data = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "create"},
            {"path": self.work_dir, "isdir": 1, "rtype": 1},
        )
        ok = self._ok(data, "fs_id")
        detail = self._brief(data)
        if ok:
            detail = f"fs_id={data.get('fs_id')}"
        self.record("C06", "创建目录 method=create", ok, detail)

    def check_upload(self) -> bool:
        """三阶段上传: precreate -> locateupload -> superfile2 -> create."""
        if not self.work_dir:
            self.record("C07", "三阶段上传", None, "未配置 BD_APP_NAME")
            return False
        payload = os.urandom(1024)  # 内容随机, 避免命中秒传
        md5 = hashlib.md5(payload).hexdigest()
        size = len(payload)
        self.payload = payload
        self.payload_md5 = md5

        code, pre = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "precreate"},
            {
                "path": self.sample_file,
                "size": size,
                "isdir": 0,
                "autoinit": 1,
                "rtype": 3,
                "block_list": json.dumps([md5]),
            },
        )
        if pre.get("errno") != 0:
            self.record("C07", "三阶段上传 precreate", False, self._brief(pre))
            return False
        uploadid = pre.get("uploadid")
        blocks = pre.get("block_list") or [0]
        self.record("C07a", "三阶段上传 precreate", True, f"uploadid={uploadid} 待传分片={blocks}")

        code, loc = self._get(
            LOCATE_URL,
            {
                "method": "locateupload",
                "appid": 250528,
                "path": self.sample_file,
                "uploadid": uploadid,
                "upload_version": "2.0",
            },
        )
        ok = loc.get("error_code") == 0
        hosts = [s.get("server") for s in (loc.get("servers") or []) if s.get("server")]
        self.record(
            "C07b",
            "获取上传域名 locateupload",
            ok,
            f"servers={hosts[:2]}" if ok else self._brief(loc),
        )
        if not ok or not hosts:
            return False
        host = hosts[0].rstrip("/")
        self.upload_host = host

        code, up = self._post(
            f"{host}/rest/2.0/pcs/superfile2",
            {
                "method": "upload",
                "type": "tmpfile",
                "path": self.sample_file,
                "uploadid": uploadid,
                "partseq": blocks[0] if blocks else 0,
            },
            files={"file": ("chunk", payload)},
        )
        if up.get("errno", 0) != 0 and "md5" not in up:
            self.record("C07c", "分片上传 superfile2", False, self._brief(up))
            return False
        self.record("C07c", "分片上传 superfile2", True, f"md5={up.get('md5')}")

        code, created = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "create"},
            {
                "path": self.sample_file,
                "size": size,
                "isdir": 0,
                "rtype": 3,
                "uploadid": uploadid,
                "block_list": json.dumps([md5]),
            },
        )
        ok = self._ok(created, "fs_id")
        self.file_fsid = created.get("fs_id")
        self.record(
            "C07d",
            "创建文件 method=create",
            ok,
            f"fs_id={self.file_fsid} 云端 md5={created.get('md5')}" if ok else self._brief(created),
        )
        if ok and created.get("md5"):
            # 云端 md5 不是标准十六进制(含 g-z 字符), 与本地 MD5 不可直接比较,
            # 完整性以 block_list 和下载后的字节比对为准.
            self.record(
                "C07e",
                "云端 md5 与本地 MD5 对照",
                True,
                f"本地={md5} 云端={created.get('md5')} (算法不同, 仅记录)",
            )
        return ok

    def check_meta(self) -> str | None:
        """返回 dlink 供后续下载检查使用."""
        if not self.work_dir:
            self.record("C08", "查询文件信息 method=meta", None, "未配置 BD_APP_NAME")
            return None
        code, data = self._get(
            f"{PAN}/rest/2.0/xpan/file", {"method": "meta", "path": self.sample_file, "dlink": 1}
        )
        ok = self._ok(data, "list")
        dlink = None
        if ok:
            items = data.get("list") or data.get("info") or []
            info = items[0] if items else {}
            dlink = info.get("dlink")
            blocks = info.get("block_list") or []
            matched = bool(blocks) and blocks[0].lower() == self.payload_md5
            self.record(
                "C08",
                "查询文件信息 method=meta",
                True,
                f"size={info.get('size')} 云端md5={info.get('md5')} "
                f"block_list与本地MD5一致={matched} "
                f"dlink={'有' if dlink else '无'}",
            )
        else:
            self.record("C08", "查询文件信息 method=meta", False, self._brief(data))
        return dlink

    def check_filemetas(self) -> None:
        if not self.work_dir:
            self.record("C09", "批量元信息 filemetas", None, "未配置 BD_APP_NAME")
            return
        # 路径批量(file 端点, POST)
        code, data = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "filemetas"},
            {"target": json.dumps([self.sample_file]), "dlink": 1},
        )
        info = (data.get("info") or [{}])[0] if data.get("info") else {}
        self.dlink = info.get("dlink")
        self.record(
            "C09a",
            "filemetas(file 端点, target)",
            data.get("errno") == 0,
            f"dlink={'有' if self.dlink else '无'} {self._brief(data)}",
        )
        # fsids 批量(multimedia 端点, GET)
        if self.file_fsid:
            code, data = self._get(
                f"{PAN}/rest/2.0/xpan/multimedia",
                {"method": "filemetas", "fsids": json.dumps([self.file_fsid]), "dlink": 1},
            )
            self.record(
                "C09b",
                "filemetas(multimedia 端点, fsids)",
                data.get("errno") == 0,
                self._brief(data),
            )
        else:
            self.record("C09b", "filemetas(multimedia 端点, fsids)", None, "缺少 fs_id")

    def check_search(self) -> None:
        if not self.app_dir:
            self.record("C10", "关键词搜索 method=search", None, "未配置 BD_APP_NAME")
            return
        code, data = self._get(
            f"{PAN}/rest/2.0/xpan/file", {"method": "search", "key": "probe", "dir": self.app_dir}
        )
        ok = data.get("errno") == 0
        detail = self._brief(data)
        if ok:
            detail = f"命中 {len(data.get('list') or [])} 条"
        self.record("C10", "关键词搜索 method=search", ok, detail)

    def check_rename(self) -> None:
        if not self.work_dir:
            self.record("C11", "文件管理 rename", None, "未配置 BD_APP_NAME")
            return
        renamed = self.sample_file + ".renamed"
        code, data = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "filemanager", "opera": "rename"},
            {
                "async": 0,
                "ondup": "fail",
                "filelist": json.dumps([{"path": self.sample_file, "newname": Path(renamed).name}]),
            },
        )
        ok = data.get("errno") == 0
        if ok:
            self.sample_file = renamed
        self.record("C11", "文件管理 rename", ok, self._brief(data))

    def check_delete_file(self) -> None:
        code, data = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "filemanager", "opera": "delete"},
            {"async": 0, "filelist": json.dumps([self.sample_file])},
        )
        self.record("C12", "删除文件 filemanager delete", data.get("errno") == 0, self._brief(data))

    def check_dlink_range(self, dlink: str | None) -> None:
        if not dlink:
            self.record("C13", "dlink Range 请求", None, "没有拿到 dlink")
            return
        sep = "&" if "?" in dlink else "?"
        resp = self.client.get(
            f"{dlink}{sep}access_token={self.token}", headers={**HEADERS, "Range": "bytes=0-99"}
        )
        ok = resp.status_code in (200, 206)
        self.record(
            "C13", "dlink Range 请求", ok, f"HTTP {resp.status_code} 长度={len(resp.content)}"
        )

    def check_download(self, dlink: str | None) -> None:
        if not dlink:
            self.record("C14", "完整下载校验", None, "没有拿到 dlink")
            return
        sep = "&" if "?" in dlink else "?"
        resp = self.client.get(f"{dlink}{sep}access_token={self.token}")
        content = resp.content
        same = bool(self.payload) and content == self.payload
        ok = resp.status_code == 200 and len(content) == len(self.payload)
        detail = f"HTTP {resp.status_code} 字节={len(content)}/{len(self.payload)}"
        detail += " 内容一致" if same else " 内容不一致"
        self.record("C14", "完整下载与内容比对", ok and same, detail)

    def check_rapid_upload(self) -> None:
        if not self.work_dir:
            self.record("C15", "单步上传 pcs/file", None, "未配置 BD_APP_NAME")
            return
        payload = os.urandom(512)
        path = f"{self.work_dir}/rapid_{int(time.time())}.bin"
        with new_client() as client:
            resp = client.post(
                f"{self.upload_host}/rest/2.0/pcs/file",
                params={
                    "method": "upload",
                    "access_token": self.token,
                    "path": path,
                    "ondup": "overwrite",
                },
                files={"file": ("blob", payload)},
            )
        try:
            data = resp.json()
        except ValueError:
            data = {"_raw": resp.text[:200]}
        ok = self._ok(data, "fs_id")
        self.record(
            "C15", "单步上传 pcs/file", ok, f"fs_id={data.get('fs_id')}" if ok else str(data)[:160]
        )
        if ok:
            code, _ = self._post(
                f"{PAN}/rest/2.0/xpan/file",
                {"method": "filemanager", "opera": "delete"},
                {"async": 0, "filelist": json.dumps([path])},
            )

    def check_download_api(self) -> None:
        """method=download 源接口需要 app_id 与 user_id, 可选."""
        if not self.work_dir:
            self.record("C16", "下载源接口 method=download", None, "未配置 BD_APP_NAME")
            return
        app_id = os.environ.get("BD_APP_ID", "").strip()
        if not app_id or not self.uk:
            self.record(
                "C16", "下载源接口 method=download", None, "需要 BD_APP_ID 与用户 uk, 未测试"
            )
            return
        params = {
            "method": "download",
            "access_token": self.token,
            "app_id": app_id,
            "user_id": self.uk,
            "path": self.sample_file,
            "check_blue": 1,
            "esl": 1,
        }
        resp = self.client.get(f"{PAN}/rest/2.0/xpan/file", params=params)
        ctype = resp.headers.get("content-type", "")
        if resp.status_code == 200 and "json" not in ctype:
            matched = resp.content == self.payload
            self.record(
                "C16a",
                "下载源接口 method=download",
                matched,
                f"HTTP 200 直接返回文件 字节={len(resp.content)} 内容一致={matched}",
            )
        else:
            try:
                detail = self._brief(resp.json())
            except ValueError:
                detail = resp.text[:120]
            self.record(
                "C16a", "下载源接口 method=download", False, f"HTTP {resp.status_code} {detail}"
            )
            return
        ranged = self.client.get(
            f"{PAN}/rest/2.0/xpan/file", params=params, headers={"Range": "bytes=0-99"}
        )
        self.record(
            "C16b",
            "method=download + Range",
            ranged.status_code == 206,
            f"HTTP {ranged.status_code} 长度={len(ranged.content)}",
        )

    def check_cleanup_dir(self) -> None:
        if not self.work_dir:
            return
        code, data = self._post(
            f"{PAN}/rest/2.0/xpan/file",
            {"method": "filemanager", "opera": "delete"},
            {"async": 0, "filelist": json.dumps([self.work_dir])},
        )
        self.record("C17", "清理测试目录", data.get("errno") == 0, self._brief(data))

    def run(self) -> None:
        start = datetime.now()
        print(f"应用目录: {self.app_dir or '(未配置 BD_APP_NAME, 路径相关项将跳过)'}")
        print("-" * 60)
        try:
            self.check_uinfo()
            self.check_quota()
            self.check_root_list()
            self.check_mkdir()  # 先建目录, 保证后续列表类接口有目标
            self.check_app_dir_list()
            self.check_listall()
            self.check_upload()
            self.check_meta()
            self.check_filemetas()
            self.check_search()
            self.check_dlink_range(self.dlink)
            self.check_download(self.dlink)
            self.check_download_api()
            self.check_rename()
            self.check_delete_file()
            self.check_rapid_upload()
            self.check_cleanup_dir()
        finally:
            self.client.close()
            write_report(self.results, self.app_dir, start)
            self._summary()

    def _summary(self) -> None:
        passed = sum(1 for r in self.results if r["status"] == "PASS")
        failed = sum(1 for r in self.results if r["status"] == "FAIL")
        skipped = sum(1 for r in self.results if r["status"] == "SKIP")
        print("-" * 60)
        print(f"PASS {passed} / FAIL {failed} / SKIP {skipped}")
        print(f"报告已写入 {REPORT_FILE.relative_to(ROOT)}")


def write_report(results: list[dict], app_dir: str, start: datetime) -> None:
    lines = [
        "# Phase 0 实测结果",
        "",
        f"> 执行时间：{start.isoformat(timespec='seconds')}",
        f"> 应用目录：`{app_dir or '未配置'}`",
        "> 本文件由 `scripts/phase0_probe.py run` 生成, 内容为真实接口返回, 不含任何密钥。",
        "",
        "| 编号 | 探测项 | 结果 | 说明 |",
        "|---|---|---|---|",
    ]
    for r in results:
        detail = r["detail"].replace("|", "\\|")
        lines.append(f"| {r['id']} | {r['title']} | {r['status']} | {detail} |")
    lines.append("")
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- 入口


def main() -> None:
    parser = argparse.ArgumentParser(description="百度网盘 Phase 0 冒烟验证")
    sub = parser.add_subparsers(dest="command", required=True)
    login = sub.add_parser("login", help="获取 access_token")
    login.add_argument("--code", action="store_true", help="改用授权码模式(oob)")
    sub.add_parser("refresh", help="刷新 access_token")
    sub.add_parser("status", help="查看本地 token 状态")
    sub.add_parser("run", help="执行全部探测项")
    args = parser.parse_args()

    load_env()
    if args.command == "login":
        cmd_login(args.code)
    elif args.command == "refresh":
        cmd_refresh()
    elif args.command == "status":
        cmd_status()
    elif args.command == "run":
        Probe().run()


if __name__ == "__main__":
    main()
