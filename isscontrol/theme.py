"""A dark theme for ttk, plus the Windows call that darkens the title bar.

ttk's built-in themes on Windows delegate to the native renderer, which ignores
most color settings -- a dark window ends up with light gray buttons and a
white entry field. The 'clam' theme is drawn by Tk itself, so it is the only one
that actually honors these colors, and everything below is built on it.

The title bar is not Tk's to draw at all. Without the DWM call the window keeps
a white caption bar above a dark client area, which looks broken.

Ported from the sibling AddOnSync project's theme.py so ISSControl matches the
rest of the Tharavol tools -- same palette, same DWM/DPI/icon handling.
"""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

# Palette. Backgrounds step from the window up through raised surfaces, so
# panels read as layered without needing borders.
BG = "#1b1d21"
BG_RAISED = "#24272c"
BG_INPUT = "#15171a"
BG_HOVER = "#2f333a"
BG_ACTIVE = "#3a3f47"

FG = "#e4e6ea"
FG_MUTED = "#9aa0a8"
FG_DIM = "#6b7178"

# ACCENT/DANGER are button *fills* carrying ACCENT_TEXT, so each state keeps
# white text at >= 4.5:1 (#28). The brighter ACCENT_FG/DANGER_FG are for
# text drawn *on* the dark surfaces (log lines, links, status labels), where
# the darker fills would fall below 4.5:1.
ACCENT = "#2563d0"
ACCENT_HOVER = "#2d6be0"
ACCENT_PRESSED = "#1f57bd"
ACCENT_FG = "#4a8cff"
ACCENT_TEXT = "#ffffff"

# BORDER is decorative (separators). CONTROL_BORDER outlines interactive
# controls -- entries, comboboxes, checkbox indicators, button edges, the
# log pane -- and fills scrollbar thumbs, so it has to reach 3:1 against
# every surface a control sits on (#29): 3.68:1 on BG, 3.27:1 on BG_RAISED.
BORDER = "#33373d"
CONTROL_BORDER = "#70767e"
CONTROL_BORDER_HOVER = "#858b94"
CONTROL_BORDER_PRESSED = "#9aa0a8"

# Keyboard focus ring for buttons and checkbuttons (#30). It has to stand
# out at >= 3:1 from both the control's own fill (including the Accent and
# Danger fills, in every enabled state) and the surface around it, so it
# is the foreground color rather than an accent. Entries and comboboxes
# keep ACCENT_FG for their focused outline instead.
FOCUS = FG

OK = "#4cc38a"
WARN = "#e5a44b"
DANGER = "#c93a48"
DANGER_HOVER = "#cc3c4a"
DANGER_PRESSED = "#b3303d"
DANGER_FG = "#f0616d"
INFO = "#6ba6ff"

FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_SMALL = ("Segoe UI", 9)
FONT_MONO = ("Cascadia Mono", 9)

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19


def apply_dark_title_bar(window: tk.Misc) -> None:
    """Ask the desktop window manager to draw this window's caption dark.

    Supported from Windows 10 build 18985 onward; the attribute id changed
    during that period, so both are attempted. Failure is not worth reporting --
    the window merely keeps a light title bar.
    """
    if sys.platform != "win32":
        return
    try:
        # A full update, not just update_idletasks: the native frame does not
        # exist until Tk has handled the map event.
        #
        # wm_frame() is the only reliable way to reach the window that actually
        # draws the caption. winfo_id() returns the widget window, which for the
        # main window is a child of the frame -- but for a Toplevel is an
        # unrelated handle that GetParent and GetAncestor cannot navigate from,
        # which is why the dialogs kept a light title bar.
        toplevel = window.winfo_toplevel()
        toplevel.update()
        hwnd = int(toplevel.wm_frame(), 16)
        if not hwnd:
            return
        enabled = ctypes.c_int(1)
        for attribute in (
            _DWMWA_USE_IMMERSIVE_DARK_MODE,
            _DWMWA_USE_IMMERSIVE_DARK_MODE_OLD,
        ):
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled)
            )
            if result == 0:
                _redraw_frame(hwnd)
                return
    except (OSError, AttributeError, ValueError, tk.TclError):
        pass  # a light title bar is not worth surfacing an error over


def _redraw_frame(hwnd: int) -> None:
    """Force the non-client area to repaint.

    The main window is styled before it is first painted, so it picks the dark
    caption up for free. Dialogs are already on screen by the time we get their
    handle, and DWM will not repaint the frame on its own -- without this they
    keep a light title bar above dark content.
    """
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    ctypes.windll.user32.SetWindowPos(
        hwnd,
        0,
        0,
        0,
        0,
        0,
        SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )


