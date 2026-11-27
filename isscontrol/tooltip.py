"""A small hover tooltip shared by the main window and the Settings dialog (#31).

Tk has no tooltip widget of its own. This shows a borderless Toplevel with a
one-line hint after the pointer has rested on a widget for DELAY_MS, and
hides it again on leave, click, or key press. Colors are read from theme at
the moment the tip is shown, so it follows a palette switch without being
recreated.

The text can be a callable, evaluated each time the tip is shown -- that is
how disabled buttons explain *why* they are disabled: the callable returns
the current reason, which changes with the app's state.
"""

from __future__ import annotations

import contextlib
import tkinter as tk
from collections.abc import Callable

from . import theme

DELAY_MS = 500

# Offset from the pointer, so the tip never sits under the cursor itself.
_OFFSET_X = 12
_OFFSET_Y = 18

TextSource = str | Callable[[], str | None]

# Widget path -> its Tooltip, so callers (and tests) can find the hint
# attached to a widget without holding a reference themselves.
_by_widget: dict[str, Tooltip] = {}


class Tooltip:
    """Attach a hover hint to *widget*. Keep no reference needed: the
    bindings keep this object alive for as long as the widget exists."""

    def __init__(self, widget: tk.Misc, text: TextSource) -> None:
        self.widget = widget
        self._text = text
        self._after_id: str | None = None
        self._tip: tk.Toplevel | None = None
        self._pointer = (0, 0)

        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Motion>", self._on_motion, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_leave, add="+")
        widget.bind("<KeyPress>", self._on_leave, add="+")
        widget.bind("<Destroy>", self._on_destroy, add="+")
        _by_widget[str(widget)] = self

    def set_text(self, text: TextSource) -> None:
        self._text = text

    def text(self) -> str:
        """The text the tip would show right now; "" means show nothing."""
        value = self._text() if callable(self._text) else self._text
        return value or ""

    # ---- Events -----------------------------------------------------------

    def _on_enter(self, event: tk.Event) -> None:
        self._pointer = (event.x_root, event.y_root)
        self._cancel()
        self._after_id = self.widget.after(DELAY_MS, self.show)

    def _on_motion(self, event: tk.Event) -> None:
        self._pointer = (event.x_root, event.y_root)

    def _on_leave(self, _event: tk.Event | None = None) -> None:
        self._cancel()
        self.hide()

    def _on_destroy(self, _event: tk.Event | None = None) -> None:
        self._on_leave()
        if _by_widget.get(str(self.widget)) is self:
            del _by_widget[str(self.widget)]

    def _cancel(self) -> None:
        if self._after_id is not None:
            with contextlib.suppress(tk.TclError):  # widget already gone
                self.widget.after_cancel(self._after_id)
            self._after_id = None

    # ---- Showing ----------------------------------------------------------

    def show(self) -> None:
        self._after_id = None
        text = self.text()
        if not text or self._tip is not None or not self.widget.winfo_exists():
            return
        tip = tk.Toplevel(self.widget)
        tip.withdraw()
        tip.overrideredirect(True)
        tip.configure(background=theme.CONTROL_BORDER)
        # A 1px CONTROL_BORDER frame around a raised-surface label, so the
        # tip reads as its own surface against either palette.
        tk.Label(
            tip,
            text=text,
            justify="left",
            background=theme.BG_RAISED,
            foreground=theme.FG,
            font=theme.FONT_SMALL,
            padx=8,
            pady=4,
            wraplength=360,
        ).pack(padx=1, pady=1)
        tip.update_idletasks()
        x, y = self._position(tip.winfo_reqwidth(), tip.winfo_reqheight())
        tip.geometry(f"+{x}+{y}")
        tip.deiconify()
        tip.lift()
        self._tip = tip

    def hide(self) -> None:
        if self._tip is not None:
            with contextlib.suppress(tk.TclError):
                self._tip.destroy()
            self._tip = None

    def _position(self, width: int, height: int) -> tuple[int, int]:
        """Below-right of the pointer, kept on screen."""
        px, py = self._pointer
        screen_w = self.widget.winfo_screenwidth()
        screen_h = self.widget.winfo_screenheight()
        x = min(px + _OFFSET_X, screen_w - width - 4)
        y = py + _OFFSET_Y
        if y + height > screen_h:
            y = py - height - 4
        return max(x, 0), max(y, 0)


def add_tooltip(widget: tk.Misc, text: TextSource) -> Tooltip:
    return Tooltip(widget, text)


def tooltip_for(widget: tk.Misc) -> Tooltip | None:
    """The Tooltip attached to *widget*, if any."""
    return _by_widget.get(str(widget))
