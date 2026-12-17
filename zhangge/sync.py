"""章阁 - 备份到 Gitee（走 Gitee OpenAPI v5，不需要本机装 git）。

推送内容：库文件 + 插图。令牌只存在本机配置文件，不进库文件。

容错要点：
- 自动探测仓库默认分支，分支写错时自动纠正，不再一备份就失败；
- 明确区分「令牌无效 / 无写权限 / 分支不存在 / 内容未变化」；
- 支持从远程拉回库文件与插图，用于恢复。
"""

from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Callable

API_BASE = "https://gitee.com/api/v5"
TIMEOUT = 30
MAX_FILE_SIZE = 20 * 1024 * 1024  # Gitee contents 接口单文件上限按 20MB 保守处理


class GiteeError(RuntimeError):
    pass


def parse_repo(url: str) -> tuple[str, str]:
    """从多种写法里解析出 (owner, repo)。

    支持：
        https://gitee.com/owner/repo.git
        https://gitee.com/owner/repo
        git@gitee.com:owner/repo.git
        owner/repo
    """
    url = (url or "").strip()
    if not url:
        raise GiteeError("仓库地址为空")
    m = re.search(r"gitee\.com[:/]+([^/]+)/([^/\s]+?)(?:\.git)?/?$", url)
    if m:
        return m.group(1), m.group(2)
    m = re.fullmatch(r"([^/\s]+)/([^/\s]+?)(?:\.git)?", url)
    if m:
        return m.group(1), m.group(2)
    raise GiteeError(f"无法识别的仓库地址：{url}")


def _blob_sha(raw: bytes) -> str:
    """按 git blob 规则算 sha1，用来和远程文件的 sha 比较，内容没变就跳过上传。"""
    import hashlib

    h = hashlib.sha1()
    h.update(b"blob %d\0" % len(raw))
    h.update(raw)
    return h.hexdigest()


def _api_message(resp) -> str:
    """尽量从 Gitee 的错误响应里挖出人话。"""
    try:
        data = resp.json()
    except ValueError:
        return (resp.text or "").strip()[:300]
    if isinstance(data, dict):
        for key in ("message", "error", "error_description", "errmsg"):
            val = data.get(key)
            if val:
                return str(val)[:300]
    return str(data)[:300]


