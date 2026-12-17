"""章阁 - 主界面。

左侧：部-卷-章 结构树（可拖动排序、右键菜单）。
右侧：正文 / 大纲 / 发表 / 插图 / 全书 五个标签页。
"""

from __future__ import annotations

import os
import shutil
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import export as exporter
from . import rich, theme
from .dialogs import (ExportDialog, ImageViewDialog, PromptDialog, PublishDialog,
                      RestoreDialog, SearchDialog, SettingsDialog)
from .model import Library, STATUS_LABEL, Settings, now_iso
from .theme import FONT, THEMES, style_text

STATUS_ICON = {"writing": "✎", "draft": "◦", "published": "✔"}
KIND_LABEL = {"part": "部", "volume": "卷", "chapter": "章"}


def run(base: Path) -> None:
    app = App(Path(base))
    app.mainloop()


class App(tk.Tk):
    def __init__(self, base: Path) -> None:
        super().__init__()
        self.base = Path(base)
        self.settings = Settings(self.base / "config.json")
        self.settings.load()
        if not self.settings.path.exists():
            # 首次启动就把配置落盘，方便用户知道设置存放在哪
            try:
                self.settings.save()
            except OSError:
                pass
        self.palette = THEMES.get(self.settings.get("theme", "light"), theme.LIGHT)

        lib_root = self.settings.get("library_root") or str(Path.home() / "Documents" / "章阁")
        self.lib = Library(lib_root)
        self.lib.load()

        self._loading = False
        self._refreshing = False
        self._dirty = False
        self._tree_built = False
        self._autosave_job = None
        self._words_job = None
        self._drag_item: str | None = None
        self._drag_active = False
        self._drag_press_y = 0
        self.current_id = ""
        self._loaded_id = ""

        self.title("章阁 - 本地小说结构管理")
        self.minsize(1040, 660)
        geo = self.settings.get("window", {}) or {}
        width = int(geo.get("width") or 1320)
        height = int(geo.get("height") or 880)
        self.geometry(f"{width}x{height}")
        try:
            self.state("zoomed")
        except tk.TclError:
            pass

        theme.apply(self, self.palette)
        self._build_ui()
        self._bootstrap_library()
        self._refresh_book_fields()
        self._refresh_tree(None)

        parts = self.lib.parts()
        if parts:
            self._select_node(parts[0]["id"])
        else:
            self._clear_editor()
        self._update_status()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ 界面搭建

    def _build_ui(self) -> None:
        self._build_menu()
        self._build_toolbar()

        paned = ttk.Panedwindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        left = ttk.Frame(paned, style="Panel.TFrame", padding=(0, 0, 0, 0))
        right = ttk.Frame(paned, style="Panel.TFrame")
        paned.add(left, weight=1)
        paned.add(right, weight=4)

        self._build_left(left)
        self._build_right(right)
        self._build_statusbar()

    def _build_menu(self) -> None:
        menubar = tk.Menu(self)

        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="保存", accelerator="Ctrl+S", command=lambda: self.save_now())
        file_menu.add_command(label="导出…", accelerator="Ctrl+E", command=self.do_export)
        file_menu.add_separator()
        file_menu.add_command(label="本地备份", command=self.backup_local)
        file_menu.add_command(label="备份到 Gitee", command=self.backup_gitee)
        file_menu.add_command(label="恢复备份…", accelerator="Ctrl+R",
                              command=self.restore_backup)
        file_menu.add_separator()
        file_menu.add_command(label="设置…", command=self.open_settings)
        file_menu.add_command(label="退出", command=self.on_close)
        menubar.add_cascade(label="文件", menu=file_menu)

        struct_menu = tk.Menu(menubar, tearoff=0)
        struct_menu.add_command(label="新建部", command=self.add_part)
        struct_menu.add_command(label="新建卷", command=self.add_volume)
        struct_menu.add_command(label="新建章", command=self.add_chapter)
        struct_menu.add_separator()
        struct_menu.add_command(label="重命名", accelerator="F2", command=self.rename_node)
        struct_menu.add_command(label="上移", command=lambda: self.move_node(-1))
        struct_menu.add_command(label="下移", command=lambda: self.move_node(1))
        struct_menu.add_command(label="删除", accelerator="Delete", command=self.delete_node)
        menubar.add_cascade(label="结构", menu=struct_menu)

        fmt_menu = tk.Menu(menubar, tearoff=0)
        fmt_menu.add_command(label="加粗", accelerator="Ctrl+B", command=lambda: self._toggle_tag("b"))
        fmt_menu.add_command(label="斜体", accelerator="Ctrl+I", command=lambda: self._toggle_tag("i"))
        fmt_menu.add_command(label="小标题", accelerator="Ctrl+H", command=lambda: self._toggle_tag("h"))
        menubar.add_cascade(label="格式", menu=fmt_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        view_menu.add_command(label="切换深色/浅色", command=self.toggle_theme)
        view_menu.add_command(label="查找…", accelerator="Ctrl+F", command=self.do_search)
        menubar.add_cascade(label="视图", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="关于章阁", command=self._about)
        menubar.add_cascade(label="帮助", menu=help_menu)

        self.configure(menu=menubar)
        self.bind("<Control-s>", lambda _e: self.save_now())
        self.bind("<Control-f>", lambda _e: self.do_search())
        self.bind("<Control-e>", lambda _e: self.do_export())
        self.bind("<Control-r>", lambda _e: self.restore_backup())
        self.bind("<Control-b>", lambda _e: self._toggle_tag("b"))
        self.bind("<Control-i>", lambda _e: self._toggle_tag("i"))
        self.bind("<Control-h>", lambda _e: self._toggle_tag("h"))

    def _build_toolbar(self) -> None:
        bar = ttk.Frame(self, style="Toolbar.TFrame", padding=(8, 6))
        bar.pack(fill="x")

        ttk.Label(bar, text="章阁", style="Title.TLabel").pack(side="left", padx=(2, 14))
        ttk.Button(bar, text="新建部", style="Flat.TButton", command=self.add_part).pack(side="left")
        ttk.Button(bar, text="新建卷", style="Flat.TButton", command=self.add_volume).pack(side="left")
        ttk.Button(bar, text="新建章", style="Flat.TButton", command=self.add_chapter).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="上移", style="Flat.TButton", command=lambda: self.move_node(-1)).pack(side="left")
        ttk.Button(bar, text="下移", style="Flat.TButton", command=lambda: self.move_node(1)).pack(side="left")
        ttk.Button(bar, text="重命名", style="Flat.TButton", command=self.rename_node).pack(side="left")
        ttk.Button(bar, text="删除", style="Flat.TButton", command=self.delete_node).pack(side="left")
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=10)
        ttk.Button(bar, text="导出", style="Flat.TButton", command=self.do_export).pack(side="left")
        ttk.Button(bar, text="查找", style="Flat.TButton", command=self.do_search).pack(side="left")

        ttk.Button(bar, text="设置", style="Flat.TButton", command=self.open_settings).pack(side="right")
        ttk.Button(bar, text="恢复备份", style="Flat.TButton", command=self.restore_backup).pack(side="right")
        ttk.Button(bar, text="Gitee 备份", style="Flat.TButton", command=self.backup_gitee).pack(side="right")
        ttk.Button(bar, text="本地备份", style="Flat.TButton", command=self.backup_local).pack(side="right")
        ttk.Button(bar, text="主题", style="Flat.TButton", command=self.toggle_theme).pack(side="right")
        ttk.Button(bar, text="保存", style="Flat.TButton", command=lambda: self.save_now()).pack(side="right")

    def _build_left(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent, style="Panel.TFrame", padding=(10, 8, 10, 4))
        head.pack(fill="x")
        ttk.Label(head, text="目录", style="Head.TLabel").pack(side="left")
        ttk.Label(head, text="拖动可排序", style="PanelSub.TLabel").pack(side="right")

        wrap = ttk.Frame(parent, style="Panel.TFrame")
        wrap.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(wrap, show="tree", selectmode="browse")
        bar = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        self.tree.bind("<ButtonPress-1>", self._on_drag_press)
        self.tree.bind("<B1-Motion>", self._on_drag_motion)
        self.tree.bind("<ButtonRelease-1>", self._on_drag_release)
        self.tree.bind("<Button-3>", self._on_tree_menu)
        self.tree.bind("<F2>", lambda _e: self.rename_node())
        self.tree.bind("<Delete>", lambda _e: self.delete_node())

        self.tree_menu = tk.Menu(self, tearoff=0)
        self.tree_menu.add_command(label="新建部", command=self.add_part)
        self.tree_menu.add_command(label="新建卷", command=self.add_volume)
        self.tree_menu.add_command(label="新建章", command=self.add_chapter)
        self.tree_menu.add_separator()
        self.tree_menu.add_command(label="重命名", command=self.rename_node)
        self.tree_menu.add_command(label="上移", command=lambda: self.move_node(-1))
        self.tree_menu.add_command(label="下移", command=lambda: self.move_node(1))
        self.tree_menu.add_separator()
        self.tree_menu.add_command(label="删除", command=self.delete_node)

    def _build_right(self, parent: ttk.Frame) -> None:
        head = ttk.Frame(parent, style="Panel.TFrame", padding=(14, 10, 14, 4))
        head.pack(fill="x")
        ttk.Label(head, text="标题", style="PanelSub.TLabel").pack(side="left", padx=(0, 8))
        self.title_var = tk.StringVar()
        self.title_entry = ttk.Entry(head, textvariable=self.title_var, font=FONT)
        self.title_entry.pack(side="left", fill="x", expand=True, ipady=2)
        self.title_var.trace_add("write", lambda *_: None if self._loading else self._mark_dirty())

        fmt = ttk.Frame(parent, style="Panel.TFrame", padding=(14, 4, 14, 4))
        fmt.pack(fill="x")
        ttk.Button(fmt, text="B 加粗", style="Flat.TButton",
                   command=lambda: self._toggle_tag("b")).pack(side="left")
        ttk.Button(fmt, text="I 斜体", style="Flat.TButton",
                   command=lambda: self._toggle_tag("i")).pack(side="left")
        ttk.Button(fmt, text="H 小标题", style="Flat.TButton",
                   command=lambda: self._toggle_tag("h")).pack(side="left")
        ttk.Label(fmt, text="选中文字后点击；粘贴正文用 Ctrl+V", style="PanelSub.TLabel").pack(
            side="left", padx=(12, 0))
        self.words_label = ttk.Label(fmt, text="", style="PanelSub.TLabel")
        self.words_label.pack(side="right")

        self.nb = ttk.Notebook(parent)
        self.nb.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self._build_edit_tab()
        self._build_outline_tab()
        self._build_publish_tab()
        self._build_images_tab()
        self._build_book_tab()

    def _build_edit_tab(self) -> None:
        self.tab_edit = ttk.Frame(self.nb, style="Panel.TFrame")
        self.nb.add(self.tab_edit, text="正文")
        wrap = ttk.Frame(self.tab_edit, style="Panel.TFrame")
        wrap.pack(fill="both", expand=True)
        self.text = tk.Text(wrap, undo=True, maxundo=200, wrap="word", borderwidth=0,
                            relief="flat", padx=18, pady=14)
        bar = ttk.Scrollbar(wrap, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        self.text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        style_text(self.text, self.palette)
        self.text.bind("<<Modified>>", self._on_text_modified)
        self.text.bind("<KeyRelease>", lambda _e: self._schedule_words())
        self.text.bind("<<Paste>>", lambda _e: self.after(50, self._after_paste))

    def _build_outline_tab(self) -> None:
        self.tab_outline = ttk.Frame(self.nb, style="Panel.TFrame")
        self.nb.add(self.tab_outline, text="大纲")
        wrap = ttk.Frame(self.tab_outline, style="Panel.TFrame")
        wrap.pack(fill="both", expand=True)
        self.outline_text = tk.Text(wrap, undo=True, wrap="word", borderwidth=0, relief="flat",
                                    padx=18, pady=14)
        bar = ttk.Scrollbar(wrap, orient="vertical", command=self.outline_text.yview)
        self.outline_text.configure(yscrollcommand=bar.set)
        self.outline_text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        style_text(self.outline_text, self.palette, size=11, spacing=6)
        self.outline_text.bind("<<Modified>>", self._on_outline_modified)
        hint = ttk.Label(self.tab_outline,
                         text="部大纲写整体构思；卷、章也各有大纲，可随手补。",
                         style="PanelSub.TLabel", padding=(6, 4))
        hint.pack(fill="x")

    def _build_publish_tab(self) -> None:
        self.tab_publish = ttk.Frame(self.nb, style="Panel.TFrame", padding=12)
        self.nb.add(self.tab_publish, text="发表")

        top = ttk.Frame(self.tab_publish, style="Panel.TFrame")
        top.pack(fill="x", pady=(0, 10))
        ttk.Label(top, text="计划发表（YYYY-MM-DD）", style="PanelSub.TLabel").pack(side="left")
        self.plan_var = tk.StringVar()
        self.plan_var.trace_add("write", lambda *_: None if self._loading else self._mark_dirty())
        ttk.Entry(top, textvariable=self.plan_var, font=FONT, width=16).pack(side="left", padx=(8, 18), ipady=3)
        ttk.Label(top, text="写作状态", style="PanelSub.TLabel").pack(side="left")
        self.status_var = tk.StringVar(value=STATUS_LABEL["writing"])
        self.status_var.trace_add("write", lambda *_: None if self._loading else self._mark_dirty())
        ttk.Combobox(top, textvariable=self.status_var, state="readonly", font=FONT, width=10,
                     values=[STATUS_LABEL[k] for k in STATUS_LABEL]).pack(side="left", padx=(8, 0))

        cols = ("platform", "date", "pub", "url", "note")
        wrap = ttk.Frame(self.tab_publish, style="Panel.TFrame")
        wrap.pack(fill="both", expand=True)
        self.publish_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for key, text, width in (("platform", "平台", 110), ("date", "发表时间", 110),
                                 ("pub", "状态", 70), ("url", "链接", 260), ("note", "备注", 240)):
            self.publish_tree.heading(key, text=text)
            self.publish_tree.column(key, width=width, anchor="w")
        bar = ttk.Scrollbar(wrap, orient="vertical", command=self.publish_tree.yview)
        self.publish_tree.configure(yscrollcommand=bar.set)
        self.publish_tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.publish_tree.bind("<Double-1>", lambda _e: self.edit_publish())

        bottom = ttk.Frame(self.tab_publish, style="Panel.TFrame")
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="添加平台记录", command=self.add_publish).pack(side="left")
        ttk.Button(bottom, text="编辑", command=self.edit_publish).pack(side="left", padx=(8, 0))
        ttk.Button(bottom, text="删除", command=self.remove_publish).pack(side="left", padx=(8, 0))
        ttk.Label(bottom, text="一章可发多个平台，每个平台单独记链接、时间和备注",
                  style="PanelSub.TLabel").pack(side="left", padx=(14, 0))

    def _build_images_tab(self) -> None:
        self.tab_images = ttk.Frame(self.nb, style="Panel.TFrame", padding=12)
        self.nb.add(self.tab_images, text="插图")

        self.images_hint = ttk.Label(self.tab_images, text="", style="PanelSub.TLabel")
        self.images_hint.pack(anchor="w", pady=(0, 8))

        cols = ("name", "caption", "added")
        wrap = ttk.Frame(self.tab_images, style="Panel.TFrame")
        wrap.pack(fill="both", expand=True)
        self.image_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for key, text, width in (("name", "文件", 240), ("caption", "说明", 240), ("added", "加入时间", 150)):
            self.image_tree.heading(key, text=text)
            self.image_tree.column(key, width=width, anchor="w")
        bar = ttk.Scrollbar(wrap, orient="vertical", command=self.image_tree.yview)
        self.image_tree.configure(yscrollcommand=bar.set)
        self.image_tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.image_tree.bind("<Double-1>", lambda _e: self.view_image())

        bottom = ttk.Frame(self.tab_images, style="Panel.TFrame")
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="添加插图", command=self.add_image).pack(side="left")
        ttk.Button(bottom, text="查看", command=self.view_image).pack(side="left", padx=(8, 0))
        ttk.Button(bottom, text="删除", command=self.remove_image).pack(side="left", padx=(8, 0))
        ttk.Label(bottom, text="图片会复制进库的 attachments 目录，导出 PDF 时一并带上",
                  style="PanelSub.TLabel").pack(side="left", padx=(14, 0))

    def _build_book_tab(self) -> None:
        self.tab_book = ttk.Frame(self.nb, style="Panel.TFrame", padding=16)
        self.nb.add(self.tab_book, text="全书")

        body = ttk.Frame(self.tab_book, style="Panel.TFrame")
        body.pack(fill="both", expand=True)

        ttk.Label(body, text="书名", style="PanelSub.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.book_title_var = tk.StringVar()
        self.book_title_var.trace_add("write", lambda *_: None if self._loading else self._mark_dirty())
        ttk.Entry(body, textvariable=self.book_title_var, font=FONT).grid(
            row=1, column=0, sticky="we", pady=(0, 12), ipady=3)

        ttk.Label(body, text="作者", style="PanelSub.TLabel").grid(row=0, column=1, sticky="w",
                                                                 padx=(16, 0), pady=(0, 4))
        self.book_author_var = tk.StringVar()
        self.book_author_var.trace_add("write", lambda *_: None if self._loading else self._mark_dirty())
        ttk.Entry(body, textvariable=self.book_author_var, font=FONT).grid(
            row=1, column=1, sticky="we", padx=(16, 0), pady=(0, 12), ipady=3)

        ttk.Label(body, text="简介 / 设定", style="PanelSub.TLabel").grid(row=2, column=0, columnspan=2,
                                                                     sticky="w", pady=(0, 4))
        self.book_intro = tk.Text(body, height=8, wrap="word", borderwidth=0, relief="flat",
                                  padx=12, pady=10)
        self.book_intro.grid(row=3, column=0, columnspan=2, sticky="nsew")
        style_text(self.book_intro, self.palette, size=10, spacing=6)
        self.book_intro.bind("<<Modified>>", self._on_intro_modified)

        self.book_stats = ttk.Label(body, text="", style="PanelSub.TLabel", justify="left")
        self.book_stats.grid(row=4, column=0, columnspan=2, sticky="w", pady=(14, 6))

        path_row = ttk.Frame(body, style="Panel.TFrame")
        path_row.grid(row=5, column=0, columnspan=2, sticky="we")
        ttk.Label(path_row, text="库目录：", style="PanelSub.TLabel").pack(side="left")
        self.book_path = ttk.Label(path_row, text="", style="PanelSub.TLabel")
        self.book_path.pack(side="left")

        bar = ttk.Frame(body, style="Panel.TFrame")
        bar.grid(row=6, column=0, columnspan=2, sticky="w", pady=(12, 0))
        ttk.Button(bar, text="保存全书信息", command=lambda: self.save_now()).pack(side="left")
        ttk.Button(bar, text="更换库目录…", command=self.open_settings).pack(side="left", padx=(8, 0))
        ttk.Button(bar, text="打开库文件夹", command=lambda: self._open_folder(self.lib.root)).pack(
            side="left", padx=(8, 0))

        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(3, weight=1)

    def _build_statusbar(self) -> None:
        bar = ttk.Frame(self, style="Status.TFrame", padding=(10, 4))
        bar.pack(fill="x", side="bottom")
        self._save_label = ttk.Label(bar, text="已保存", style="Sub.TLabel")
        self._save_label.pack(side="right")
        self._status_var = tk.StringVar(value="")
        ttk.Label(bar, textvariable=self._status_var, style="Sub.TLabel").pack(side="left")

    # ------------------------------------------------------------ 首次建库

    def _bootstrap_library(self) -> None:
        if self.lib.parts():
            return
        part = self.lib.add_part("第一部")
        vol = self.lib.add_volume(part["id"], "第一卷")
        if vol is not None:
            self.lib.add_chapter(vol["id"], "第一章")
        self.lib.save()

    # ------------------------------------------------------------ 结构树

    def _item_tags(self, iid: str) -> list[str]:
        tags = self.tree.item(iid, "tags")
        if isinstance(tags, str):
            tags = tuple(tags.split()) if tags.strip() else ()
        return [t for t in tags if t]

    def _clear_drop_marks(self) -> None:
        for iid in self.tree.tag_has("drop"):
            try:
                self.tree.item(iid, tags=[t for t in self._item_tags(iid) if t != "drop"])
            except tk.TclError:
                pass

    def _insert_part(self, part: dict, expanded: set[str], force_open: bool = False) -> None:
        pid = part.get("id") or ""
        if not pid:
            return
        self.tree.insert("", "end", iid=pid, text=f"◆ {part.get('title', '')}",
                         tags=("part",), open=force_open or pid in expanded)
        for vol in part.get("volumes", []):
            vid = vol.get("id") or ""
            if not vid:
                continue
            self.tree.insert(pid, "end", iid=vid, text=f"◇ {vol.get('title', '')}",
                             tags=("volume",), open=force_open or vid in expanded)
            for idx, chap in enumerate(vol.get("chapters", []), start=1):
                cid = chap.get("id") or ""
                if not cid:
                    continue
                published = self.lib.chapter_published(chap)
                status = "published" if published else (chap.get("status") or "writing")
                icon = STATUS_ICON.get(status, "✎")
                plan = (chap.get("plan_date") or "").strip()
                extra = f"  〔计划 {plan}〕" if plan and not published else ""
                self.tree.insert(vid, "end", iid=cid,
                                 text=f"  {icon} {idx:02d} {chap.get('title', '')}{extra}",
                                 tags=("chapter", status))

    def _refresh_tree(self, select_id: str | None = None) -> None:
        expanded: set[str] = set()
        if self._tree_built:
            def walk(parent: str) -> None:
                for iid in self.tree.get_children(parent):
                    if self.tree.item(iid, "open"):
                        expanded.add(iid)
                    walk(iid)
            walk("")

        self._refreshing = True
        try:
            self.tree.delete(*self.tree.get_children(""))
            force_open = not self._tree_built
            for part in self.lib.parts():
                self._insert_part(part, expanded, force_open)
            self._tree_built = True
            target = select_id or self.current_id
            if target and self.tree.exists(target):
                self.tree.selection_set(target)
                self.tree.see(target)
        finally:
            self._refreshing = False

    def _select_node(self, node_id: str) -> None:
        if not node_id:
            return
        parent = self.lib.parent_of(node_id)
        while parent is not None:
            try:
                self.tree.item(parent["id"], open=True)
            except tk.TclError:
                pass
            parent = self.lib.parent_of(parent["id"])
        if node_id != self._loaded_id:
            self._commit_current()
        if self.tree.exists(node_id):
            self.tree.selection_set(node_id)
            self.tree.see(node_id)
        self._load_node(node_id)

    def _on_tree_select(self, _event=None) -> None:
        if self._refreshing:
            return
        sel = self.tree.selection()
        if not sel:
            return
        node_id = sel[0]
        if node_id == self.current_id:
            return
        self._commit_current()
        self._load_node(node_id)

    def _on_tree_menu(self, event) -> None:
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
        try:
            self.tree_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.tree_menu.grab_release()

    # ------------------------------------------------------------ 拖动排序

    def _on_drag_press(self, event) -> None:
        self._drag_item = self.tree.identify_row(event.y) or None
        self._drag_press_y = event.y
        self._drag_active = False

    def _on_drag_motion(self, event) -> None:
        if not self._drag_item:
            return
        if not self._drag_active and abs(event.y - self._drag_press_y) < 6:
            return
        self._drag_active = True
        self._clear_drop_marks()
        target = self.tree.identify_row(event.y)
        if target and target != self._drag_item:
            try:
                self.tree.item(target, tags=self._item_tags(target) + ["drop"])
            except tk.TclError:
                pass

    def _on_drag_release(self, event) -> None:
        item, active = self._drag_item, self._drag_active
        self._drag_item = None
        self._drag_active = False
        self._clear_drop_marks()
        if not active or not item:
            return
        target = self.tree.identify_row(event.y)
        if not target or target == item:
            return
        plan = self._drop_plan(item, target, event.y)
        if plan is None:
            return
        dest, position = plan
        self._commit_current()
        if self.lib.move(item, dest, position):
            self.lib.save()
            self._refresh_tree(self.current_id or item)
            self._status_var.set("已调整顺序")

    def _row_ratio(self, iid: str, y_root: int) -> float:
        try:
            bbox = self.tree.bbox(iid)
        except tk.TclError:
            return 0.5
        if not bbox:
            return 0.5
        _x, y, _w, h = bbox
        rel = (y_root - self.tree.winfo_rooty() - y) / max(h, 1)
        return min(max(rel, 0.0), 1.0)

    def _drop_plan(self, item: str, target: str, y_root: int) -> tuple[str, str] | None:
        src = self.lib.node(item)
        dst = self.lib.node(target)
        if src is None or dst is None:
            return None
        s, t = src.get("type"), dst.get("type")
        ratio = self._row_ratio(target, y_root)
        if s == "part" and t == "part":
            return (target, "before" if ratio < 0.5 else "after")
        if s == "volume":
            if t == "part":
                return (target, "inside")
            if t == "volume":
                return (target, "before" if ratio < 0.5 else "after")
            vol = self.lib.parent_of(target)
            if vol is not None and vol.get("id") != item:
                return (vol["id"], "inside")
            return None
        if s == "chapter":
            if t == "chapter":
                return (target, "before" if ratio < 0.5 else "after")
            if t == "volume":
                return (target, "inside")
            return None
        return None

    # ------------------------------------------------------------ 载入 / 提交

    def _show_tab(self, tab, show: bool) -> None:
        try:
            self.nb.tab(tab, state="normal" if show else "hidden")
        except tk.TclError:
            try:
                self.nb.tab(tab, state="normal" if show else "disabled")
            except tk.TclError:
                pass

    def _ensure_visible_tab(self) -> None:
        try:
            cur = self.nb.select()
            if cur and self.nb.tab(cur, "state") == "hidden":
                self.nb.select(self.tab_outline)
        except tk.TclError:
            pass

    def _load_node(self, node_id: str) -> None:
        node = self.lib.node(node_id)
        if node is None:
            return
        kind = node.get("type", "chapter")
        self._loading = True
        try:
            self.current_id = node_id
            self._loaded_id = node_id
            self.title_var.set(node.get("title", ""))
            is_chapter = kind == "chapter"
            self._show_tab(self.tab_edit, is_chapter)
            self._show_tab(self.tab_publish, is_chapter)
            self._show_tab(self.tab_images, kind in ("volume", "chapter"))
            self._ensure_visible_tab()

            if is_chapter:
                rich.to_text_widget(self.text, node.get("content", ""))
                self.plan_var.set(node.get("plan_date", "") or "")
                self.status_var.set(STATUS_LABEL.get(node.get("status") or "writing",
                                                     STATUS_LABEL["writing"]))
            else:
                self.text.delete("1.0", "end")
                self.plan_var.set("")
                self.status_var.set(STATUS_LABEL["writing"])

            label = KIND_LABEL.get(kind, "章")
            self.nb.tab(self.tab_outline, text=f"大纲·本{label}")
            rich.to_text_widget(self.outline_text, node.get("outline", ""))
            self.outline_text.edit_modified(False)

            self._refresh_publish(node)
            self._refresh_images(node)
            self.images_hint.configure(text=f"当前：{node.get('title', '')}")
            self._update_words()
        finally:
            self._loading = False

    def _clear_editor(self) -> None:
        self._loading = True
        try:
            self.current_id = ""
            self._loaded_id = ""
            self.title_var.set("")
            self.text.delete("1.0", "end")
            self.outline_text.delete("1.0", "end")
            self.plan_var.set("")
            self.status_var.set(STATUS_LABEL["writing"])
            self._show_tab(self.tab_edit, False)
            self._show_tab(self.tab_publish, False)
            if hasattr(self, "publish_tree"):
                self.publish_tree.delete(*self.publish_tree.get_children(""))
            if hasattr(self, "image_tree"):
                self.image_tree.delete(*self.image_tree.get_children(""))
            self.words_label.configure(text="")
        finally:
            self._loading = False

    def _commit_current(self) -> None:
        if self._loading or not self.current_id:
            return
        if self._loaded_id != self.current_id:
            return
        node = self.lib.node(self.current_id)
        if node is None:
            return
        kind = node.get("type")
        if kind == "chapter":
            node["content"] = rich.from_text_widget(self.text)
            chars, _han = rich.count_words(node["content"])
            node["word_count"] = chars
            node["status"] = self._status_key(self.status_var.get())
            node["plan_date"] = self.plan_var.get().strip()
        title = self.title_var.get().strip()
        if title:
            node["title"] = title
        node["outline"] = rich.from_text_widget(self.outline_text)
        node["updated_at"] = now_iso()

    @staticmethod
    def _status_key(label: str) -> str:
        for key, value in STATUS_LABEL.items():
            if value == label:
                return key
        return "writing"

    # ------------------------------------------------------------ 文本事件

    def _on_text_modified(self, _event=None) -> None:
        if self.text.edit_modified():
            self.text.edit_modified(False)
            if not self._loading:
                self._schedule_words()
                self._mark_dirty()

    def _on_outline_modified(self, _event=None) -> None:
        if self.outline_text.edit_modified():
            self.outline_text.edit_modified(False)
            if not self._loading:
                self._mark_dirty()

    def _on_intro_modified(self, _event=None) -> None:
        if self.book_intro.edit_modified():
            self.book_intro.edit_modified(False)
            if not self._loading:
                self._mark_dirty()

    def _after_paste(self) -> None:
        self._schedule_words()
        self._mark_dirty()

    def _toggle_tag(self, tag: str) -> None:
        node = self.lib.node(self.current_id) if self.current_id else None
        if node is None or node.get("type") != "chapter":
            return
        if tag == "h":
            start = self.text.index("insert linestart")
            end = self.text.index("insert lineend")
            if start == end:
                return
            if "h" in self.text.tag_names(start):
                self.text.tag_remove("h", start, end)
            else:
                self.text.tag_add("h", start, end)
        else:
            try:
                start = self.text.index("sel.first")
                end = self.text.index("sel.last")
            except tk.TclError:
                return
            if tag in self.text.tag_names(start):
                self.text.tag_remove(tag, start, end)
            else:
                self.text.tag_add(tag, start, end)
        self.text.focus_set()
        self._mark_dirty()

    # ------------------------------------------------------------ 字数 / 状态

    def _schedule_words(self) -> None:
        if self._words_job:
            try:
                self.after_cancel(self._words_job)
            except tk.TclError:
                pass
        self._words_job = self.after(350, self._update_words)

    def _update_words(self) -> None:
        self._words_job = None
        node = self.lib.node(self.current_id) if self.current_id else None
        if node is None or node.get("type") != "chapter":
            self.words_label.configure(text="")
            return
        chars, han = rich.count_words(rich.from_text_widget(self.text))
        total = self.lib.stats()["words"] - int(node.get("word_count") or 0) + chars
        self.words_label.configure(text=f"本章 {chars:,} 字（汉字 {han:,}）｜全书 {total:,} 字")

    def _update_status(self) -> None:
        stats = self.lib.stats()
        self._status_var.set(
            f"{stats['parts']} 部 ｜ {stats['volumes']} 卷 ｜ {stats['chapters']} 章 ｜ "
            f"已发表 {stats['published']} 章 ｜ 库：{self.lib.root}")
        self._refresh_book_tab()

    # ------------------------------------------------------------ 保存

    def _mark_dirty(self) -> None:
        self._dirty = True
        self._save_label.configure(text="未保存")
        if self._autosave_job:
            try:
                self.after_cancel(self._autosave_job)
            except tk.TclError:
                pass
        self._autosave_job = self.after(1800, self._do_autosave)

    def _do_autosave(self) -> None:
        self._autosave_job = None
        if self._dirty:
            self.save_now(quiet=True)

    def save_now(self, quiet: bool = False) -> None:
        self._commit_current()
        try:
            self.lib.save()
        except OSError as exc:
            self._save_label.configure(text="保存失败")
            if not quiet:
                messagebox.showerror("保存失败", str(exc), parent=self)
            return
        self._dirty = False
        if self._autosave_job:
            try:
                self.after_cancel(self._autosave_job)
            except tk.TclError:
                pass
            self._autosave_job = None
        self._save_label.configure(text="已保存")
        self._update_status()
        if not quiet:
            self._status_var.set(f"已保存到 {self.lib.path}")

    # ------------------------------------------------------------ 结构操作

    def _current(self) -> dict | None:
        return self.lib.node(self.current_id) if self.current_id else None

    def add_part(self) -> None:
        self._commit_current()
        part = self.lib.add_part("")
        self.lib.save()
        self._refresh_tree(part["id"])
        self._select_node(part["id"])

    def add_volume(self) -> None:
        self._commit_current()
        part, vol, _chap = self.lib.find(self.current_id) if self.current_id else (None, None, None)
        if part is None:
            parts = self.lib.parts()
            if not parts:
                part = self.lib.add_part("")
            else:
                part = parts[-1]
        new = self.lib.add_volume(part["id"], "")
        if new is None:
            messagebox.showwarning("提示", "没有可用的部，请先新建部", parent=self)
            return
        self.lib.save()
        self._refresh_tree(new["id"])
        self._select_node(new["id"])

    def add_chapter(self) -> None:
        self._commit_current()
        part, vol, _chap = self.lib.find(self.current_id) if self.current_id else (None, None, None)
        if vol is None and part is not None:
            vols = part.get("volumes", [])
            if vols:
                vol = vols[-1]
            else:
                vol = self.lib.add_volume(part["id"], "")
        if vol is None:
            parts = self.lib.parts()
            if not parts:
                part = self.lib.add_part("")
                vol = self.lib.add_volume(part["id"], "")
            else:
                vols = parts[-1].get("volumes", [])
                vol = vols[-1] if vols else self.lib.add_volume(parts[-1]["id"], "")
        if vol is None:
            messagebox.showwarning("提示", "没有可用的卷，请先新建卷", parent=self)
            return
        new = self.lib.add_chapter(vol["id"], "")
        if new is None:
            return
        self.lib.save()
        self._refresh_tree(new["id"])
        self._select_node(new["id"])
        self.text.focus_set()

    def rename_node(self) -> None:
        node = self._current()
        if node is None:
            return
        label = KIND_LABEL.get(node.get("type"), "节点")
        title = PromptDialog(self, "重命名", f"{label}标题", node.get("title", "")).show()
        if not title:
            return
        node["title"] = title
        node["updated_at"] = now_iso()
        self.title_var.set(title)
        self._mark_dirty()
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_tree(node["id"])
        self._load_node(node["id"])

    def delete_node(self) -> None:
        node = self._current()
        if node is None:
            return
        kind = node.get("type")
        label = KIND_LABEL.get(kind, "节点")
        if kind == "part":
            tip = f"删除「{node.get('title', '')}」会同时删除它下面的所有卷和章。"
        elif kind == "volume":
            tip = f"删除「{node.get('title', '')}」会同时删除它下面的所有章。"
        else:
            tip = f"删除「{node.get('title', '')}」这一章的正文、大纲、发表记录和插图。"
        if not messagebox.askyesno("确认删除", tip + "\n\n确定删除吗？", parent=self):
            return
        node_id = node["id"]
        parent = self.lib.parent_of(node_id)
        self.current_id = ""
        if not self.lib.remove(node_id):
            messagebox.showerror("删除失败", "没有找到该节点", parent=self)
            return
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_tree(parent["id"] if parent else None)
        target = parent["id"] if parent else ""
        if not target:
            parts = self.lib.parts()
            target = parts[0]["id"] if parts else ""
        if target:
            self._select_node(target)
        else:
            self._clear_editor()
        self._update_status()

    def move_node(self, delta: int) -> None:
        node = self._current()
        if node is None:
            return
        siblings = self.lib.sibling_list(node)
        if not siblings:
            return
        idx = next((i for i, item in enumerate(siblings) if item is node), -1)
        if idx < 0:
            return
        new_idx = idx + delta
        if new_idx < 0 or new_idx >= len(siblings):
            return
        self._commit_current()
        siblings.pop(idx)
        siblings.insert(new_idx, node)
        self.lib.save()
        self._refresh_tree(node["id"])

    # ------------------------------------------------------------ 发表记录

    def _refresh_publish(self, node: dict | None) -> None:
        if not hasattr(self, "publish_tree"):
            return
        self.publish_tree.delete(*self.publish_tree.get_children(""))
        if node is None or node.get("type") != "chapter":
            return
        for idx, rec in enumerate(node.get("publish", [])):
            self.publish_tree.insert(
                "", "end", iid=str(idx),
                values=(rec.get("platform", ""), rec.get("date", ""),
                        "已发表" if rec.get("published") else "未发表",
                        rec.get("url", ""), rec.get("note", "")))

    def _selected_publish(self) -> tuple[dict, int] | None:
        node = self._current()
        if node is None or node.get("type") != "chapter":
            return None
        sel = self.publish_tree.selection()
        if not sel:
            return None
        try:
            idx = int(sel[0])
        except ValueError:
            return None
        records = node.get("publish", [])
        if idx < 0 or idx >= len(records):
            return None
        return records[idx], idx

    def add_publish(self) -> None:
        node = self._current()
        if node is None or node.get("type") != "chapter":
            return
        rec = PublishDialog(self).show()
        if not rec:
            return
        rec.pop("id", None)
        node.setdefault("publish", []).append(rec)
        self._mark_dirty()
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_publish(node)
        self._refresh_tree(node["id"])
        self._update_status()

    def edit_publish(self) -> None:
        picked = self._selected_publish()
        if picked is None:
            return
        record, idx = picked
        rec = PublishDialog(self, record).show()
        if not rec:
            return
        rec.pop("id", None)
        node = self._current()
        node["publish"][idx] = rec
        self._mark_dirty()
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_publish(node)
        self._refresh_tree(node["id"])
        self._update_status()

    def remove_publish(self) -> None:
        picked = self._selected_publish()
        if picked is None:
            return
        _record, idx = picked
        node = self._current()
        if not messagebox.askyesno("删除记录", "确定删除这条发表记录吗？", parent=self):
            return
        node.get("publish", []).pop(idx)
        self._mark_dirty()
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_publish(node)
        self._refresh_tree(node["id"])
        self._update_status()

    # ------------------------------------------------------------ 插图

    def _refresh_images(self, node: dict | None) -> None:
        if not hasattr(self, "image_tree"):
            return
        self.image_tree.delete(*self.image_tree.get_children(""))
        if node is None:
            return
        for item in node.get("images", []):
            path = self.lib.image_path(item)
            mark = "" if path.exists() else "（文件缺失）"
            try:
                self.image_tree.insert("", "end", iid=item.get("id", ""),
                                       values=(item.get("name", "") + mark,
                                               item.get("caption", ""), item.get("added_at", "")))
            except tk.TclError:
                continue

    def add_image(self) -> None:
        node = self._current()
        if node is None:
            return
        files = filedialog.askopenfilenames(
            parent=self, title="选择插图",
            filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), ("全部文件", "*.*")])
        if not files:
            return
        added = 0
        for path in files:
            if self.lib.add_image(node, path):
                added += 1
        if added:
            self._mark_dirty()
            self.lib.save()
            self._dirty = False
            self._save_label.configure(text="已保存")
            self._refresh_images(node)

    def _selected_image(self) -> tuple[dict, dict] | None:
        node = self._current()
        if node is None:
            return None
        sel = self.image_tree.selection()
        if not sel:
            return None
        for item in node.get("images", []):
            if item.get("id") == sel[0]:
                return node, item
        return None

    def view_image(self) -> None:
        picked = self._selected_image()
        if picked is None:
            return
        _node, item = picked
        path = self.lib.image_path(item)
        if not path.exists():
            messagebox.showwarning("提示", "图片文件不在库里了", parent=self)
            return
        ImageViewDialog(self, path, item.get("caption") or item.get("name", ""))

    def remove_image(self) -> None:
        picked = self._selected_image()
        if picked is None:
            return
        node, item = picked
        if not messagebox.askyesno("删除插图", f"删除插图「{item.get('name', '')}」？", parent=self):
            return
        self.lib.remove_image(node, item.get("id", ""))
        self._mark_dirty()
        self.lib.save()
        self._dirty = False
        self._save_label.configure(text="已保存")
        self._refresh_images(node)

    # ------------------------------------------------------------ 全书

    def _refresh_book_fields(self) -> None:
        book = self.lib.data.setdefault("book", {})
        self._loading = True
        try:
            self.book_title_var.set(book.get("title", ""))
            self.book_author_var.set(book.get("author", ""))
            self.book_intro.delete("1.0", "end")
            self.book_intro.insert("1.0", book.get("intro", ""))
            self.book_intro.edit_modified(False)
        finally:
            self._loading = False

    def _refresh_book_tab(self) -> None:
        if not hasattr(self, "book_stats"):
            return
        book = self.lib.data.setdefault("book", {})
        book["title"] = self.book_title_var.get().strip() or book.get("title", "")
        book["author"] = self.book_author_var.get().strip()
        book["intro"] = self.book_intro.get("1.0", "end-1c")
        stats = self.lib.stats()
        self.book_stats.configure(
            text=(f"结构：{stats['parts']} 部 ｜ {stats['volumes']} 卷 ｜ {stats['chapters']} 章\n"
                  f"发表：已发 {stats['published']} 章 ｜ 未发 {stats['unpublished']} 章\n"
                  f"字数：全书 {stats['words']:,} 字"))
        self.book_path.configure(text=str(self.lib.root))

    # ------------------------------------------------------------ 查找

    def do_search(self) -> None:
        self._commit_current()
        keyword = PromptDialog(self, "查找", "关键词（正文、大纲、标题都会找）", "").show()
        if not keyword:
            return
        needle = keyword.lower()
        hits: list[tuple[str, str, str]] = []
        seen: set[str] = set()
        for part in self.lib.parts():
            self._collect_hit(part, part.get("title", ""), needle, hits, seen)
            for vol in part.get("volumes", []):
                vol_path = f"{part.get('title', '')} / {vol.get('title', '')}"
                self._collect_hit(vol, vol_path, needle, hits, seen)
                for chap in vol.get("chapters", []):
                    chap_path = f"{vol_path} / {chap.get('title', '')}"
                    self._collect_hit(chap, chap_path, needle, hits, seen)
        if not hits:
            messagebox.showinfo("查找", f"没有找到「{keyword}」", parent=self)
            return
        SearchDialog(self, hits, self._goto_node).show()

    def _collect_hit(self, node: dict, path: str, needle: str,
                     hits: list, seen: set) -> None:
        node_id = node.get("id") or ""
        if not node_id or node_id in seen:
            return
        candidates = [node.get("title", ""), rich.plain_text(node.get("outline", ""), False),
                      rich.plain_text(node.get("content", ""), False)]
        for text in candidates:
            if text and needle in text.lower():
                snippet = self._snippet(text, needle)
                hits.append((node_id, path, snippet))
                seen.add(node_id)
                return

    @staticmethod
    def _snippet(text: str, needle: str, width: int = 50) -> str:
        flat = " ".join(text.split())
        low = flat.lower()
        idx = low.find(needle)
        if idx < 0:
            return flat[: width * 2]
        start = max(idx - width, 0)
        end = min(idx + len(needle) + width, len(flat))
        head = "…" if start > 0 else ""
        tail = "…" if end < len(flat) else ""
        return f"{head}{flat[start:end]}{tail}"

    def _goto_node(self, node_id: str) -> None:
        self._commit_current()
        self._select_node(node_id)

    # ------------------------------------------------------------ 导出

    def do_export(self) -> None:
        self._commit_current()
        node = self._current()
        kind = node.get("type") if node else ""
        part, vol, chap = self.lib.find(self.current_id) if self.current_id else (None, None, None)
        scope_ids = {"part": part["id"] if part else "",
                     "volume": vol["id"] if vol else "",
                     "chapter": chap["id"] if chap else ""}

        if kind == "chapter":
            options: list[tuple[str, str]] = [("chapter", "本章"), ("volume", "本卷"),
                                              ("part", "本部"), ("book", "全书")]
        elif kind == "volume":
            options = [("volume", "本卷"), ("part", "本部"), ("book", "全书")]
        elif kind == "part":
            options = [("part", "本部"), ("book", "全书")]
        else:
            options = [("book", "全书")]

        out_dir = str(self.settings.get("export_dir") or (Path.home() / "Documents"))
        default_name = exporter.default_filename(
            self.lib, options[0][0], scope_ids.get(options[0][0], ""), "txt")
        opt = ExportDialog(self, options, out_dir, default_name).show()
        if not opt:
            return
        scope = opt["scope"]
        scope_id = scope_ids.get(scope, "")
        if scope != "book" and not scope_id:
            messagebox.showwarning("提示", "当前选中的位置不支持这个范围，请重新选择", parent=self)
            return
        try:
            path = exporter.do_export(self.lib, scope, scope_id, opt["fmt"], opt["path"],
                                      opt["include_outline"])
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        self.settings.set("export_dir", str(Path(opt["path"]).parent))
        self.settings.save()
        if messagebox.askyesno("导出完成", f"已导出：\n{path}\n\n要打开所在文件夹吗？", parent=self):
            self._open_folder(Path(path).parent)

    def _open_folder(self, path: Path) -> None:
        try:
            os.startfile(str(path))  # noqa: S606
        except OSError as exc:
            messagebox.showinfo("提示", f"无法打开文件夹：{exc}", parent=self)

    # ------------------------------------------------------------ 备份

    def backup_local(self) -> None:
        self.save_now(quiet=True)
        try:
            target = self.lib.backup()
        except OSError as exc:
            messagebox.showerror("备份失败", str(exc), parent=self)
            return
        messagebox.showinfo("备份完成", f"已备份到：\n{target}", parent=self)

    def backup_gitee(self) -> None:
        gitee = self.settings.gitee
        repo = (gitee.get("repo") or "").strip()
        token = (gitee.get("token") or "").strip()
        if not repo or not token:
            missing = "仓库地址" if not repo else "私人令牌"
            if messagebox.askyesno("Gitee 备份", f"还没填 Gitee {missing}，现在去设置里填吗？",
                                   parent=self):
                self.open_settings()
            return
        self.save_now(quiet=True)
        self._save_label.configure(text="正在备份到 Gitee…")

        branch = (gitee.get("branch") or "").strip()
        root = self.lib.root

        def work() -> None:
            from .sync import GiteeSync
            try:
                sync = GiteeSync(repo, token, branch)

                def progress(name: str, idx: int, total: int) -> None:
                    self.after(0, lambda: self._save_label.configure(
                        text=f"备份中 {idx}/{total}：{name}"))

                result = sync.push(root, progress)
                result["_branch"] = sync.branch
            except Exception as exc:  # noqa: BLE001
                detail = str(exc)
                self.after(0, lambda: self._gitee_done(None, detail))
                return
            self.after(0, lambda: self._gitee_done(result, ""))

        threading.Thread(target=work, daemon=True).start()

    def _gitee_done(self, result, error: str) -> None:
        if error:
            self._save_label.configure(text="Gitee 备份失败")
            hint = ""
            if "403" in error or "权限" in error:
                hint = ("\n\n检查两项：\n"
                        "1. 令牌是否勾选了 projects 权限（Gitee：设置 → 私人令牌 → 重新生成）；\n"
                        "2. 令牌所属账号是否是仓库成员。")
            elif "分支" in error or "404" in error:
                hint = "\n\n请在设置里点「测试连接」，会自动识别正确分支。"
            messagebox.showerror("Gitee 备份失败", error + hint, parent=self)
            return
        self._save_label.configure(text="已保存")
        branch = result.get("_branch") or ""
        if branch and branch != (self.settings.gitee.get("branch") or ""):
            gitee = self.settings.gitee
            gitee["branch"] = branch
            self.settings.set("gitee", gitee)
            self.settings.save()
        msg = (f"仓库：{result['repo']}（分支 {branch}）\n"
               f"文件 {result['total']} 个：新增 {result['created']}，更新 {result['updated']}，"
               f"无变化 {result.get('unchanged', 0)}")
        if result.get("branch_fixed"):
            msg += f"\n\n原分支不存在，已自动改用 {branch} 并记住这个设置。"
        if result.get("errors"):
            msg += "\n\n失败 %d 个：\n%s" % (len(result["errors"]),
                                            "\n".join(result["errors"][:5]))
            messagebox.showwarning("Gitee 备份部分失败", msg, parent=self)
            return
        messagebox.showinfo("Gitee 备份完成", msg, parent=self)

    # ------------------------------------------------------------ 恢复备份

    def restore_backup(self) -> None:
        self._commit_current()
        self.save_now(quiet=True)
        gitee = self.settings.gitee
        ready = bool((gitee.get("repo") or "").strip() and (gitee.get("token") or "").strip())
        choice = RestoreDialog(self, self.lib, gitee_ready=ready).show()
        if not choice:
            return
        if choice.get("kind") == "gitee":
            self._restore_from_gitee()
        elif choice.get("kind") == "local":
            self._apply_restore(choice["path"], None, choice.get("name", ""))

    def _apply_restore(self, path, att_dir, source_name: str = "") -> None:
        ok, msg = self.lib.restore(path)
        if not ok:
            messagebox.showerror("恢复失败", msg, parent=self)
            return
        copied = 0
        if att_dir:
            copied = self.lib.import_attachments(att_dir)
        self.current_id = ""
        self._tree_built = False
        self._clear_editor()
        self._refresh_book_fields()
        self._refresh_tree(None)
        parts = self.lib.parts()
        if parts:
            self._select_node(parts[0]["id"])
        self._update_status()
        tail = f"\n插图补回 {copied} 个。" if att_dir else ""
        messagebox.showinfo("恢复完成", msg + tail, parent=self)
        self._status_var.set(f"已从备份恢复：{source_name or Path(path).name}")

    def _restore_from_gitee(self) -> None:
        gitee = self.settings.gitee
        repo = (gitee.get("repo") or "").strip()
        token = (gitee.get("token") or "").strip()
        branch = (gitee.get("branch") or "").strip()
        if not repo or not token:
            messagebox.showwarning("无法拉取", "请先在设置里填 Gitee 仓库和令牌", parent=self)
            return
        self._save_label.configure(text="正在从 Gitee 拉取备份…")
        cache_dir = self.lib.backup_dir / "remote_latest"

        def work() -> None:
            from .sync import GiteeSync
            try:
                sync = GiteeSync(repo, token, branch)

                def progress(name: str, idx: int, total: int) -> None:
                    self.after(0, lambda: self._save_label.configure(
                        text=f"拉取中 {idx}/{total}：{name}"))

                info = sync.pull(cache_dir, progress)
            except Exception as exc:  # noqa: BLE001
                detail = str(exc)
                self.after(0, lambda: self._gitee_pull_failed(detail))
                return
            self.after(0, lambda: self._confirm_gitee_restore(info))

        threading.Thread(target=work, daemon=True).start()

    def _gitee_pull_failed(self, error: str) -> None:
        self._save_label.configure(text="已保存")
        messagebox.showerror("从 Gitee 拉取失败", error, parent=self)

    def _confirm_gitee_restore(self, info: dict) -> None:
        self._save_label.configure(text="已保存")
        lib_file = Path(info["library"])
        data = self.lib.parse_backup(lib_file)
        if data is None:
            messagebox.showerror("恢复失败", "远程的 library.json 无法解析", parent=self)
            return
        desc = self.lib.describe(data)
        if not messagebox.askyesno(
                "确认恢复",
                f"远程备份（{info['repo']} / 分支 {info['branch']}）：\n\n{desc}\n"
                f"插图 {info['attachments']} 个\n\n将覆盖当前库，覆盖前会先把当前库另存一份。继续？",
                parent=self):
            return
        att_dir = lib_file.parent / "attachments"
        self._apply_restore(lib_file, att_dir if att_dir.exists() else None,
                            "Gitee 远程备份")

    # ------------------------------------------------------------ 设置

    def open_settings(self) -> None:
        self._commit_current()
        result = SettingsDialog(self, self.settings.data, str(self.lib.root)).show()
        if not result:
            return
        gitee = self.settings.data.setdefault("gitee", {})
        gitee.update({k: v for k, v in result["gitee"].items() if v is not None})
        self.settings.set("gitee", gitee)

        new_root_text = (result.get("lib_root") or "").strip()
        if not new_root_text:
            self.settings.save()
            return
        new_root = Path(new_root_text).expanduser()
        try:
            same = new_root.resolve() == Path(self.lib.root).resolve()
        except OSError:
            same = False

        if same:
            self.settings.set("library_root", str(new_root))
            self.settings.save()
            self._status_var.set(f"已保存到 {self.settings.path}")
            return

        self.lib.save()
        has_lib = (new_root / "library.json").exists()
        if not has_lib and self.lib.path.exists():
            if messagebox.askyesno(
                    "更换库目录",
                    f"新目录里还没有库：\n{new_root}\n\n要把当前库复制过去吗？\n"
                    "（选“否”则在新目录里新建一个空库）", parent=self):
                try:
                    new_root.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(self.lib.path, new_root / "library.json")
                    if self.lib.att_dir.exists():
                        shutil.copytree(self.lib.att_dir, new_root / "attachments",
                                        dirs_exist_ok=True)
                except OSError as exc:
                    messagebox.showerror("复制失败", str(exc), parent=self)
                    return

        self.lib = Library(new_root)
        self.lib.load()
        self._bootstrap_library()
        self.current_id = ""
        self._tree_built = False
        self.settings.set("library_root", str(new_root))
        self.settings.save()
        self._refresh_book_fields()
        self._refresh_tree(None)
        parts = self.lib.parts()
        if parts:
            self._select_node(parts[0]["id"])
        else:
            self._clear_editor()
        self._update_status()

    # ------------------------------------------------------------ 主题

    def toggle_theme(self) -> None:
        name = "dark" if self.palette.get("name") != "dark" else "light"
        self.palette = THEMES[name]
        self.settings.set("theme", name)
        self.settings.save()
        self._apply_theme()

    def _apply_theme(self) -> None:
        theme.apply(self, self.palette)
        style_text(self.text, self.palette)
        style_text(self.outline_text, self.palette, size=11, spacing=6)
        style_text(self.book_intro, self.palette, size=10, spacing=6)
        self._style_tree()

    def _style_tree(self) -> None:
        p = self.palette
        self.tree.tag_configure("part", foreground=p["fg"])
        self.tree.tag_configure("volume", foreground=p["fg"])
        self.tree.tag_configure("chapter", foreground=p["sub"])
        self.tree.tag_configure("writing", foreground=p["fg"])
        self.tree.tag_configure("draft", foreground=p["sub"])
        self.tree.tag_configure("published", foreground=p["tag_pub"])
        self.tree.tag_configure("drop", background=p["tree_sel"])

    # ------------------------------------------------------------ 其他

    def _about(self) -> None:
        messagebox.showinfo(
            "关于章阁",
            "章阁 1.0.0\n\n本地小说结构管理：部 - 卷 - 章、大纲、正文、发表记录、插图、导出与备份。\n"
            f"库目录：{self.lib.root}\n配置文件：{self.settings.path}", parent=self)

    def on_close(self) -> None:
        try:
            self._commit_current()
            self.lib.save()
        except OSError:
            pass
        try:
            self.settings.set("window", {"width": self.winfo_width(),
                                         "height": self.winfo_height()})
            self.settings.save()
        except OSError:
            pass
        self.destroy()
