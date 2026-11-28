"""Dark and light ttk themes, plus the Windows call that matches the title bar.

ttk's built-in themes on Windows delegate to the native renderer, which ignores
most color settings -- a dark window ends up with light gray buttons and a
white entry field. The 'clam' theme is drawn by Tk itself, so it is the only one
that actually honors these colors, and everything below is built on it.

The title bar is not Tk's to draw at all. Without the DWM call the window keeps
a white caption bar above a dark client area, which looks broken.

The "theme" setting picks the palette (#32): "system" (the default) follows
Windows' own app mode, read from the registry at startup and whenever
Settings is saved; "light" and "dark" force one.

Ported from the sibling AddOnSync project's theme.py so ISSControl matches the
rest of the Tharavol tools -- same palette, same DWM/DPI/icon handling.
"""

from __future__ import annotations

import contextlib
import ctypes
import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk

# Palettes (#32). Backgrounds step from the window up through raised
# surfaces, so panels read as layered without needing borders. Both palettes
# share the same keys and the same contrast targets, which
# tests/test_theme_contrast.py checks numerically for each:
#
# - ACCENT/DANGER are button *fills* carrying ACCENT_TEXT, so every enabled
#   state keeps that text at >= 4.5:1 (#28). ACCENT_FG/DANGER_FG are for
#   text drawn *on* the surfaces (log lines, links, status labels).
# - BORDER is decorative (separators). CONTROL_BORDER outlines interactive
#   controls -- entries, comboboxes, checkbox indicators, button edges, the
#   log pane -- and fills scrollbar thumbs, so it reaches 3:1 against every
#   surface a control sits on (#29).
# - FOCUS is the keyboard focus ring and focused-button outline (#30),
#   >= 3:1 against the surfaces and plain button fills. FOCUS_ON_FILL is the
#   ring drawn inside Accent/Danger buttons, >= 3:1 against those fills. On
#   the dark palette one color does both; on the light one no single color
#   clears 3:1 against both white and a mid blue, so the filled buttons get
#   a white inner ring inside the dark FOCUS outline.
# - The *_DISABLED colors are exempt from contrast minimums under WCAG.
DARK = {
    "BG": "#1b1d21",
    "BG_RAISED": "#24272c",
    "BG_INPUT": "#15171a",
    "BG_HOVER": "#2f333a",
    "BG_ACTIVE": "#3a3f47",
    "FG": "#e4e6ea",
    "FG_MUTED": "#9aa0a8",
    "FG_DIM": "#6b7178",
    "ACCENT": "#2563d0",
    "ACCENT_HOVER": "#2d6be0",
    "ACCENT_PRESSED": "#1f57bd",
    "ACCENT_FG": "#4a8cff",
    "ACCENT_TEXT": "#ffffff",
    "ACCENT_DISABLED": "#2c3f63",
    "ACCENT_DISABLED_TEXT": "#7f8894",
    "BORDER": "#33373d",
    "CONTROL_BORDER": "#70767e",
    "CONTROL_BORDER_HOVER": "#858b94",
    "CONTROL_BORDER_PRESSED": "#9aa0a8",
    "FOCUS": "#e4e6ea",
    "FOCUS_ON_FILL": "#e4e6ea",
    "OK": "#4cc38a",
    "WARN": "#e5a44b",
    "DANGER": "#c93a48",
    "DANGER_HOVER": "#cc3c4a",
    "DANGER_PRESSED": "#b3303d",
    "DANGER_FG": "#f0616d",
    "DANGER_DISABLED": "#5c2c30",
    "DANGER_DISABLED_TEXT": "#8a8f94",
    "INFO": "#6ba6ff",
}

LIGHT = {
    "BG": "#f3f4f6",
    "BG_RAISED": "#ffffff",
    "BG_INPUT": "#ffffff",
    "BG_HOVER": "#e6e8eb",
    "BG_ACTIVE": "#d9dce0",
    "FG": "#1b1d21",
    "FG_MUTED": "#50565e",
    "FG_DIM": "#8a9099",
    "ACCENT": "#2563d0",
    "ACCENT_HOVER": "#1f57bd",
    "ACCENT_PRESSED": "#1a4ca6",
    "ACCENT_FG": "#1f57bd",
    "ACCENT_TEXT": "#ffffff",
    "ACCENT_DISABLED": "#b9c9e6",
    "ACCENT_DISABLED_TEXT": "#f3f5f9",
    "BORDER": "#d5d8dd",
    "CONTROL_BORDER": "#7d838c",
    "CONTROL_BORDER_HOVER": "#6b7178",
    "CONTROL_BORDER_PRESSED": "#5a6068",
    "FOCUS": "#1b1d21",
    "FOCUS_ON_FILL": "#ffffff",
    "OK": "#1d7a4c",
    "WARN": "#8a5300",
    "DANGER": "#c93a48",
    "DANGER_HOVER": "#b3303d",
    "DANGER_PRESSED": "#9f2934",
    "DANGER_FG": "#b3303d",
    "DANGER_DISABLED": "#e8bcc1",
    "DANGER_DISABLED_TEXT": "#f8f0f1",
    "INFO": "#1f5fc4",
}

