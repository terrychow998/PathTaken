"""章阁安装程序源码。

用 PyInstaller 打包成单文件 exe，把 章阁.exe 作为 payload 数据一起塞进去：

    pyinstaller --onefile --windowed --icon assets\\zhangge.ico ^
        --add-data "dist\\章阁.exe;payload" ^
        --add-data "assets\\zhangge.ico;assets" installer.py

安装位置默认 %LOCALAPPDATA%\\Programs\\章阁，会写注册表卸载项、创建桌面和开始菜单快捷方式。
运行 `章阁安装程序.exe --uninstall` 或再次运行安装程序选择卸载即可删除程序本体（书库数据默认保留）。
"""

import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

APP_NAME = "章阁"
APP_VERSION = "1.1.0"
APP_EXE = "章阁.exe"
UNINSTALL_EXE = "卸载章阁.exe"
REG_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ZhangGe"
DEFAULT_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / APP_NAME
DOC_DIR = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / APP_NAME


def resource_path(*parts) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base.joinpath(*parts)


def payload_exe() -> Path:
    """安装包里带的程序本体（打包时用 ASCII 名，安装时改名成 章阁.exe）。"""
    return resource_path("payload", "app.exe")


def icon_path() -> Path:
    p = resource_path("assets", "zhangge.ico")
    return p if p.exists() else Path("")


def read_install_location() -> Path | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            loc, _ = winreg.QueryValueEx(key, "InstallLocation")
            if loc:
                return Path(loc)
    except OSError:
        pass
    return None


def make_shortcut(target: Path, link: Path, icon: Path | None = None) -> None:
    """用 WScript.Shell 创建 .lnk 快捷方式。"""
    link.parent.mkdir(parents=True, exist_ok=True)
    icon_line = f'$s.IconLocation = "{icon},0";' if icon else ""
    ps = (
        "$ws = New-Object -ComObject WScript.Shell;"
        f"$s = $ws.CreateShortcut('{link}');"
        f"$s.TargetPath = '{target}';"
        f"$s.WorkingDirectory = '{target.parent}';"
        f"$s.Description = '{APP_NAME}';"
        f"{icon_line}"
        "$s.Save();"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", ps],
        capture_output=True, creationflags=0x08000000,
    )


def desktop_dir() -> Path:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "Desktop")
            return Path(os.path.expandvars(val))
    except OSError:
        return Path.home() / "Desktop"


def start_menu_dir() -> Path:
    return Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


