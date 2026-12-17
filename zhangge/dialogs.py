"""章阁 - 各类对话框。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .model import PLATFORM_PRESETS, today_iso
from .theme import FONT, FONT_SMALL


class BaseDialog(tk.Toplevel):
    """模态对话框基类。"""

    def __init__(self, parent, title: str, width: int = 520, height: int = 360):
        super().__init__(parent)
        self.parent = parent
        self.palette = getattr(parent, "palette", None) or {}
        self.result = None
        self.title(title)
        self.configure(bg=self.palette.get("bg", "#f2f3f5"))
        self.transient(parent)
        self.resizable(False, False)
        self.geometry(f"{width}x{height}")
        self.body = ttk.Frame(self, padding=16)
        self.body.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self._center(width, height)

    def _center(self, width: int, height: int) -> None:
        self.update_idletasks()
        try:
            px = self.parent.winfo_rootx()
            py = self.parent.winfo_rooty()
            pw = self.parent.winfo_width()
            ph = self.parent.winfo_height()
            x = px + max((pw - width) // 2, 0)
            y = py + max((ph - height) // 3, 0)
            self.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass

    def show(self):
        self.grab_set()
        self.wait_window(self)
        return self.result

    def cancel(self) -> None:
        self.result = None
        self.destroy()

    def add_buttons(self, ok_text: str = "确定", on_ok=None) -> ttk.Frame:
        bar = ttk.Frame(self.body)
        bar.pack(side="bottom", fill="x", pady=(14, 0))
        ttk.Button(bar, text="取消", command=self.cancel).pack(side="right")
        ttk.Button(bar, text=ok_text, style="Accent.TButton",
                   command=on_ok or self.default_ok).pack(side="right", padx=(0, 8))
        return bar

    def default_ok(self) -> None:
        self.destroy()


# ---------------------------------------------------------------- 发表记录


class PublishDialog(BaseDialog):
    def __init__(self, parent, record: dict | None = None):
        super().__init__(parent, "发表记录", 560, 420)
        rec = dict(record or {})
        self.vars = {}
        body = self.body

        ttk.Label(body, text="平台", style="Sub.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.platform = tk.StringVar(value=rec.get("platform") or PLATFORM_PRESETS[0])
        combo = ttk.Combobox(body, textvariable=self.platform, values=PLATFORM_PRESETS,
                             font=FONT, width=28)
        combo.grid(row=1, column=0, sticky="we", pady=(0, 10))
        ttk.Label(body, text="可直接输入自定义平台名", style="Sub.TLabel").grid(
            row=1, column=1, sticky="w", padx=(10, 0))

        ttk.Label(body, text="章节链接", style="Sub.TLabel").grid(row=2, column=0, sticky="w", pady=(0, 4))
        self.url = tk.StringVar(value=rec.get("url", ""))
        ttk.Entry(body, textvariable=self.url, font=FONT).grid(
            row=3, column=0, columnspan=2, sticky="we", pady=(0, 10), ipady=3)

        ttk.Label(body, text="发表时间（YYYY-MM-DD）", style="Sub.TLabel").grid(
            row=4, column=0, sticky="w", pady=(0, 4))
        self.date = tk.StringVar(value=rec.get("date") or today_iso())
        ttk.Entry(body, textvariable=self.date, font=FONT, width=18).grid(
            row=5, column=0, sticky="w", pady=(0, 10), ipady=3)

        self.published = tk.BooleanVar(value=bool(rec.get("published", True)))
        ttk.Checkbutton(body, text="已在本平台发表", variable=self.published).grid(
            row=5, column=1, sticky="w", padx=(10, 0))

        ttk.Label(body, text="备注", style="Sub.TLabel").grid(row=6, column=0, sticky="w", pady=(0, 4))
        self.note = tk.Text(body, height=6, font=FONT, wrap="word", relief="flat",
                            bg=self.palette.get("edit_bg"), fg=self.palette.get("fg"),
                            insertbackground=self.palette.get("caret"), padx=8, pady=6)
        self.note.grid(row=7, column=0, columnspan=2, sticky="nsew")
        self.note.insert("1.0", rec.get("note", ""))

        body.columnconfigure(0, weight=1)
        body.rowconfigure(7, weight=1)
        self.add_buttons("保存", self._ok)

    def _ok(self) -> None:
        platform = (self.platform.get() or "").strip()
        if not platform:
            messagebox.showwarning("提示", "平台不能为空", parent=self)
            return
        self.result = {
            "id": None,
            "platform": platform,
            "url": self.url.get().strip(),
            "date": self.date.get().strip(),
            "note": self.note.get("1.0", "end-1c").strip(),
            "published": bool(self.published.get()),
        }
        self.destroy()


# ---------------------------------------------------------------- 设置


class SettingsDialog(BaseDialog):
    def __init__(self, parent, settings_data: dict, lib_root: str):
        super().__init__(parent, "设置", 620, 430)
        body = self.body
        self.settings_data = settings_data
        gitee = settings_data.get("gitee", {})

        ttk.Label(body, text="库目录（存放 library.json 与插图）", style="Sub.TLabel").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        self.lib_root = tk.StringVar(value=lib_root)
        ttk.Entry(body, textvariable=self.lib_root, font=FONT).grid(
            row=1, column=0, columnspan=2, sticky="we", pady=(0, 12), ipady=3)
        ttk.Button(body, text="浏览", command=self._pick_dir).grid(
            row=1, column=2, padx=(8, 0))

        ttk.Separator(body).grid(row=2, column=0, columnspan=3, sticky="we", pady=(2, 12))

        ttk.Label(body, text="Gitee 仓库（如 https://gitee.com/用户名/仓库名.git）",
                  style="Sub.TLabel").grid(row=3, column=0, columnspan=3, sticky="w", pady=(0, 4))
        self.repo = tk.StringVar(value=gitee.get("repo", ""))
        ttk.Entry(body, textvariable=self.repo, font=FONT).grid(
            row=4, column=0, columnspan=3, sticky="we", pady=(0, 10), ipady=3)

        ttk.Label(body, text="分支", style="Sub.TLabel").grid(row=5, column=0, sticky="w", pady=(0, 4))
        self.branch = tk.StringVar(value=gitee.get("branch", "master"))
        ttk.Entry(body, textvariable=self.branch, font=FONT, width=16).grid(
            row=6, column=0, sticky="w", pady=(0, 10), ipady=3)

        ttk.Label(body, text="私人令牌", style="Sub.TLabel").grid(
            row=5, column=1, columnspan=2, sticky="w", padx=(12, 0))
        self.token = tk.StringVar(value=gitee.get("token", ""))
        self.token_entry = ttk.Entry(body, textvariable=self.token, font=FONT, show="●")
        self.token_entry.grid(row=6, column=1, columnspan=2, sticky="we", padx=(12, 0), ipady=3)

        self.show_token = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="显示令牌", variable=self.show_token,
                        command=self._toggle_token).grid(row=7, column=1, sticky="w", padx=(12, 0))

        info = ("令牌在 Gitee：头像 → 设置 → 安全设置 → 私人令牌，勾选 projects 权限。\n"
                "只保存在本机 config.json，不写进库文件，不会随库同步到仓库里。")
        ttk.Label(body, text=info, style="Sub.TLabel", justify="left").grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(10, 0))

        self.test_result = ttk.Label(body, text="", style="Sub.TLabel", justify="left", wraplength=560)
        self.test_result.grid(row=9, column=0, columnspan=3, sticky="w", pady=(8, 0))

        bar = ttk.Frame(body)
        bar.grid(row=10, column=0, columnspan=3, sticky="we", pady=(14, 0))
        ttk.Button(bar, text="测试连接", command=self._test).pack(side="left")
        ttk.Button(bar, text="确定", style="Accent.TButton", command=self._ok).pack(side="right")
        ttk.Button(bar, text="取消", command=self.cancel).pack(side="right", padx=(0, 8))

        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(9, weight=1)

    def _toggle_token(self) -> None:
        self.token_entry.configure(show="" if self.show_token.get() else "●")

    def _pick_dir(self) -> None:
        path = filedialog.askdirectory(parent=self, title="选择库目录",
                                       initialdir=self.lib_root.get() or str(Path.home()))
        if path:
            self.lib_root.set(path)

    def _test(self) -> None:
        from .sync import GiteeError, GiteeSync
        self.test_result.configure(text="正在测试…")
        self.update_idletasks()
        try:
            sync = GiteeSync(self.repo.get().strip(), self.token.get().strip(),
                             self.branch.get().strip())
            msg = sync.test_connection()
            if sync.branch:
                self.branch.set(sync.branch)
            self.test_result.configure(text=msg)
        except GiteeError as exc:
            self.test_result.configure(text=f"失败：{exc}")
        except Exception as exc:  # noqa: BLE001
            self.test_result.configure(text=f"失败：{exc}")

    def _ok(self) -> None:
        self.result = {
            "lib_root": self.lib_root.get().strip(),
            "gitee": {
                "repo": self.repo.get().strip(),
                "branch": self.branch.get().strip() or "master",
                "token": self.token.get().strip(),
            },
        }
        self.destroy()


# ---------------------------------------------------------------- 导出


class ExportDialog(BaseDialog):
    def __init__(self, parent, options: list[tuple[str, str]], default_dir: str,
                 default_name: str):
        super().__init__(parent, "导出", 560, 330)
        body = self.body
        self.options = options  # [(key, label)]

        ttk.Label(body, text="导出范围", style="Sub.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.scope = tk.StringVar(value=options[0][0])
        frame = ttk.Frame(body)
        frame.grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 12))
        for idx, (key, label) in enumerate(options):
            ttk.Radiobutton(frame, text=label, value=key, variable=self.scope).grid(
                row=idx // 3, column=idx % 3, sticky="w", padx=(0, 18), pady=3)

        ttk.Label(body, text="格式", style="Sub.TLabel").grid(row=2, column=0, sticky="w", pady=(0, 6))
        self.fmt = tk.StringVar(value="txt")
        fmt_frame = ttk.Frame(body)
        fmt_frame.grid(row=3, column=0, columnspan=2, sticky="w", pady=(0, 12))
        for key, label in (("txt", "纯文本 .txt"), ("docx", "Word .docx"), ("pdf", "PDF（含插图）")):
            ttk.Radiobutton(fmt_frame, text=label, value=key, variable=self.fmt).pack(
                side="left", padx=(0, 18))

        self.include_outline = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text="同时导出写作大纲", variable=self.include_outline).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(0, 12))

        ttk.Label(body, text="保存到", style="Sub.TLabel").grid(row=5, column=0, sticky="w", pady=(0, 4))
        self.out_dir = tk.StringVar(value=default_dir)
        ttk.Entry(body, textvariable=self.out_dir, font=FONT).grid(
            row=6, column=0, sticky="we", pady=(0, 4), ipady=3)
        ttk.Button(body, text="浏览", command=self._pick).grid(row=6, column=1, padx=(8, 0))

        self.filename = tk.StringVar(value=default_name)
        ttk.Label(body, text="文件名", style="Sub.TLabel").grid(row=7, column=0, sticky="w", pady=(8, 4))
        ttk.Entry(body, textvariable=self.filename, font=FONT).grid(
            row=8, column=0, columnspan=2, sticky="we", ipady=3)

        body.columnconfigure(0, weight=1)
        self.add_buttons("导出", self._ok)

    def _pick(self) -> None:
        path = filedialog.askdirectory(parent=self, title="选择导出目录",
                                       initialdir=self.out_dir.get())
        if path:
            self.out_dir.set(path)

    def _ok(self) -> None:
        out_dir = Path(self.out_dir.get().strip() or str(Path.home()))
        name = self.filename.get().strip()
        if not name:
            messagebox.showwarning("提示", "文件名不能为空", parent=self)
            return
        if not Path(name).suffix:
            name = f"{name}.{self.fmt.get()}"
        self.result = {
            "scope": self.scope.get(),
            "fmt": self.fmt.get(),
            "include_outline": bool(self.include_outline.get()),
            "path": str(out_dir / name),
        }
        self.destroy()


# ---------------------------------------------------------------- 图片查看


class ImageViewDialog(tk.Toplevel):
    def __init__(self, parent, image_path: Path, title: str = ""):
        super().__init__(parent)
        palette = getattr(parent, "palette", {}) or {}
        self.title(title or image_path.name)
        self.configure(bg=palette.get("bg", "#111"))
        self.transient(parent)
        try:
            from PIL import Image, ImageTk
            img = Image.open(image_path)
            max_w, max_h = 1100, 760
            scale = min(max_w / img.width, max_h / img.height, 1.0)
            if scale < 1.0:
                img = img.resize((int(img.width * scale), int(img.height * scale)),
                                 Image.LANCZOS)
            self.photo = ImageTk.PhotoImage(img)
            canvas = tk.Canvas(self, width=self.photo.width(), height=self.photo.height(),
                               highlightthickness=0, bg=palette.get("bg", "#111"))
            canvas.create_image(0, 0, anchor="nw", image=self.photo)
            canvas.pack(fill="both", expand=True)
        except Exception as exc:  # noqa: BLE001
            ttk.Label(self, text=f"无法打开图片：{exc}").pack(padx=20, pady=20)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()


# ---------------------------------------------------------------- 搜索


class SearchDialog(BaseDialog):
    def __init__(self, parent, hits: list[tuple[str, str, str]], on_pick):
        super().__init__(parent, "搜索结果", 720, 460)
        self.on_pick = on_pick
        body = self.body
        ttk.Label(body, text=f"共找到 {len(hits)} 处", style="Sub.TLabel").pack(anchor="w", pady=(0, 8))

        wrapper = ttk.Frame(body)
        wrapper.pack(fill="both", expand=True)
        cols = ("path", "snippet")
        self.tree = ttk.Treeview(wrapper, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("path", text="位置")
        self.tree.heading("snippet", text="命中片段")
        self.tree.column("path", width=230, anchor="w")
        self.tree.column("snippet", width=440, anchor="w")
        bar = ttk.Scrollbar(wrapper, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")

        for node_id, path, snippet in hits:
            self.tree.insert("", "end", iid=node_id, values=(path, snippet))
        self.tree.bind("<Double-1>", self._pick)
        self.tree.bind("<Return>", self._pick)

        bottom = ttk.Frame(body)
        bottom.pack(fill="x", pady=(10, 0))
        ttk.Button(bottom, text="关闭", command=self.cancel).pack(side="right")
        ttk.Button(bottom, text="跳转", style="Accent.TButton", command=self._pick).pack(
            side="right", padx=(0, 8))

    def _pick(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        node_id = sel[0]
        self.result = node_id
        self.destroy()
        if self.on_pick:
            self.on_pick(node_id)


# ---------------------------------------------------------------- 单行输入


class PromptDialog(BaseDialog):
    def __init__(self, parent, title: str, label: str, value: str = ""):
        super().__init__(parent, title, 460, 170)
        ttk.Label(self.body, text=label, style="Sub.TLabel").pack(anchor="w", pady=(0, 6))
        self.var = tk.StringVar(value=value)
        entry = ttk.Entry(self.body, textvariable=self.var, font=FONT)
        entry.pack(fill="x", ipady=4)
        entry.focus_set()
        entry.select_range(0, "end")
        entry.bind("<Return>", lambda _e: self._ok())
        self.add_buttons("确定", self._ok)

    def _ok(self) -> None:
        self.result = self.var.get().strip()
        self.destroy()

    def show(self):
        self.grab_set()
        self.wait_window(self)
        return self.result

# ---------------------------------------------------------------- 恢复备份


class RestoreDialog(BaseDialog):
    """恢复备份：本地备份列表 / 从文件导入 / 从 Gitee 拉取。"""

    def __init__(self, parent, library, gitee_ready: bool = False):
        super().__init__(parent, "恢复备份", 760, 520)
        self.library = library
        self.gitee_ready = gitee_ready
        body = self.body

        ttk.Label(body, text="选择要恢复的备份（覆盖当前库前会自动另存当前库）",
                  style="Sub.TLabel").pack(anchor="w", pady=(0, 8))

        wrapper = ttk.Frame(body)
        wrapper.pack(fill="both", expand=True)
        cols = ("mtime", "size", "name")
        self.tree = ttk.Treeview(wrapper, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("mtime", text="备份时间")
        self.tree.heading("size", text="大小")
        self.tree.heading("name", text="文件")
        self.tree.column("mtime", width=150, anchor="w")
        self.tree.column("size", width=80, anchor="e")
        self.tree.column("name", width=460, anchor="w")
        bar = ttk.Scrollbar(wrapper, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<Double-1>", lambda _e: self._restore())

        self.info = ttk.Label(body, text="", style="Sub.TLabel", justify="left", wraplength=700)
        self.info.pack(anchor="w", pady=(8, 0))

        bar2 = ttk.Frame(body)
        bar2.pack(fill="x", pady=(12, 0))
        ttk.Button(bar2, text="关闭", command=self.cancel).pack(side="right")
        ttk.Button(bar2, text="恢复选中", style="Accent.TButton",
                   command=self._restore).pack(side="right", padx=(0, 8))
        ttk.Button(bar2, text="从文件导入…", command=self._pick_file).pack(side="left")
        gitee_text = "从 Gitee 拉取最新备份" if gitee_ready else "从 Gitee 拉取（需先在设置里填仓库和令牌）"
        self.gitee_btn = ttk.Button(bar2, text=gitee_text, command=self._from_gitee)
        self.gitee_btn.pack(side="left", padx=(8, 0))
        if not gitee_ready:
            self.gitee_btn.state(["disabled"])

        self.refresh()

    def refresh(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        items = self.library.list_backups()
        for idx, item in enumerate(items):
            size = f"{item['size'] / 1024:.0f} KB" if item["size"] >= 1024 else f"{item['size']} B"
            self.tree.insert("", "end", iid=str(idx), values=(item["mtime"], size, item["name"]))
        self._items = items
        if items:
            self.tree.selection_set(self.tree.get_children()[0])
            self._on_select()
        else:
            self.info.configure(text="backups 目录下还没有备份。可以先点「本地备份」或「Gitee 备份」生成一份。")

    def _current(self) -> dict | None:
        sel = self.tree.selection()
        if not sel:
            return None
        try:
            return self._items[int(sel[0])]
        except (ValueError, IndexError):
            return None

    def _on_select(self, _event=None) -> None:
        item = self._current()
        if not item:
            return
        data = self.library.parse_backup(item["path"])
        if data is None:
            self.info.configure(text=f"{item['name']}：无法解析，可能不是章阁库文件")
        else:
            self.info.configure(text=f"{item['name']}：{self.library.describe(data)}")

    def _pick_file(self) -> None:
        path = filedialog.askopenfilename(
            parent=self, title="选择库备份文件",
            initialdir=str(self.library.backup_dir),
            filetypes=[("章阁库备份", "*.json"), ("所有文件", "*.*")])
        if not path:
            return
        self._restore_path(path, Path(path).name)

    def _restore(self) -> None:
        item = self._current()
        if not item:
            messagebox.showinfo("提示", "请先选中一个备份", parent=self)
            return
        self._restore_path(item["path"], item["name"])

    def _restore_path(self, path: str, name: str) -> None:
        data = self.library.parse_backup(path)
        if data is None:
            messagebox.showerror("无法恢复", "这个文件不是章阁的库备份", parent=self)
            return
        desc = self.library.describe(data)
        if not messagebox.askyesno(
                "确认恢复",
                f"将用这份备份覆盖当前库：\n\n{desc}\n\n当前库会先自动另存一份到 backups/，可再恢复回来。\n确定继续？",
                parent=self):
            return
        self.result = {"kind": "local", "path": path, "name": name}
        self.destroy()

    def _from_gitee(self) -> None:
        self.result = {"kind": "gitee"}
        self.destroy()