PALETTES = {"dark": DARK, "light": LIGHT}

# What the "theme" setting may hold. "system" follows Windows' own app mode.
THEME_CHOICES = ("system", "light", "dark")

_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"

# The active palette, read by the rest of the app as theme.BG etc. These
# start out dark and are replaced wholesale by use_palette() -- declared
# explicitly so the names (and linters) don't depend on that having run.
IS_DARK = True
BG = DARK["BG"]
BG_RAISED = DARK["BG_RAISED"]
BG_INPUT = DARK["BG_INPUT"]
BG_HOVER = DARK["BG_HOVER"]
BG_ACTIVE = DARK["BG_ACTIVE"]
FG = DARK["FG"]
FG_MUTED = DARK["FG_MUTED"]
FG_DIM = DARK["FG_DIM"]
ACCENT = DARK["ACCENT"]
ACCENT_HOVER = DARK["ACCENT_HOVER"]
ACCENT_PRESSED = DARK["ACCENT_PRESSED"]
ACCENT_FG = DARK["ACCENT_FG"]
ACCENT_TEXT = DARK["ACCENT_TEXT"]
ACCENT_DISABLED = DARK["ACCENT_DISABLED"]
ACCENT_DISABLED_TEXT = DARK["ACCENT_DISABLED_TEXT"]
BORDER = DARK["BORDER"]
CONTROL_BORDER = DARK["CONTROL_BORDER"]
CONTROL_BORDER_HOVER = DARK["CONTROL_BORDER_HOVER"]
CONTROL_BORDER_PRESSED = DARK["CONTROL_BORDER_PRESSED"]
FOCUS = DARK["FOCUS"]
FOCUS_ON_FILL = DARK["FOCUS_ON_FILL"]
OK = DARK["OK"]
WARN = DARK["WARN"]
DANGER = DARK["DANGER"]
DANGER_HOVER = DARK["DANGER_HOVER"]
DANGER_PRESSED = DARK["DANGER_PRESSED"]
DANGER_FG = DARK["DANGER_FG"]
DANGER_DISABLED = DARK["DANGER_DISABLED"]
DANGER_DISABLED_TEXT = DARK["DANGER_DISABLED_TEXT"]
INFO = DARK["INFO"]


def system_prefers_dark() -> bool:
    """Whether Windows' app mode is Dark (AppsUseLightTheme == 0).

    Anything that prevents reading it -- not Windows, the value missing on
    an older build, an unexpected type -- counts as dark, ISSControl's look
    before a light palette existed.
    """
    if sys.platform != "win32":
        return True
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except (OSError, ImportError):
        return True
    return value == 0 if isinstance(value, int) else True


def resolve_mode(choice: str) -> str:
    """'light' or 'dark' for a theme setting value; anything else means system."""
    if choice in PALETTES:
        return choice
    return "dark" if system_prefers_dark() else "light"


def use_palette(mode: str) -> None:
    """Make *mode*'s palette the active one (module-level names and LOG_COLORS)."""
    module = globals()
    module.update(PALETTES[mode])
    module["IS_DARK"] = mode == "dark"
    module["LOG_COLORS"] = _log_colors()


FONT = ("Segoe UI", 10)
FONT_BOLD = ("Segoe UI", 10, "bold")
FONT_TITLE = ("Segoe UI Semibold", 15)
FONT_SMALL = ("Segoe UI", 10)
FONT_MONO = ("Cascadia Mono", 10)

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_USE_IMMERSIVE_DARK_MODE_OLD = 19


