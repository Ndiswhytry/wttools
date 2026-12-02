from __future__ import annotations

import tkinter as tk
from tkinter import ttk


BG_APP = "#17191d"
BG_TOP = "#1d2025"
BG_MAIN = BG_APP
BG_RAIL = "#1a1d22"
BG_PANEL = "#23272d"
BG_CARD = "#2b3037"
BG_INPUT = "#20242a"
BG_HOVER = "#343a43"
BORDER = "#3a4048"
BORDER_LIGHT = "#464d57"
ACCENT = "#5b8def"
ACCENT_HOVER = "#6e9cf2"
FG_TEXT = "#edf2f7"
FG_MUTED = "#a0a8b5"
FG_SUBTLE = "#737b87"
SUCCESS = "#57c785"
WARNING = "#e5b567"
DANGER = "#e66a73"

FONT_UI = ("Segoe UI", 9)
FONT_UI_SMALL = ("Segoe UI", 8)
FONT_TITLE = ("Segoe UI", 10, "bold")
FONT_MONO = ("Consolas", 9)


def configure_theme(root: tk.Misc) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")

    style.configure(".", background=BG_APP, foreground=FG_TEXT, font=FONT_UI)
    style.configure("TFrame", background=BG_APP)
    style.configure("TLabel", background=BG_APP, foreground=FG_TEXT, font=FONT_UI)
    style.configure("TNotebook", background=BG_TOP, borderwidth=0)
    style.configure("TNotebook.Tab", background=BG_TOP, foreground=FG_MUTED, padding=(14, 8), font=FONT_TITLE)
    style.map("TNotebook.Tab", background=[("selected", BG_PANEL)], foreground=[("selected", FG_TEXT)])

    style.configure(
        "TButton",
        background=BG_CARD,
        foreground=FG_TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(8, 6),
        font=FONT_UI,
    )
    style.map(
        "TButton",
        background=[("pressed", ACCENT), ("active", BG_HOVER)],
        foreground=[("pressed", "#ffffff"), ("active", FG_TEXT)],
        bordercolor=[("active", BORDER_LIGHT)],
    )

    style.configure(
        "TEntry",
        fieldbackground=BG_INPUT,
        foreground=FG_TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=5,
    )
    style.configure("TCheckbutton", background=BG_CARD, foreground=FG_TEXT, focuscolor=BG_CARD)
    style.map("TCheckbutton", background=[("active", BG_CARD)], foreground=[("active", FG_TEXT)])
    style.configure("TRadiobutton", background=BG_CARD, foreground=FG_TEXT)
    style.configure("TScale", background=BG_CARD, troughcolor=BG_INPUT, borderwidth=0)
    style.configure(
        "Vertical.TScrollbar",
        background=BORDER,
        troughcolor=BG_PANEL,
        bordercolor=BG_PANEL,
        arrowcolor=FG_MUTED,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=BORDER,
        troughcolor=BG_PANEL,
        bordercolor=BG_PANEL,
        arrowcolor=FG_MUTED,
    )
    style.configure(
        "Treeview",
        background=BG_INPUT,
        fieldbackground=BG_INPUT,
        foreground=FG_TEXT,
        borderwidth=0,
        rowheight=30,
        font=FONT_UI,
    )
    style.configure(
        "Treeview.Heading",
        background=BG_CARD,
        foreground=FG_MUTED,
        borderwidth=0,
        padding=(8, 6),
        font=FONT_UI_SMALL,
    )
    style.map(
        "Treeview",
        background=[("selected", ACCENT)],
        foreground=[("selected", "#ffffff")],
    )


def make_icon_button(parent: tk.Misc, text: str, command, width: int = 38, active: bool = False) -> tk.Button:
    button = tk.Button(
        parent,
        text=text,
        width=2,
        height=1,
        bg=ACCENT if active else BG_RAIL,
        fg="#ffffff" if active else FG_TEXT,
        activebackground=ACCENT_HOVER,
        activeforeground="#ffffff",
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        cursor="hand2",
        font=("Segoe Fluent Icons", 11),
        command=command,
    )
    button.configure(width=2)
    return button
