"""章阁 - 主题（浅色 / 深色）。"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

LIGHT = {
    "name": "light",
    "bg": "#f2f3f5",
    "panel": "#ffffff",
    "fg": "#1f2329",
    "sub": "#6b7280",
    "accent": "#2f6fed",
    "accent_fg": "#ffffff",
    "border": "#dfe2e8",
    "edit_bg": "#ffffff",
    "caret": "#1f2329",
    "tree_bg": "#ffffff",
    "tree_sel": "#dbe6ff",
    "tree_sel_fg": "#12337a",
    "head_bg": "#eef0f4",
    "tag_h": "#b45309",
    "tag_pub": "#15803d",
    "tag_plan": "#2563eb",
    "toolbar": "#f7f8fa",
    "status": "#e9ebf0",
}

DARK = {
    "name": "dark",
    "bg": "#1b1d21",
    "panel": "#24262b",
    "fg": "#e6e7ea",
    "sub": "#9aa0a6",
    "accent": "#3f7cf6",
    "accent_fg": "#ffffff",
    "border": "#34373d",
    "edit_bg": "#1f2125",
    "caret": "#e6e7ea",
    "tree_bg": "#24262b",
    "tree_sel": "#2d3f63",
    "tree_sel_fg": "#dbe6ff",
    "head_bg": "#2b2e34",
    "tag_h": "#f0a35e",
    "tag_pub": "#4ade80",
    "tag_plan": "#7fb0ff",
    "toolbar": "#202226",
    "status": "#202226",
}

THEMES = {"light": LIGHT, "dark": DARK}
FONT = ("Microsoft YaHei UI", 10)
FONT_SMALL = ("Microsoft YaHei UI", 9)
FONT_TITLE = ("Microsoft YaHei UI", 12, "bold")
FONT_HEAD = ("Microsoft YaHei UI", 11, "bold")


def apply(root: tk.Misc, palette: dict) -> ttk.Style:
    """把配色套到 ttk 控件与 tk 控件上。"""
    p = palette
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    root.configure(bg=p["bg"])

    style.configure(".", background=p["bg"], foreground=p["fg"], font=FONT,
                    fieldbackground=p["edit_bg"], bordercolor=p["border"],
                    lightcolor=p["border"], darkcolor=p["border"],
                    troughcolor=p["bg"], focuscolor=p["accent"])

    style.configure("TFrame", background=p["bg"])
    style.configure("Panel.TFrame", background=p["panel"])
    style.configure("Toolbar.TFrame", background=p["toolbar"])
    style.configure("Status.TFrame", background=p["status"])

    style.configure("TLabel", background=p["bg"], foreground=p["fg"], font=FONT)
    style.configure("Panel.TLabel", background=p["panel"], foreground=p["fg"])
    style.configure("Sub.TLabel", background=p["bg"], foreground=p["sub"], font=FONT_SMALL)
    style.configure("PanelSub.TLabel", background=p["panel"], foreground=p["sub"], font=FONT_SMALL)
    style.configure("Title.TLabel", background=p["bg"], foreground=p["fg"], font=FONT_TITLE)
    style.configure("Head.TLabel", background=p["panel"], foreground=p["fg"], font=FONT_HEAD)

    style.configure("TButton", background=p["panel"], foreground=p["fg"],
                    bordercolor=p["border"], relief="flat", padding=(10, 5), font=FONT)
    style.map("TButton",
              background=[("active", p["tree_sel"]), ("pressed", p["tree_sel"])],
              foreground=[("active", p["fg"])])
    style.configure("Accent.TButton", background=p["accent"], foreground=p["accent_fg"],
                    bordercolor=p["accent"], padding=(12, 5))
    style.map("Accent.TButton",
              background=[("active", p["accent"]), ("pressed", p["accent"])],
              foreground=[("active", p["accent_fg"])])
    style.configure("Flat.TButton", background=p["toolbar"], foreground=p["fg"],
                    bordercolor=p["toolbar"], padding=(8, 4))
    style.map("Flat.TButton", background=[("active", p["tree_sel"])])

    style.configure("TEntry", fieldbackground=p["edit_bg"], foreground=p["fg"],
                    bordercolor=p["border"], insertcolor=p["caret"], padding=4)
    style.configure("TCombobox", fieldbackground=p["edit_bg"], background=p["panel"],
                    foreground=p["fg"], arrowcolor=p["fg"], padding=3)
    style.map("TCombobox",
              fieldbackground=[("readonly", p["edit_bg"])],
              foreground=[("readonly", p["fg"])])

    style.configure("TNotebook", background=p["bg"], borderwidth=0, tabmargins=(2, 6, 2, 0))
    style.configure("TNotebook.Tab", background=p["bg"], foreground=p["sub"],
                    padding=(14, 7), font=FONT, borderwidth=0)
    style.map("TNotebook.Tab",
              background=[("selected", p["panel"])],
              foreground=[("selected", p["fg"])])

    style.configure("Treeview", background=p["tree_bg"], fieldbackground=p["tree_bg"],
                    foreground=p["fg"], rowheight=26, borderwidth=0, font=FONT)
    style.map("Treeview",
              background=[("selected", p["tree_sel"])],
              foreground=[("selected", p["tree_sel_fg"])])
    style.configure("Treeview.Heading", background=p["head_bg"], foreground=p["sub"],
                    relief="flat", font=FONT_SMALL, padding=(6, 6))
    style.map("Treeview.Heading", background=[("active", p["head_bg"])])

    style.configure("TScrollbar", background=p["bg"], troughcolor=p["bg"],
                    bordercolor=p["bg"], arrowcolor=p["sub"])
    style.map("TScrollbar", background=[("active", p["sub"])])

    style.configure("TPanedwindow", background=p["bg"])
    style.configure("Sash", sashthickness=6, background=p["bg"])

    style.configure("TSeparator", background=p["border"])
    style.configure("TCheckbutton", background=p["bg"], foreground=p["fg"], font=FONT)
    style.map("TCheckbutton", background=[("active", p["bg"])])
    style.configure("Panel.TCheckbutton", background=p["panel"], foreground=p["fg"])
    style.map("Panel.TCheckbutton", background=[("active", p["panel"])])
    style.configure("TRadiobutton", background=p["bg"], foreground=p["fg"], font=FONT)
    style.map("TRadiobutton", background=[("active", p["bg"])])

    return style


def style_text(widget: tk.Text, palette: dict, size: int = 11, spacing: int = 8) -> None:
    """正文编辑器的字体、缩进、行距与标签样式。"""
    p = palette
    widget.configure(bg=p["edit_bg"], fg=p["fg"], insertbackground=p["caret"],
                     selectbackground=p["tree_sel"], selectforeground=p["tree_sel_fg"],
                     relief="flat", borderwidth=0, wrap="word",
                     font=("Microsoft YaHei UI", size), padx=18, pady=14,
                     spacing1=spacing // 2, spacing3=spacing)
    widget.tag_configure("b", font=("Microsoft YaHei UI", size, "bold"))
    widget.tag_configure("i", font=("Microsoft YaHei UI", size, "italic"))
    widget.tag_configure("h", font=("Microsoft YaHei UI", size + 2, "bold"),
                         foreground=p["tag_h"], spacing1=12, spacing3=10)