ICON_PATH = Path(__file__).resolve().parent / "assets" / "icon.ico"


def apply_icon(root: tk.Tk) -> None:
    """Set the window and taskbar icon, and the default for its Toplevels."""
    if not ICON_PATH.exists():
        return
    try:
        root.iconbitmap(default=str(ICON_PATH))
    except tk.TclError:
        pass  # .ico support is Windows-only; nothing to fall back to elsewhere.


def set_app_user_model_id() -> None:
    """Give the process its own taskbar identity, separate from pythonw.exe.

    Without this, Windows groups the taskbar button under the host
    executable's own identity and shows pythonw.exe's embedded icon there
    instead of the window's icon set via apply_icon() -- iconbitmap() only
    controls the title bar and Alt-Tab icon, not the taskbar button.
    """
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Tharavol.ISSControl")
    except (OSError, AttributeError):
        pass


def enable_dpi_awareness() -> None:
    """Stop Windows bitmap-scaling the window into a blurry mess on high DPI."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def apply(root: tk.Tk) -> ttk.Style:
    """Install the dark theme and return the configured style object."""
    style = ttk.Style(root)
    style.theme_use("clam")

    root.configure(background=BG)
    # Classic Tk widgets (Text, Listbox, Menu) are not styled by ttk, so their
    # defaults are set through the option database instead.
    root.option_add("*Font", FONT)
    root.option_add("*Text.background", BG_INPUT)
    root.option_add("*Text.foreground", FG)
    root.option_add("*Text.insertBackground", FG)
    root.option_add("*Text.selectBackground", ACCENT)
    root.option_add("*Text.selectForeground", ACCENT_TEXT)
    root.option_add("*Menu.background", BG_RAISED)
    root.option_add("*Menu.foreground", FG)
    root.option_add("*Menu.activeBackground", ACCENT)
    root.option_add("*Menu.activeForeground", ACCENT_TEXT)
    # A Combobox's popdown list is a plain Tk Listbox too, so it needs the
    # same treatment -- without it, the dropdown itself stays light even
    # once the closed field below is styled to match everything else.
    root.option_add("*TCombobox*Listbox.background", BG_INPUT)
    root.option_add("*TCombobox*Listbox.foreground", FG)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", ACCENT_TEXT)

    style.configure(".", background=BG, foreground=FG, font=FONT, borderwidth=0)

    # ---- Frames and labels --------------------------------------------------
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=BG_RAISED, relief="flat")
    style.configure("TLabel", background=BG, foreground=FG)
    style.configure("Card.TLabel", background=BG_RAISED, foreground=FG)
    style.configure("Title.TLabel", background=BG, foreground=FG, font=FONT_TITLE)
    style.configure("Muted.TLabel", background=BG, foreground=FG_MUTED, font=FONT_SMALL)
    style.configure(
        "CardMuted.TLabel", background=BG_RAISED, foreground=FG_MUTED, font=FONT_SMALL
    )
    style.configure("CardHeading.TLabel", background=BG_RAISED, foreground=FG, font=FONT_BOLD)
    for name, color in (("Ok", OK), ("Warn", WARN), ("Danger", DANGER_FG), ("Info", INFO)):
        style.configure(
            f"{name}.TLabel", background=BG_RAISED, foreground=color, font=FONT_BOLD
        )

    # ---- Buttons ------------------------------------------------------------
    style.configure(
        "TButton",
        background=BG_RAISED,
        foreground=FG,
        bordercolor=CONTROL_BORDER,
        lightcolor=BG_RAISED,
        darkcolor=BG_RAISED,
        borderwidth=1,
        focuscolor=FOCUS,
        focusthickness=1,
        focussolid=True,
        relief="flat",
        padding=(14, 8),
    )
    style.map(
        "TButton",
        background=[("disabled", BG), ("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        lightcolor=[("disabled", BG), ("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        darkcolor=[("disabled", BG), ("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        foreground=[("disabled", FG_DIM)],
        bordercolor=[("focus", FOCUS)],
    )

    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground=ACCENT_TEXT,
        bordercolor=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        focuscolor=FOCUS,
        font=FONT_BOLD,
    )
    style.map(
        "Accent.TButton",
        background=[
            ("disabled", "#2c3f63"),
            ("pressed", ACCENT_PRESSED),
            ("active", ACCENT_HOVER),
        ],
        foreground=[("disabled", "#7f8894")],
        bordercolor=[("focus", FOCUS)],
    )

    style.configure(
        "Danger.TButton",
        background=DANGER,
        foreground=ACCENT_TEXT,
        bordercolor=DANGER,
        lightcolor=DANGER,
        darkcolor=DANGER,
        focuscolor=FOCUS,
        font=FONT_BOLD,
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", "#5c2c30"),
            ("pressed", DANGER_PRESSED),
            ("active", DANGER_HOVER),
        ],
        foreground=[("disabled", "#8a8f94")],
        bordercolor=[("focus", FOCUS)],
    )

    style.configure("Link.TButton", background=BG, borderwidth=0, padding=(6, 4))
    style.map("Link.TButton", background=[("active", BG_HOVER)])

    # ---- Inputs -------------------------------------------------------------
    style.configure(
        "TEntry",
        fieldbackground=BG_INPUT,
        foreground=FG,
        insertcolor=FG,
        bordercolor=CONTROL_BORDER,
        lightcolor=CONTROL_BORDER,
        darkcolor=CONTROL_BORDER,
        borderwidth=1,
        padding=6,
    )
    style.map("TEntry", bordercolor=[("focus", ACCENT_FG)], lightcolor=[("focus", ACCENT_FG)])

    style.configure(
        "TCombobox",
        fieldbackground=BG_INPUT,
        background=BG_RAISED,
        foreground=FG,
        arrowcolor=FG_MUTED,
        bordercolor=CONTROL_BORDER,
        lightcolor=CONTROL_BORDER,
        darkcolor=CONTROL_BORDER,
        borderwidth=1,
        padding=6,
    )
    style.map(
        "TCombobox",
        # clam renders a readonly Combobox's field using the *select*
        # colors, not fieldbackground/foreground -- without overriding
        # these too, a readonly box stays the theme's stock light blue
        # regardless of the colors set above.
        fieldbackground=[("readonly", BG_INPUT)],
        selectbackground=[("readonly", BG_INPUT)],
        selectforeground=[("readonly", FG)],
        foreground=[("disabled", FG_DIM)],
        bordercolor=[("focus", ACCENT_FG)],
        lightcolor=[("focus", ACCENT_FG)],
        arrowcolor=[("active", FG)],
    )

    # ---- Checkbuttons -------------------------------------------------------
    # Unstyled, clam draws a white indicator box and flashes the whole row
    # light on hover. The box gets an input-colored fill with a
    # CONTROL_BORDER outline, and turns accent-filled when ticked.
    style.configure(
        "TCheckbutton",
        background=BG,
        foreground=FG,
        indicatorbackground=BG_INPUT,
        indicatorforeground=ACCENT_TEXT,
        upperbordercolor=CONTROL_BORDER,
        lowerbordercolor=CONTROL_BORDER,
        indicatormargin=(0, 0, 6, 0),
        focuscolor=FOCUS,
        focusthickness=1,
        focussolid=True,
    )
    style.map(
        "TCheckbutton",
        background=[("active", BG), ("disabled", BG)],
        foreground=[("disabled", FG_DIM)],
        indicatorbackground=[
            ("disabled", BG),
            ("selected", "active", ACCENT_HOVER),
            ("selected", ACCENT),
            ("active", BG_HOVER),
        ],
        upperbordercolor=[("disabled", BORDER), ("selected", ACCENT)],
        lowerbordercolor=[("disabled", BORDER), ("selected", ACCENT)],
    )

    # ---- Progress and separators -------------------------------------------
    style.configure(
        "TProgressbar",
        background=ACCENT_FG,
        troughcolor=BG_INPUT,
        bordercolor=BG_INPUT,
        lightcolor=ACCENT_FG,
        darkcolor=ACCENT_FG,
        borderwidth=0,
        thickness=6,
    )
    style.configure("TSeparator", background=BORDER)

    # ---- Scrollbars ---------------------------------------------------------
    style.configure(
        "Vertical.TScrollbar",
        # The thumb (and the arrow buttons, which clam draws with the same
        # colors) is CONTROL_BORDER so it reads at 3:1 against the trough
        # (#29); the arrows are drawn in the window color on top of it.
        background=CONTROL_BORDER,
        lightcolor=CONTROL_BORDER,
        darkcolor=CONTROL_BORDER,
        troughcolor=BG,
        bordercolor=BG,
        arrowcolor=BG,
        borderwidth=0,
        width=12,
    )
    thumb_states = [("pressed", CONTROL_BORDER_PRESSED), ("active", CONTROL_BORDER_HOVER)]
    style.map(
        "Vertical.TScrollbar",
        background=thumb_states,
        lightcolor=thumb_states,
        darkcolor=thumb_states,
    )

    return style


# Colors used for log lines, keyed by the levels the log pane emits.
LOG_COLORS = {
    "info": FG,
    "step": ACCENT_FG,
    "warning": WARN,
    "error": DANGER_FG,
    "success": OK,
    "muted": FG_MUTED,
}