class GiteeSync:
    def __init__(self, repo: str, token: str, branch: str = "") -> None:
        self.repo_url = repo
        self.owner, self.repo = parse_repo(repo)
        self.token = (token or "").strip()
        self.branch = (branch or "").strip()
        self.branch_fixed = False  # 是否在本轮自动修正过分支

    # ------------------------------------------------------------ 基础

    def _url(self, path: str = "") -> str:
        base = f"{API_BASE}/repos/{self.owner}/{self.repo}"
        path = path.lstrip("/")
        return f"{base}/contents/{path}" if path else base

    def _check_token(self) -> None:
        if not self.token:
            raise GiteeError("未填写 Gitee 私人令牌")

    def _get(self, url: str, params: dict | None = None):
        import requests
        p = {"access_token": self.token}
        if params:
            p.update(params)
        try:
            return requests.get(url, params=p, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise GiteeError(f"网络请求失败（可能是网络/代理问题）：{exc}") from exc

    # ------------------------------------------------------------ 探测

    def probe(self) -> dict:
        """探测仓库、默认分支、分支是否存在、是否有写权限。"""
        self._check_token()
        resp = self._get(self._url())
        if resp.status_code == 401:
            raise GiteeError("令牌无效或已过期，请重新生成")
        if resp.status_code == 404:
            raise GiteeError("仓库不存在，或该令牌无权访问（私人仓库必须用仓库所属账号的令牌）")
        if resp.status_code != 200:
            raise GiteeError(f"读取仓库信息失败（{resp.status_code}）：{_api_message(resp)}")
        data = resp.json() or {}
        default_branch = (data.get("default_branch") or "").strip()
        perm = data.get("permission") or {}
        push_perm = perm.get("push") if isinstance(perm, dict) and perm else None
        branches: list[str] = []
        bresp = self._get(f"{API_BASE}/repos/{self.owner}/{self.repo}/branches",
                          {"per_page": 100})
        if bresp.status_code == 200:
            try:
                branches = [b.get("name", "") for b in bresp.json() or [] if b.get("name")]
            except ValueError:
                branches = []
        branch = self.branch or default_branch or "master"
        exists = None
        if branches:
            exists = branch in branches
        elif default_branch:
            exists = branch == default_branch
        if exists is False and default_branch:
            self.branch = default_branch
            self.branch_fixed = True
            branch = default_branch
            exists = True
        elif exists is None:
            self.branch = branch
        else:
            self.branch = branch
        return {
            "full_name": data.get("full_name") or f"{self.owner}/{self.repo}",
            "default_branch": default_branch or branch,
            "branch": self.branch,
            "branches": branches,
            "branch_exists": exists,
            "push_permission": push_perm,
            "private": bool(data.get("private")),
        }

    def test_connection(self) -> str:
        info = self.probe()
        lines = [f"连接成功：{info['full_name']}"]
        lines.append(f"默认分支：{info['default_branch']}")
        if info.get("branches"):
            preview = "、".join(info["branches"][:6])
            more = "" if len(info["branches"]) <= 6 else f" 等 {len(info['branches'])} 个"
            lines.append(f"可见分支：{preview}{more}")
        if self.branch_fixed:
            lines.append(f"你填的分支不存在，已自动改用默认分支：{self.branch}")
        if info.get("push_permission") is True:
            lines.append("写权限：有，可以备份")
        elif info.get("push_permission") is False:
            lines.append("写权限：无 —— 令牌缺少 projects 权限，或该账号不是仓库成员")
        else:
            lines.append("写权限：无法从接口判断，备份时会实际校验")
        return "\n".join(lines)

    # ------------------------------------------------------------ 单文件

    def _get_sha(self, path: str) -> str | None:
        resp = self._get(self._url(path), {"ref": self.branch} if self.branch else None)
        if resp.status_code == 200:
            try:
                data = resp.json()
            except ValueError:
                return None
            if isinstance(data, list):
                return None
            return data.get("sha")
        if resp.status_code in (400, 404):
            return None
        if resp.status_code == 401:
            raise GiteeError("令牌无效或已过期")
        if resp.status_code == 403:
            raise GiteeError("令牌权限不足（需要在生成令牌时勾选 projects 权限）")
        return None

    def upload_file(self, local_path: Path, remote_path: str, message: str = "") -> str:
        import requests
        self._check_token()
        size = local_path.stat().st_size
        if size > MAX_FILE_SIZE:
            raise GiteeError(f"{local_path.name} 超过 20MB，暂不支持通过接口上传")
        raw = local_path.read_bytes()
        content = base64.b64encode(raw).decode("ascii")
        sha = self._get_sha(remote_path)
        if sha and sha == _blob_sha(raw):
            return "unchanged"
        payload = {
            "access_token": self.token,
            "content": content,
            "message": message or f"zhangge backup {remote_path}",
            "branch": self.branch,
        }
        try:
            if sha:
                payload["sha"] = sha
                resp = requests.put(self._url(remote_path), data=payload, timeout=TIMEOUT)
            else:
                # 文件不存在：用 POST 新建。空仓库（一次提交都没有）也必须走 POST，
                # Gitee 此时不接受 PUT，会返回 400 sha is missing。
                resp = requests.post(self._url(remote_path), data=payload, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise GiteeError(f"上传 {remote_path} 失败（网络）：{exc}") from exc

        if resp.status_code in (200, 201):
            return "updated" if sha else "created"

        # POST 失败多半是「远程其实已存在该文件」，取回 sha 后用 PUT 覆盖一次
        if not sha:
            retry_sha = self._get_sha(remote_path)
            if retry_sha:
                payload["sha"] = retry_sha
                try:
                    resp2 = requests.put(self._url(remote_path), data=payload, timeout=TIMEOUT)
                except requests.RequestException as exc:
                    raise GiteeError(f"上传 {remote_path} 失败（网络）：{exc}") from exc
                if resp2.status_code in (200, 201):
                    return "updated"
                resp = resp2

        detail = _api_message(resp)
        low = detail.lower()
        if resp.status_code == 400 and ("nothing to update" in low or "内容未改变" in detail):
            return "unchanged"
        if resp.status_code == 401:
            raise GiteeError("上传失败：令牌无效或已过期（401）")
        if resp.status_code == 403:
            raise GiteeError("上传失败：令牌没有写权限（403）。请到 Gitee 重新生成令牌并勾选 projects 权限")
        if resp.status_code == 404:
            raise GiteeError(f"上传失败：分支 {self.branch} 或仓库不存在（404 {detail}）")
        raise GiteeError(f"上传 {remote_path} 失败（{resp.status_code}）：{detail}")

    # ------------------------------------------------------------ 整库

    def collect_files(self, book_root: Path) -> list[tuple[Path, str]]:
        root = Path(book_root)
        items: list[tuple[Path, str]] = []
        lib_file = root / "library.json"
        if lib_file.exists():
            items.append((lib_file, "library.json"))
        att = root / "attachments"
        if att.exists():
            for f in sorted(att.rglob("*")):
                if f.is_file() and f.name != ".keep":
                    items.append((f, f.relative_to(root).as_posix()))
        return items

    def push(self, book_root: Path,
             progress: Callable[[str, int, int], None] | None = None) -> dict:
        info = self.probe()
        files = self.collect_files(book_root)
        if not files:
            raise GiteeError("本地库里没有可备份的文件")
        created = updated = unchanged = 0
        errors: list[str] = []
        total = len(files)
        for idx, (local, remote) in enumerate(files, start=1):
            if progress:
                progress(remote, idx, total)
            try:
                result = self.upload_file(local, remote, message=f"章阁备份：{remote}")
            except GiteeError as exc:
                errors.append(str(exc))
                continue
            if result == "created":
                created += 1
            elif result == "unchanged":
                unchanged += 1
            else:
                updated += 1
        return {"total": total, "created": created, "updated": updated,
                "unchanged": unchanged, "errors": errors,
                "repo": info["full_name"], "branch": self.branch,
                "branch_fixed": self.branch_fixed}

    # ------------------------------------------------------------ 拉回

    def _download(self, remote_path: str, target: Path) -> bool:
        resp = self._get(self._url(remote_path), {"ref": self.branch} if self.branch else None)
        if resp.status_code == 404:
            return False
        if resp.status_code != 200:
            raise GiteeError(f"下载 {remote_path} 失败（{resp.status_code}）：{_api_message(resp)}")
        data = resp.json()
        if isinstance(data, list):
            return False
        raw = data.get("content") or ""
        try:
            blob = base64.b64decode(raw)
        except Exception as exc:  # noqa: BLE001
            raise GiteeError(f"解码 {remote_path} 失败：{exc}") from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        return True

    def list_remote_attachments(self) -> list[str]:
        """递归列出远程 attachments 目录下的所有文件（含子目录）。"""
        found: list[str] = []

        def walk(path: str, depth: int = 0) -> None:
            if depth > 6:
                return
            resp = self._get(self._url(path), {"ref": self.branch} if self.branch else None)
            if resp.status_code != 200:
                return
            try:
                data = resp.json()
            except ValueError:
                return
            if not isinstance(data, list):
                return
            for item in data:
                item_path = item.get("path") or ""
                if not item_path:
                    continue
                if item.get("type") == "dir":
                    walk(item_path, depth + 1)
                elif item.get("type") == "file":
                    found.append(item_path)

        walk("attachments")
        return found

    def pull(self, target_dir: Path,
             progress: Callable[[str, int, int], None] | None = None) -> dict:
        """把远程库文件与插图下载到 target_dir，返回下载统计。"""
        info = self.probe()
        target = Path(target_dir)
        target.mkdir(parents=True, exist_ok=True)
        got = self._download("library.json", target / "library.json")
        if not got:
            raise GiteeError(f"远程仓库分支 {self.branch} 里没有 library.json，可能还没备份过")
        names = self.list_remote_attachments()
        total = len(names) + 1
        if progress:
            progress("library.json", 1, total)
        saved = 0
        for idx, path in enumerate(names, start=2):
            if progress:
                progress(path, idx, total)
            try:
                if self._download(path, target / path):
                    saved += 1
            except GiteeError:
                continue
        return {"repo": info["full_name"], "branch": self.branch,
                "library": str(target / "library.json"), "attachments": saved}
