"""章阁启动入口。

打包后为单文件 exe，配置与库都在 exe 旁边（config.json）与用户的文档目录（库）。
"""

from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path


def _base_dir() -> Path:
    """exe 所在目录（exe 模式下）或源码目录。用于放 config.json。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve().parent
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    return here


def _enable_dpi() -> None:
    try:
        from ctypes import windll
        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:  # noqa: BLE001
        pass


def _single_instance() -> bool:
    """同一时间只允许一个实例，避免两个窗口同时写同一个库。"""
    try:
        from ctypes import windll
        windll.kernel32.CreateMutexW(None, False, "Local\\ZhangGe_SingleInstance")
        return windll.kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
    except Exception:  # noqa: BLE001
        return True


def main() -> None:
    _enable_dpi()
    base = _base_dir()
    if not _single_instance():
        try:
            import tkinter.messagebox as mb
            mb.showinfo("章阁", "章阁已经开着了，先关掉原来的窗口再开新的。")
        except Exception:  # noqa: BLE001
            pass
        os._exit(0)
    try:
        from zhangge.ui import run
        run(base)
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()
        try:
            (base / "error.log").write_text(err, encoding="utf-8")
        except OSError:
            pass
        try:
            import tkinter.messagebox as mb
            mb.showerror("章阁启动失败", err[-1500:])
        except Exception:  # noqa: BLE001
            print(err)
    finally:
        # 窗口关掉后立即结束进程，避免残留后台进程占着库文件
        os._exit(0)


if __name__ == "__main__":
    main()