class Installer(tk.Tk):
    def __init__(self, uninstall_mode: bool = False) -> None:
        super().__init__()
        self.uninstall_mode = uninstall_mode
        self.title(f"{APP_NAME} 安装程序")
        ico = icon_path()
        if ico:
            try:
                self.iconbitmap(str(ico))
            except tk.TclError:
                pass
        self.geometry("560x380")
        self.resizable(False, False)
        self.configure(bg="#f6f7f9")
        self.events: queue.Queue = queue.Queue()
        self.busy = False
        self.finished = False
        self.result: tuple[bool, str] | None = None

        self.target_dir = tk.StringVar(value=str(read_install_location() or DEFAULT_DIR))
        self.make_desktop = tk.BooleanVar(value=True)
        self.make_menu = tk.BooleanVar(value=True)
        self.run_after = tk.BooleanVar(value=True)
        self.keep_data = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="")
        self.progress = tk.DoubleVar(value=0.0)

        self._build()
        self.after(80, self._drain)
        installed = read_install_location()
        if uninstall_mode or (installed and installed.exists()):
            self.show_page("uninstall" if (uninstall_mode or installed) else "welcome")
        else:
            self.show_page("welcome")

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        header = tk.Frame(self, bg="#2d3142", height=76)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text=APP_NAME, bg="#2d3142", fg="white",
                 font=("Microsoft YaHei UI", 20, "bold")).pack(side="left", padx=20)
        tk.Label(header, text=f"v{APP_VERSION}  ·  本地小说管理工具", bg="#2d3142", fg="#c9ccd6",
                 font=("Microsoft YaHei UI", 10)).pack(side="left", pady=(12, 0))

        self.body = tk.Frame(self, bg="#f6f7f9")
        self.body.pack(fill="both", expand=True, padx=22, pady=16)

        self.pages: dict[str, tk.Frame] = {}
        for name in ("welcome", "dir", "uninstall", "done"):
            self.pages[name] = self._page(name)

        self.footer = tk.Frame(self, bg="#eceef2", height=58)
        self.footer.pack(fill="x", side="bottom")
        self.footer.pack_propagate(False)
        self.status_label = tk.Label(self.footer, textvariable=self.status, bg="#eceef2",
                                     fg="#4a4f5c", font=("Microsoft YaHei UI", 9))
        self.status_label.pack(side="left", padx=16)
        self.bar = ttk.Progressbar(self.footer, variable=self.progress, maximum=100.0, length=150)
        self.next_btn = tk.Button(self.footer, text="下一步", width=10, command=self.on_next,
                                  font=("Microsoft YaHei UI", 9), bg="#2d6cdf", fg="white",
                                  activebackground="#2257b8", activeforeground="white",
                                  relief="flat", cursor="hand2")
        self.next_btn.pack(side="right", padx=10, pady=13)
        self.cancel_btn = tk.Button(self.footer, text="取消", width=8, command=self.on_cancel,
                                    font=("Microsoft YaHei UI", 9), relief="flat",
                                    bg="#dfe2e8", cursor="hand2")
        self.cancel_btn.pack(side="right", pady=13)

        self._build_welcome()
        self._build_dir()
        self._build_uninstall()
        self._build_done()

    def _page(self, name: str) -> tk.Frame:
        frame = tk.Frame(self.body, bg="#f6f7f9")
        frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.pages[name] = frame
        return frame

    def _build_welcome(self) -> None:
        f = self.pages["welcome"]
        tk.Label(f, text=f"准备安装{APP_NAME}", bg="#f6f7f9", font=("Microsoft YaHei UI", 15, "bold"),
                 fg="#1f2330").pack(anchor="w", pady=(6, 10))
        tips = (
            f"· 程序会安装到你的用户目录，不需要管理员权限\n"
            f"· 书库数据保存在 文档\\{APP_NAME}，卸载时默认保留\n"
            f"· 安装后可从桌面、开始菜单或安装目录启动\n"
            f"· 支持本地备份与 Gitee 远程备份，并可随时恢复备份"
        )
        tk.Label(f, text=tips, bg="#f6f7f9", justify="left", fg="#3d4351",
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(0, 12))
        tk.Label(f, text="点击“下一步”选择安装位置。", bg="#f6f7f9", fg="#6b7180",
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")

    def _build_dir(self) -> None:
        f = self.pages["dir"]
        tk.Label(f, text="选择安装位置", bg="#f6f7f9", font=("Microsoft YaHei UI", 15, "bold"),
                 fg="#1f2330").pack(anchor="w", pady=(6, 14))
        row = tk.Frame(f, bg="#f6f7f9")
        row.pack(fill="x")
        entry = tk.Entry(row, textvariable=self.target_dir, font=("Microsoft YaHei UI", 10))
        entry.pack(side="left", fill="x", expand=True, ipady=4)
        tk.Button(row, text="浏览…", command=self.browse_dir, relief="flat",
                  bg="#dfe2e8", cursor="hand2", padx=10).pack(side="left", padx=8)
        opts = tk.Frame(f, bg="#f6f7f9")
        opts.pack(anchor="w", pady=14)
        for text, var in (("创建桌面快捷方式", self.make_desktop),
                          ("创建开始菜单快捷方式", self.make_menu)):
            tk.Checkbutton(opts, text=text, variable=var, bg="#f6f7f9",
                           font=("Microsoft YaHei UI", 10), anchor="w").pack(anchor="w")
        tk.Label(f, text=f"书库默认位置：{DOC_DIR}（图表、备份都在这里）", bg="#f6f7f9", fg="#6b7180",
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(6, 0))

    def _build_uninstall(self) -> None:
        f = self.pages["uninstall"]
        tk.Label(f, text=f"{APP_NAME} 已安装", bg="#f6f7f9", font=("Microsoft YaHei UI", 15, "bold"),
                 fg="#1f2330").pack(anchor="w", pady=(6, 10))
        loc = read_install_location()
        info = f"当前安装位置：{loc}" if loc else "未找到已安装记录"
        tk.Label(f, text=info, bg="#f6f7f9", fg="#3d4351", wraplength=480, justify="left",
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(0, 10))
        tk.Label(f, text="可以覆盖安装（修复），也可以卸载。卸载不会删除你的小说数据，"
                         "除非你主动勾选下面这一项。", bg="#f6f7f9", fg="#3d4351",
                 wraplength=480, justify="left", font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        tk.Checkbutton(f, text=f"同时删除书库数据（{DOC_DIR}）—— 不可恢复，请谨慎勾选",
                       variable=self.keep_data, bg="#f6f7f9", fg="#a33",
                       font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(12, 0))
        self.keep_data.set(False)

    def _build_done(self) -> None:
        f = self.pages["done"]
        self.done_title = tk.Label(f, text="安装完成", bg="#f6f7f9",
                                   font=("Microsoft YaHei UI", 15, "bold"), fg="#1f2330")
        self.done_title.pack(anchor="w", pady=(6, 10))
        self.done_text = tk.Label(f, text="", bg="#f6f7f9", fg="#3d4351", justify="left",
                                  wraplength=480, font=("Microsoft YaHei UI", 10))
        self.done_text.pack(anchor="w")
        tk.Checkbutton(f, text="立即启动章阁", variable=self.run_after, bg="#f6f7f9",
                       font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(12, 0))

    # --------------------------------------------------------------- 页面切换
    def show_page(self, name: str) -> None:
        for key, frame in self.pages.items():
            if key == name:
                frame.lift()
        self.page = name
        if name == "welcome":
            self.next_btn.config(text="下一步", state="normal")
            self.cancel_btn.config(text="取消", state="normal")
        elif name == "dir":
            self.next_btn.config(text="安装", state="normal")
        elif name == "uninstall":
            self.next_btn.config(text="修复/覆盖安装", state="normal")
            self.cancel_btn.config(text="卸载", state="normal")
        elif name == "done":
            self.next_btn.config(text="完成", state="normal")
            self.cancel_btn.config(state="disabled")
        self.bar.pack_forget()

    def browse_dir(self) -> None:
        chosen = filedialog.askdirectory(title="选择安装位置", initialdir=str(Path(self.target_dir.get()).parent))
        if chosen:
            self.target_dir.set(str(Path(chosen) / APP_NAME))

    # ------------------------------------------------------------------ 动作
    def on_next(self) -> None:
        if self.busy:
            return
        if self.page == "welcome":
            self.show_page("uninstall" if read_install_location() else "dir")
        elif self.page == "uninstall":
            self.target_dir.set(str(read_install_location() or DEFAULT_DIR))
            self.clean_install()
        elif self.page == "dir":
            self.install()
        elif self.page == "done":
            if self.run_after.get() and not self.uninstall_mode:
                target = Path(self.target_dir.get()) / APP_EXE
                if target.exists():
                    subprocess.Popen([str(target)], cwd=str(target.parent))
            self.destroy()

    def on_cancel(self) -> None:
        if self.busy:
            return
        if self.page == "uninstall" and self.cancel_btn.cget("text") == "卸载":
            if messagebox.askyesno("卸载确认", f"确定要卸载{APP_NAME}吗？\n程序文件会被删除，书库数据默认保留。"):
                self.do_uninstall()
            return
        self.destroy()

    def _start_busy(self, text: str) -> None:
        self.busy = True
        self.status.set(text)
        self.bar.pack(side="right", padx=8, pady=16)
        self.next_btn.config(state="disabled")
        self.cancel_btn.config(state="disabled")
        self.progress.set(0)

    def _finish(self, ok: bool, message: str) -> None:
        self.busy = False
        self.finished = True
        self.result = (ok, message)
        self.bar.pack_forget()
        self.next_btn.config(state="normal")
        self.cancel_btn.config(state="normal")
        self.status.set("")
        if not ok:
            messagebox.showerror("出错了", message)
            return
        self.done_title.config(text="卸载完成" if message.startswith("__uninstall__") else "安装完成")
        self.done_text.config(text=message.replace("__uninstall__", ""))
        if "卸载" in message:
            self.run_after.set(False)
        self.show_page("done")

    def install(self) -> None:
        target = Path(self.target_dir.get().strip() or str(DEFAULT_DIR))
        src = payload_exe()
        if not src.exists():
            self.result = (False, f"安装包损坏：安装包里找不到 {APP_EXE}，请重新下载安装包。")
            self.finished = True
            messagebox.showerror("安装包损坏", f"安装包里找不到 {APP_EXE}，请重新下载安装包。")
            return
        make_desktop = self.make_desktop.get()
        make_menu = self.make_menu.get()
        ico = icon_path()
        self._start_busy("正在安装…")

        def work() -> None:
            try:
                target.mkdir(parents=True, exist_ok=True)
                steps = [
                    (f"释放 {APP_EXE}", lambda: shutil.copy2(src, target / APP_EXE)),
                    ("准备卸载程序", lambda: shutil.copy2(Path(sys.executable), target / UNINSTALL_EXE)),
                ]
                for i, (label, fn) in enumerate(steps):
                    self.events.put(("status", label))
                    self.events.put(("progress", (i + 1) * 100 / max(len(steps), 1) * 0.6))
                    fn()
                self.events.put(("status", "写入卸载信息"))
                self._write_registry(target)
                self.events.put(("progress", 75))
                if make_desktop:
                    self.events.put(("status", "创建桌面快捷方式"))
                    make_shortcut(target / APP_EXE, desktop_dir() / f"{APP_NAME}.lnk", ico)
                if make_menu:
                    self.events.put(("status", "创建开始菜单快捷方式"))
                    menu = start_menu_dir() / APP_NAME
                    make_shortcut(target / APP_EXE, menu / f"{APP_NAME}.lnk", ico)
                    make_shortcut(target / UNINSTALL_EXE, menu / f"卸载{APP_NAME}.lnk", ico)
                self.events.put(("progress", 100))
                msg = (f"{APP_NAME} 已安装到：\n{target}\n\n"
                       f"书库位置：{DOC_DIR}\n"
                       f"第一次启动会自动建好库目录。")
                self.events.put(("done", (True, msg)))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("done", (False, f"安装失败：{exc}")))

        threading.Thread(target=work, daemon=True).start()

    def clean_install(self) -> None:
        """覆盖安装：先删除旧程序文件（不动书库），再走安装流程。"""
        loc = read_install_location() or DEFAULT_DIR
        target = Path(loc)
        if target.exists():
            for name in (APP_EXE, UNINSTALL_EXE):
                f = target / name
                try:
                    if f.exists():
                        f.unlink()
                except OSError:
                    messagebox.showwarning("文件被占用", f"{f.name} 正在运行，请先关闭章阁再试。")
                    return
        self.target_dir.set(str(target))
        self.install()

    def do_uninstall(self) -> None:
        loc = read_install_location() or DEFAULT_DIR
        target = Path(loc)
        drop_data = self.keep_data.get()
        self._start_busy("正在卸载…")

        def work() -> None:
            try:
                self.events.put(("status", "删除程序文件"))
                if target.exists():
                    for child in target.iterdir():
                        if child.name == UNINSTALL_EXE:
                            continue
                        if child.is_dir():
                            shutil.rmtree(child)
                        else:
                            try:
                                child.unlink()
                            except OSError:
                                pass
                self.events.put(("progress", 40))
                self.events.put(("status", "删除快捷方式"))
                for link in (desktop_dir() / f"{APP_NAME}.lnk",
                             start_menu_dir() / APP_NAME / f"{APP_NAME}.lnk",
                             start_menu_dir() / APP_NAME / f"卸载{APP_NAME}.lnk"):
                    try:
                        if link.exists():
                            link.unlink()
                    except OSError:
                        pass
                menu_dir = start_menu_dir() / APP_NAME
                try:
                    if menu_dir.exists() and not any(menu_dir.iterdir()):
                        menu_dir.rmdir()
                except OSError:
                    pass
                self.events.put(("progress", 70))
                self.events.put(("status", "清理注册表"))
                self._remove_registry()
                if drop_data and DOC_DIR.exists():
                    self.events.put(("status", "删除书库数据"))
                    shutil.rmtree(DOC_DIR)
                self._schedule_self_cleanup(target)
                self.events.put(("progress", 100))
                msg = f"__uninstall__{APP_NAME} 已卸载。\n" + (
                    f"书库数据（{DOC_DIR}）已按你的选择删除。" if drop_data
                    else f"书库数据仍保留在：{DOC_DIR}")
                self.events.put(("done", (True, msg)))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("done", (False, f"卸载失败：{exc}")))

        threading.Thread(target=work, daemon=True).start()

    def _schedule_self_cleanup(self, target: Path) -> None:
        """卸载程序删不掉自己：等本进程退出后由后台脚本收尾删掉残留。"""
        if not getattr(sys, "frozen", False):  # 源码模式测试时不要动 python.exe
            return
        exe = Path(sys.executable)
        script = (
            f"$p='{exe}'; $d='{target}'; "
            "for($i=0;$i -lt 60;$i++){ Start-Sleep -Milliseconds 500; "
            "Remove-Item -LiteralPath $p -Force -ErrorAction SilentlyContinue; "
            "if(-not (Test-Path -LiteralPath $p)){ "
            "Remove-Item -LiteralPath $d -Recurse -Force -ErrorAction SilentlyContinue; break } }"
        )
        try:
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden",
                              "-Command", script], creationflags=0x08000000,
                             close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass

    # ---------------------------------------------------------------- 注册表
    def _write_registry(self, target: Path) -> None:
        ico = icon_path()
        icon_value = f"{target / APP_EXE},0"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_KEY) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
            winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "章阁")
            winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, icon_value if ico else icon_value)
            winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(target))
            winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{target / UNINSTALL_EXE}" --uninstall')
            winreg.SetValueEx(key, "QuietUninstallString", 0, winreg.REG_SZ, f'"{target / UNINSTALL_EXE}" --uninstall')
            winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

    def _remove_registry(self) -> None:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_KEY)
        except OSError:
            pass

    # ------------------------------------------------------------ 事件泵
    def _drain(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self.status.set(payload)
                elif kind == "progress":
                    self.progress.set(payload)
                elif kind == "done":
                    ok, msg = payload
                    self._finish(ok, msg)
        except queue.Empty:
            pass
        self.after(80, self._drain)


def _arg_value(flag: str, default: str = "") -> str:
    if flag not in sys.argv:
        return default
    i = sys.argv.index(flag)
    if i + 1 < len(sys.argv):
        return sys.argv[i + 1]
    return default


def _run_silent(app: "Installer", do_uninstall: bool) -> int:
    """无人值守模式：不开窗、不弹框，结果写日志、用退出码表示成败。"""
    log = Path(tempfile.gettempdir()) / "zhangge_install.log"

    def record(title, text, **kw):
        app.result = (False, f"{title}：{text}")

    messagebox.showerror = record
    messagebox.showwarning = record
    app.withdraw()
    if do_uninstall:
        app.keep_data.set("--keep-data" in sys.argv)
        app.after(50, app.do_uninstall)
    else:
        app.after(50, app.install)

    deadline = time.time() + 300
    while time.time() < deadline and not app.finished:
        app.update()
        time.sleep(0.05)

    ok, message = app.result if app.result else (False, "超时未完成")
    text = message.replace("__uninstall__", "")
    log.write_text(("OK " if ok else "FAIL ") + text + "\n", encoding="utf-8")
    print(("OK " if ok else "FAIL ") + text)
    app.destroy()
    return 0 if ok else 1


def main() -> None:
    uninstall = "--uninstall" in sys.argv
    app = Installer(uninstall_mode=uninstall)
    silent = "--silent" in sys.argv or "/S" in sys.argv
    if silent:
        target = _arg_value("--dir", "")
        if target:
            app.target_dir.set(target)
        app.make_desktop.set("--no-desktop" not in sys.argv)
        app.make_menu.set("--no-menu" not in sys.argv)
        sys.exit(_run_silent(app, uninstall))
    if uninstall:
        loc = read_install_location() or DEFAULT_DIR
        app.target_dir.set(str(loc))
        if messagebox.askyesno("卸载章阁", f"确定要卸载{APP_NAME}吗？\n程序文件会被删除，书库数据默认保留。"):
            app.after(100, app.do_uninstall)
    app.mainloop()


if __name__ == "__main__":
    main()