def apply_title_bar(window: tk.Misc) -> None:
    """Ask the desktop window manager to draw this window's caption to match
    the active palette: dark for the dark palette, light otherwise.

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
        enabled = ctypes.c_int(1 if IS_DARK else 0)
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
    # .ico support is Windows-only; nothing to fall back to elsewhere.
    with contextlib.suppress(tk.TclError):
        root.iconbitmap(default=str(ICON_PATH))


def set_app_user_model_id() -> None:
    """Give the process its own taskbar identity, separate from pythonw.exe.

    Without this, Windows groups the taskbar button under the host
    executable's own identity and shows pythonw.exe's embedded icon there
    instead of the window's icon set via apply_icon() -- iconbitmap() only
    controls the title bar and Alt-Tab icon, not the taskbar button.
    """
    if sys.platform != "win32":
        return
    with contextlib.suppress(OSError, AttributeError):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Tharavol.ISSControl")


def enable_dpi_awareness() -> None:
    """Stop Windows bitmap-scaling the window into a blurry mess on high DPI."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        with contextlib.suppress(OSError, AttributeError):
            ctypes.windll.user32.SetProcessDPIAware()


def apply(root: tk.Tk, mode: str = "dark") -> ttk.Style:
    """Install *mode*'s ("dark" or "light") palette and return the style object.

    Safe to call again on a running app to switch palettes: ttk styles
    update in place. Classic Tk widgets created before the switch keep the
    colors they were created with, so their owners re-apply them.
    """
    use_palette(mode)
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
    style.configure("Heading.TLabel", background=BG, foreground=FG, font=FONT_BOLD)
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
        # Not "flat": clam's border element skips bordercolor entirely for
        # flat relief, which left plain buttons with no outline at all (a
        # white button on the light window at ~1.1:1). "raised" draws the
        # 1px bordercolor outline; lightcolor/darkcolor match the fill, so
        # no bevel shows.
        relief="raised",
        padding=(14, 8),
    )
    style.map(
        "TButton",
        # Disabled keeps the raised fill rather than dropping to BG: on a
        # card (the Update button) BG read as a hole cut in the card (#35).
        # The dimmed outline and text carry the disabled state instead.
        background=[("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        lightcolor=[("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        darkcolor=[("pressed", BG_ACTIVE), ("active", BG_HOVER)],
        foreground=[("disabled", FG_DIM)],
        bordercolor=[("disabled", BORDER), ("focus", FOCUS)],
    )

    style.configure(
        "Accent.TButton",
        background=ACCENT,
        foreground=ACCENT_TEXT,
        bordercolor=ACCENT,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
        focuscolor=FOCUS_ON_FILL,
        font=FONT_BOLD,
    )
    accent_states = [
        ("disabled", ACCENT_DISABLED),
        ("pressed", ACCENT_PRESSED),
        ("active", ACCENT_HOVER),
    ]
    style.map(
        "Accent.TButton",
        background=accent_states,
        lightcolor=accent_states,
        darkcolor=accent_states,
        foreground=[("disabled", ACCENT_DISABLED_TEXT)],
        bordercolor=[("focus", FOCUS)],
    )

    style.configure(
        "Danger.TButton",
        background=DANGER,
        foreground=ACCENT_TEXT,
        bordercolor=DANGER,
        lightcolor=DANGER,
        darkcolor=DANGER,
        focuscolor=FOCUS_ON_FILL,
        font=FONT_BOLD,
    )
    danger_states = [
        ("disabled", DANGER_DISABLED),
        ("pressed", DANGER_PRESSED),
        ("active", DANGER_HOVER),
    ]
    style.map(
        "Danger.TButton",
        background=danger_states,
        lightcolor=danger_states,
        darkcolor=danger_states,
        foreground=[("disabled", DANGER_DISABLED_TEXT)],
        bordercolor=[("focus", FOCUS)],
    )

    # A link sitting on a card (the browser-frontend URL): card background
    # in every state, accent underlined text, FG on hover (#35). The hand
    # cursor is set on the widget itself; ttk styles cannot carry one.
    style.configure(
        "Link.TButton",
        background=BG_RAISED,
        foreground=ACCENT_FG,
        bordercolor=BG_RAISED,
        lightcolor=BG_RAISED,
        darkcolor=BG_RAISED,
        font=(*FONT, "underline"),
        borderwidth=0,
        padding=(2, 2),
    )
    link_states = [("pressed", BG_RAISED), ("active", BG_RAISED)]
    style.map(
        "Link.TButton",
        background=link_states,
        lightcolor=link_states,
        darkcolor=link_states,
        foreground=[("pressed", FG), ("active", FG)],
        bordercolor=[("focus", BG_RAISED)],
    )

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


def _log_colors() -> dict[str, str]:
    """Colors used for log lines, keyed by the levels the log pane emits."""
    return {
        "info": FG,
        "step": ACCENT_FG,
        "warning": WARN,
        "error": DANGER_FG,
        "success": OK,
        "muted": FG_MUTED,
    }


LOG_COLORS = _log_colors()
