"""章阁 - 数据模型与本地明文库存取。

库文件结构（library.json，UTF-8 明文）：

    {
      "app": "章阁", "version": 1,
      "book": {"title": "", "author": "", "intro": ""},
      "parts": [
        {"id": "p_xxx", "type": "part", "title": "第一部", "outline": "",
         "volumes": [
            {"id": "v_xxx", "type": "volume", "title": "第一卷", "outline": "",
             "images": [...],
             "chapters": [
                {"id": "c_xxx", "type": "chapter", "title": "第一章",
                 "content": "<p>...</p>", "outline": "", "plan_date": "",
                 "publish": [{"platform": "零重力", "url": "", "date": "",
                              "note": "", "published": true}],
                 "images": [], "word_count": 0,
                 "created_at": "", "updated_at": ""}
             ]}
         ]}
      ]
    }

插图以文件形式放在 attachments/<节点id>/ 下，库文件里只记相对路径。
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, date
from pathlib import Path
from typing import Any, Iterator

PLATFORM_PRESETS = ["零重力", "知乎", "起点中文网", "番茄小说", "晋江文学城",
                    "七猫中文网", "纵横中文网", "QQ阅读"]

STATUS_LABEL = {"writing": "写作中", "draft": "草稿", "published": "已发表"}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_iso() -> str:
    return date.today().strftime("%Y-%m-%d")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


# ---------------------------------------------------------------- 节点构造


def new_chapter(title: str = "新章节") -> dict[str, Any]:
    ts = now_iso()
    return {
        "id": new_id("c"), "type": "chapter", "title": title,
        "content": "", "outline": "", "plan_date": "", "status": "writing",
        "publish": [], "images": [],
        "word_count": 0, "created_at": ts, "updated_at": ts,
    }


def new_volume(title: str = "新卷") -> dict[str, Any]:
    return {"id": new_id("v"), "type": "volume", "title": title,
            "outline": "", "images": [], "chapters": []}


def new_part(title: str = "新部") -> dict[str, Any]:
    return {"id": new_id("p"), "type": "part", "title": title,
            "outline": "", "volumes": []}


def new_publish(platform: str = "零重力") -> dict[str, Any]:
    return {"platform": platform, "url": "", "date": today_iso(),
            "note": "", "published": True}


# ---------------------------------------------------------------- 库


class Library:
    """一个小说库：数据文件 + 插图文件夹 + 备份文件夹。"""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.path = self.root / "library.json"
        self.att_dir = self.root / "attachments"
        self.backup_dir = self.root / "backups"
        self.data: dict[str, Any] = {}

    # ------------------------------------------------------------ 基础

    def exists(self) -> bool:
        return self.path.exists()

    def ensure_dirs(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.att_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, Any]:
        self.ensure_dirs()
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    self.data = json.load(fh)
            except (json.JSONDecodeError, OSError):
                backup = self.path.with_suffix(f".broken.{int(datetime.now().timestamp())}.json")
                try:
                    shutil.copy2(self.path, backup)
                except OSError:
                    pass
                self.data = self._default()
        else:
            self.data = self._default()
        self.data.setdefault("book", {"title": "我的小说", "author": "", "intro": ""})
        self.data.setdefault("parts", [])
        return self.data

    @staticmethod
    def _default() -> dict[str, Any]:
        return {
            "app": "章阁", "version": 1, "created_at": now_iso(),
            "book": {"title": "我的小说", "author": "", "intro": ""},
            "parts": [],
            "last_node": "",
        }

    def save(self, make_backup: bool = False) -> None:
        self.ensure_dirs()
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        if make_backup:
            self.backup(daily=True)

    def backup(self, daily: bool = False, keep: int = 30) -> Path:
        """复制一份库文件到 backups/。daily=True 时同一天只留一份。"""
        self.ensure_dirs()
        base = f"library_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        target = self.backup_dir / f"{base}.json"
        idx = 1
        while target.exists():  # 同一秒内多次备份不能互相覆盖
            target = self.backup_dir / f"{base}_{idx:02d}.json"
            idx += 1
        shutil.copy2(self.path, target)
        files = sorted(self.backup_dir.glob("library_*.json"))
        if len(files) > keep:
            for old in files[: len(files) - keep]:
                try:
                    old.unlink()
                except OSError:
                    pass
        return target

    def list_backups(self) -> list[dict[str, Any]]:
        """列出 backups/ 里所有可恢复的备份，按时间倒序。"""
        self.ensure_dirs()
        items: list[dict[str, Any]] = []
        for f in self.backup_dir.glob("*.json"):
            if not f.is_file():
                continue
            try:
                st = f.stat()
            except OSError:
                continue
            items.append({
                "path": str(f),
                "name": f.name,
                "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "size": st.st_size,
            })
        items.sort(key=lambda x: x["mtime"], reverse=True)
        return items

    @staticmethod
    def parse_backup(path: str | Path) -> dict[str, Any] | None:
        """校验一个备份文件是否是可读的库，返回库数据。"""
        p = Path(path)
        try:
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        if "parts" not in data and "book" not in data:
            return None
        return data

    def describe(self, data: dict[str, Any]) -> str:
        """一句话概述备份内容，用于恢复前确认。"""
        book = data.get("book") or {}
        parts = data.get("parts") or []
        vols = sum(len(p.get("volumes") or []) for p in parts)
        chaps = 0
        words = 0
        for part in parts:
            for vol in part.get("volumes") or []:
                for chap in vol.get("chapters") or []:
                    chaps += 1
                    words += len((chap.get("content") or "").replace(" ", "").replace("\n", ""))
        title = book.get("title") or "未命名"
        return (f"《{title}》  {len(parts)} 部 / {vols} 卷 / {chaps} 章 / 约 {words} 字")

    def restore(self, src_path: str | Path) -> tuple[bool, str]:
        """用备份覆盖当前库；覆盖前先把当前库另存一份，避免误覆盖。"""
        data = self.parse_backup(src_path)
        if data is None:
            return False, "这个文件不是章阁的库备份（无法解析或缺少结构）"
        self.ensure_dirs()
        saved = ""
        if self.path.exists():
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            keep = self.backup_dir / f"library_before_restore_{stamp}.json"
            n = 1
            while keep.exists():
                keep = self.backup_dir / f"library_before_restore_{stamp}_{n:02d}.json"
                n += 1
            try:
                shutil.copy2(self.path, keep)
                saved = keep.name
            except OSError:
                pass
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)
        self.load()
        note = f"恢复完成：{self.describe(self.data)}"
        if saved:
            note += f"（覆盖前的当前库已另存为 {saved}）"
        return True, note

    def import_attachments(self, src_dir: str | Path) -> int:
        """把一份 attachments 目录并入当前库，返回复制数量。"""
        src = Path(src_dir)
        if not src.exists():
            return 0
        self.ensure_dirs()
        # 允许传 attachments 目录本身，也允许传它的上级目录，都落到库的 attachments 下
        root = src
        count = 0
        for f in root.rglob("*"):
            if not f.is_file():
                continue
            rel = f.relative_to(root)
            if rel.parts and rel.parts[0].lower() == "attachments":
                rel = Path(*rel.parts[1:])
                if not rel.parts:
                    continue
            dst = self.att_dir / rel
            if dst.exists() and dst.stat().st_size == f.stat().st_size:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(f, dst)
                count += 1
            except OSError:
                continue
        return count

    # ------------------------------------------------------------ 遍历

    def parts(self) -> list[dict[str, Any]]:
        return self.data.setdefault("parts", [])

    def iter_nodes(self) -> Iterator[dict[str, Any]]:
        for part in self.parts():
            yield part
            for vol in part.get("volumes", []):
                yield vol
                for chap in vol.get("chapters", []):
                    yield chap

    def iter_chapters(self) -> Iterator[tuple[dict, dict, dict]]:
        for part in self.parts():
            for vol in part.get("volumes", []):
                for chap in vol.get("chapters", []):
                    yield part, vol, chap

    def find(self, node_id: str) -> tuple[dict | None, dict | None, dict | None]:
        """返回 (part, volume, chapter)，找不到的位置为 None。"""
        for part in self.parts():
            if part.get("id") == node_id:
                return part, None, None
            for vol in part.get("volumes", []):
                if vol.get("id") == node_id:
                    return part, vol, None
                for chap in vol.get("chapters", []):
                    if chap.get("id") == node_id:
                        return part, vol, chap
        return None, None, None

    def node(self, node_id: str) -> dict | None:
        for part in self.parts():
            if part.get("id") == node_id:
                return part
            for vol in part.get("volumes", []):
                if vol.get("id") == node_id:
                    return vol
                for chap in vol.get("chapters", []):
                    if chap.get("id") == node_id:
                        return chap
        return None

    def parent_of(self, node_id: str) -> dict | None:
        part, vol, chap = self.find(node_id)
        if chap is not None:
            return vol
        if vol is not None:
            return part
        return None

    def children_of(self, node: dict) -> list[dict[str, Any]]:
        kind = node.get("type")
        if kind == "part":
            return node.setdefault("volumes", [])
        if kind == "volume":
            return node.setdefault("chapters", [])
        return []

    def sibling_list(self, node: dict) -> list[dict[str, Any]] | None:
        kind = node.get("type")
        if kind == "part":
            return self.parts()
        parent = self.parent_of(node.get("id", ""))
        if parent is None:
            return None
        return self.children_of(parent)

    # ------------------------------------------------------------ 增删改

    def add_part(self, title: str = "") -> dict:
        parts = self.parts()
        part = new_part(title or f"第{len(parts) + 1}部")
        parts.append(part)
        return part

    def add_volume(self, part_id: str, title: str = "") -> dict | None:
        part = self.node(part_id)
        if part is None or part.get("type") != "part":
            return None
        vols = part.setdefault("volumes", [])
        vol = new_volume(title or f"第{len(vols) + 1}卷")
        vols.append(vol)
        return vol

    def add_chapter(self, volume_id: str, title: str = "") -> dict | None:
        vol = self.node(volume_id)
        if vol is None or vol.get("type") != "volume":
            return None
        chaps = vol.setdefault("chapters", [])
        chap = new_chapter(title or f"第{len(chaps) + 1}章")
        chaps.append(chap)
        return chap

    def remove(self, node_id: str) -> bool:
        node = self.node(node_id)
        if node is None:
            return False
        container = self.sibling_list(node)
        if container is None:
            return False
        for idx, item in enumerate(container):
            if item is node:
                container.pop(idx)
                self.delete_attachment_dir(node_id)
                return True
        return False

    def move(self, node_id: str, target_id: str, position: str = "before") -> bool:
        """把节点移动到 target 的前/后（同父级），或移入 target（inside，仅部/卷）。"""
        node = self.node(node_id)
        target = self.node(target_id)
        if node is None or target is None or node is target:
            return False
        if node.get("type") == "chapter" and target.get("type") == "part":
            return False
        src = self.sibling_list(node)
        if src is None:
            return False
        # 不允许把父节点拖进自己的子孙
        if node.get("type") == "part" and target.get("type") in ("volume", "chapter"):
            return False
        if node.get("type") == "volume" and target.get("type") == "chapter":
            return False

        for idx, item in enumerate(src):
            if item is node:
                src.pop(idx)
                break

        if position == "inside" and target.get("type") in ("part", "volume"):
            dst = self.children_of(target)
            dst.append(node)
            return True

        dst = self.sibling_list(target)
        if dst is None:
            src.append(node)
            return False
        idx = next((i for i, item in enumerate(dst) if item is target), len(dst))
        if position == "after":
            idx += 1
        dst.insert(idx, node)
        return True

    # ------------------------------------------------------------ 插图

    def attachment_dir(self, node_id: str) -> Path:
        d = self.att_dir / node_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def add_image(self, node: dict, src_path: str, caption: str = "") -> dict | None:
        src = Path(src_path)
        if not src.exists():
            return None
        node_id = node.get("id", "")
        folder = self.attachment_dir(node_id)
        ext = src.suffix.lower() or ".png"
        name = f"{uuid.uuid4().hex[:8]}{ext}"
        target = folder / name
        shutil.copy2(src, target)
        rel = target.relative_to(self.root).as_posix()
        item = {"id": new_id("i"), "name": src.name, "file": rel,
                "caption": caption or src.stem, "added_at": now_iso()}
        node.setdefault("images", []).append(item)
        return item

    def image_path(self, item: dict) -> Path:
        return self.root / item.get("file", "")

    def remove_image(self, node: dict, image_id: str) -> bool:
        images = node.get("images", [])
        for idx, item in enumerate(images):
            if item.get("id") == image_id:
                try:
                    self.image_path(item).unlink()
                except OSError:
                    pass
                images.pop(idx)
                return True
        return False

    def delete_attachment_dir(self, node_id: str) -> None:
        folder = self.att_dir / node_id
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)

    # ------------------------------------------------------------ 状态与统计

    @staticmethod
    def chapter_published(chap: dict) -> bool:
        return any(p.get("published") for p in chap.get("publish", []))

    @staticmethod
    def chapter_platforms(chap: dict) -> str:
        return "、".join(p.get("platform", "") for p in chap.get("publish", [])
                        if p.get("published"))

    def stats(self) -> dict[str, Any]:
        from . import rich

        parts = len(self.parts())
        volumes = 0
        chapters = 0
        published = 0
        words = 0
        for part in self.parts():
            volumes += len(part.get("volumes", []))
            for vol in part.get("volumes", []):
                for chap in vol.get("chapters", []):
                    chapters += 1
                    count = int(chap.get("word_count") or 0)
                    if not count and chap.get("content"):
                        count = rich.count_words(chap["content"])[0]
                    words += count
                    if self.chapter_published(chap):
                        published += 1
        return {"parts": parts, "volumes": volumes, "chapters": chapters,
                "published": published, "words": words,
                "unpublished": chapters - published}


# ---------------------------------------------------------------- 设置


class Settings:
    """配置（与库分开存放，避免把令牌写进要开源/同步的库里）。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.data: dict[str, Any] = {}

    def load(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    self.data = json.load(fh)
            except (json.JSONDecodeError, OSError):
                self.data = {}
        self.data.setdefault("theme", "light")
        self.data.setdefault("library_root", str(Path.home() / "Documents" / "章阁"))
        self.data.setdefault("window", {"width": 1280, "height": 820})
        self.data.setdefault("gitee", {"repo": "", "branch": "master",
                                       "token": "", "author_email": "",
                                       "enabled": False})
        self.data.setdefault("last_open", "")
        return self.data

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=2)
        except OSError:
            # 配置写不进去（例如程序放在只读目录）时不影响使用
            pass

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        self.data[key] = value

    @property
    def gitee(self) -> dict[str, Any]:
        return self.data.setdefault("gitee", {})
