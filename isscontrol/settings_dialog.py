"""Settings dialog: connection defaults (#14) and the stored password (#15).

Modelled on the sibling AddOnSync project's SettingsDialog -- a modal
Toplevel that edits a copy of the settings and only writes anything back on
Save. The password field never round-trips through that dict, though: it's
read from and written straight to Windows Credential Manager via
iss_credentials, keyed by whatever host/user is showing at the time, and is
otherwise left blank on open so a stored password is never redisplayed in
plain text.

Resolution, Display scale, and Decoder are dropdowns rather than free text,
with the same options, labels, and defaults as isharescreen's own web
connect form (isharescreen.gui.connect._FORM) -- pulled from that form's
HTML/_DECODER_LABELS directly, not reinvented, so a value here means the
same thing it would mean typed into that form. vt-hevc444 (VideoToolbox) is
missing on purpose: it's Darwin-only decode hardware, and ISSControl only
ever runs as the Windows-side viewer.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import iss_credentials, theme
from .settings import save_settings
from .tooltip import add_tooltip

# (display label, underlying value) -- same order and wording as the web
# form's own <option> list.
RESOLUTION_OPTIONS = [
    ("Auto — track window size", "auto"),
    ("3840 x 2160 (4K UHD)", "3840x2160"),
    ("3440 x 1440 (UWQHD)", "3440x1440"),
    ("2560 x 1600 (WQXGA)", "2560x1600"),
    ("2560 x 1440 (QHD)", "2560x1440"),
    ("1920 x 1200 (WUXGA)", "1920x1200"),
    ("1920 x 1080 (FHD)", "1920x1080"),
    ("1680 x 1050 (WSXGA+)", "1680x1050"),
    ("1600 x 900 (HD+)", "1600x900"),
    ("1366 x 768 (WXGA)", "1366x768"),
    ("1280 x 720 (HD)", "1280x720"),
    ("1024 x 768 (XGA)", "1024x768"),
    ("800 x 600 (SVGA)", "800x600"),
]

SCALE_OPTIONS = [
    ("100% — smallest UI, most desktop space", "1.0"),
    ("150%", "1.5"),
    ("200% — Retina (normal UI, crisp)", "2.0"),
    ("250%", "2.5"),
    ("300% — large UI", "3.0"),
    ("350%", "3.5"),
    ("400% — largest UI", "4.0"),
]

# The web form filters this list to decoders actually available on the
# connecting machine; ISSControl doesn't probe iss's internal decoder
# registry to do the same (that's private API, not a CLI/settings surface),
# so this is the static Windows-relevant subset -- everything except
# vt-hevc444, which supported_here() never offers off Darwin anyway.
DECODER_OPTIONS = [
    ("Auto (best available)", "auto"),
    ("HEVC — Generic GPU (d3d11va / vaapi / cuda)", "libav-hevc444"),
    ("HEVC — Intel Quick Sync", "qsv-hevc444"),
    ("HEVC — Software (CPU)", "libav-hevc444-sw"),
    ("H.264", "libav-avc420"),
]

# iss's own default is "browser" -- ISSControl defaults to "desktop" instead
# since it opens a real window on its own, rather than iss just logging a
# URL that has to be opened by hand (see #18).
FRONTEND_OPTIONS = [
    ("Native window (opens automatically)", "desktop"),
    ("Browser tab (Start shows a link to open)", "browser"),
]

THEME_OPTIONS = [
    ("Match Windows", "system"),
    ("Light", "light"),
    ("Dark", "dark"),
]


# Short forms for the main window's summary card -- deliberately not the
# same strings as the dropdowns above, which spell things out for someone
# picking a value for the first time ("200% -- Retina (normal UI, crisp)").
# On the card that explanatory text just crowds out the numbers that
# actually change per-connection, so this renders the compact form instead.
_FRONTEND_SHORT = {"desktop": "Native window", "browser": "Browser tab"}


def _scale_label(value: str) -> str:
    try:
        return f"{float(value) * 100:.0f}%"
    except ValueError:
        return value


def describe_connection(settings: dict) -> str:
    """A one-glance summary of the connection defaults Start will use, for
    the main window so they're visible without opening Settings. Never
    includes the password (#15's whole point was keeping it out of anything
    that isn't Credential Manager)."""
    host = settings.get("host") or "(not set)"
    user = settings.get("user") or "(not set)"
    frontend = _FRONTEND_SHORT.get(settings.get("frontend", "desktop"), "Native window")

    advertise = (settings.get("advertise") or "auto").strip() or "auto"
    resolution = "Auto" if advertise.lower() == "auto" else advertise
    scale = _scale_label((settings.get("hidpi") or "2.0").strip() or "2.0")

    decoder = (settings.get("decoder") or "auto").strip() or "auto"
    decoder_label = "Auto" if decoder.lower() == "auto" else decoder

    audio = "on" if settings.get("audio", True) else "off"
    curtain = "on" if settings.get("curtain", True) else "off"

    return (
        f"{host}  ·  {user}  ·  {frontend}\n"
        f"{resolution}  ·  {scale}  ·  {decoder_label}  ·  audio {audio}  ·  curtain {curtain}"
    )


# Room left for the taskbar below the dialog and its title bar above, at
# 100% display scaling; both grow with scaling, so screen_margin() scales it.
SCREEN_MARGIN = 120
MIN_DIALOG_HEIGHT = 260


def screen_margin(tk_scaling: float) -> int:
    """SCREEN_MARGIN scaled by the display scaling Tk reports (pixels per
    point; 96 dpi / 72 = 100%)."""
    return int(SCREEN_MARGIN * max(1.0, tk_scaling / (96 / 72)))


def fit_height(content_height: int, screen_height: int, margin: int = SCREEN_MARGIN) -> int:
    """The dialog height for *content_height* on a *screen_height* screen:
    the full content when it fits, otherwise the screen minus *margin*, with
    the body scrolling to make up the difference."""
    available = max(screen_height - margin, MIN_DIALOG_HEIGHT)
    return min(content_height, available)


class SettingsDialog(tk.Toplevel):
    """Modal editor for the connection defaults. Returns the new settings dict, or None."""

    def __init__(self, parent: tk.Misc, settings: dict) -> None:
        super().__init__(parent)
        self.result: dict | None = None
        self._settings = settings

        self.title("ISSControl Settings")
        self.configure(background=theme.BG)
        self.resizable(True, True)
        self.transient(parent)

        self._host = tk.StringVar(value=settings.get("host", ""))
        self._user = tk.StringVar(value=settings.get("user", ""))
        self._password = tk.StringVar(value="")
        self._frontend = tk.StringVar(value=settings.get("frontend", "desktop"))
        self._advertise = tk.StringVar(value=settings.get("advertise", "auto"))
        self._hidpi = tk.StringVar(value=settings.get("hidpi", "2.0"))
        self._decoder = tk.StringVar(value=settings.get("decoder", "auto"))
        self._audio = tk.BooleanVar(value=settings.get("audio", True))
        self._curtain = tk.BooleanVar(value=settings.get("curtain", True))
        self._theme = tk.StringVar(value=settings.get("theme", "system"))
        # The (host, user) pair "Clear stored password" was pressed for, or
        # None. Clearing is deferred to Save (#24) so Cancel leaves the stored
        # credential exactly as it was.
        self._clear_target: tuple[str, str] | None = None

        self._build()
        theme.apply_title_bar(self)

        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<Escape>", lambda _event: self._cancel())
        self.bind("<Return>", self._on_return)
        self.bind("<KP_Enter>", self._on_return)
        self.grab_set()
        self._center_on(parent)

    # ---- Construction ---------------------------------------------------

    def _build(self) -> None:
        # Save/Cancel are packed first, against the bottom edge and outside
        # the scrolled body, so they stay visible however short the dialog
        # has to be on a small or highly scaled screen (#27).
        buttons = ttk.Frame(self, padding=(20, 12, 20, 16))
        buttons.pack(side="bottom", fill="x")
        ttk.Button(buttons, text="Save", style="Accent.TButton", command=self._save).pack(
            side="right"
        )
        ttk.Button(buttons, text="Cancel", command=self._cancel).pack(
            side="right", padx=(0, 8)
        )
        self._buttons = buttons
        ttk.Separator(self).pack(side="bottom", fill="x")

        holder = ttk.Frame(self)
        holder.pack(side="top", fill="both", expand=True)
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        canvas = tk.Canvas(holder, background=theme.BG, highlightthickness=0, borderwidth=0)
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scrollbar.set)
        self._canvas = canvas
        self._scrollbar = scrollbar

        outer = ttk.Frame(canvas, padding=20)
        outer.columnconfigure(1, weight=1)
        body_id = canvas.create_window(0, 0, anchor="nw", window=outer)
        self._body = outer

        def _on_body_configure(_event: tk.Event) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))
            self._update_scrollbar()

        def _on_canvas_configure(event: tk.Event) -> None:
            canvas.itemconfigure(body_id, width=event.width)
            self._update_scrollbar()

        outer.bind("<Configure>", _on_body_configure)
        canvas.bind("<Configure>", _on_canvas_configure)
        self.bind("<MouseWheel>", self._on_mousewheel)

        row = 0
        ttk.Label(outer, text="Connection defaults", style="Title.TLabel").grid(
            row=row, column=0, columnspan=2, sticky="w"
        )
        row += 1
        ttk.Label(
            outer,
            text="Applied to iss on Start, including a stored password.",
            style="Muted.TLabel",
        ).grid(row=row, column=0, columnspan=2, sticky="w", pady=(2, 0))
        row += 1

        row = self._heading_row(outer, row, "Connection")
        row = self._field_row(outer, row, "Host", self._host, "Mac hostname or IP")
        row = self._field_row(
            outer, row, "User", self._user, "macOS account", track_password=True
        )
        row = self._build_password_row(outer, row)

        row = self._heading_row(outer, row, "Display")
        row = self._combo_row(
            outer,
            row,
            "Resolution",
            self._advertise,
            RESOLUTION_OPTIONS,
            "Encoded pixel size, which sets bandwidth.",
            "The encoded pixel size = bandwidth. Display scale sets how large the "
            "UI is drawn, independently of this.",
        )
        row = self._combo_row(
            outer,
            row,
            "Display scale",
            self._hidpi,
            SCALE_OPTIONS,
            "How large the host draws its UI.",
            "Like Windows display scaling: higher means bigger text and UI. Does not "
            "change Resolution's bandwidth.",
        )
        row = self._combo_row(
            outer,
            row,
            "Theme",
            self._theme,
            THEME_OPTIONS,
            "ISSControl's own colors.",
            "Match Windows follows the light/dark app mode in Windows settings.",
        )

        row = self._heading_row(outer, row, "Session")
        row = self._combo_row(
            outer,
            row,
            "Open session in",
            self._frontend,
            FRONTEND_OPTIONS,
            "Browser tab: the main window shows a link.",
            "Native window opens iss's own window(s) as soon as it connects. Browser "
            "tab leaves opening the tab to you; the main window shows a link once iss "
            "logs the URL.",
        )
        row = self._combo_row(
            outer,
            row,
            "Decoder",
            self._decoder,
            DECODER_OPTIONS,
            "Auto picks the best available.",
            "Auto picks the best decoder for the negotiated codec. The others pin a "
            "specific path for debugging; iss falls back to Auto's choice if the one "
            "picked isn't available here.",
        )

        audio = ttk.Checkbutton(outer, text="Audio", variable=self._audio)
        audio.grid(row=row, column=0, columnspan=2, sticky="w", pady=(10, 0))
        add_tooltip(audio, "Stream the host's sound to this PC. Off passes --no-audio.")
        row += 1
        curtain = ttk.Checkbutton(
            outer,
            text="Curtain (blank the host's physical screen while sharing)",
            variable=self._curtain,
        )
        curtain.grid(row=row, column=0, columnspan=2, sticky="w", pady=(4, 0))
        add_tooltip(
            curtain,
            "Keeps the Mac's own display blank while connected. Off passes --no-curtain.",
        )
        row += 1

    def _heading_row(self, parent: ttk.Frame, row: int, text: str) -> int:
        ttk.Label(parent, text=text, style="Heading.TLabel").grid(
            row=row, column=0, columnspan=2, sticky="w", pady=(16, 0)
        )
        ttk.Separator(parent).grid(
            row=row + 1, column=0, columnspan=2, sticky="ew", pady=(4, 0)
        )
        return row + 2

    def _field_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        hint: str,
        track_password: bool = False,
    ) -> int:
        ttk.Label(parent, text=label, style="TLabel").grid(
            row=row, column=0, sticky="w", pady=(8, 0)
        )
        entry = ttk.Entry(parent, textvariable=variable, width=32)
        entry.grid(row=row, column=1, sticky="ew", pady=(8, 0), padx=(10, 0))
        # Host and User are the only fields the stored password's status
        # line depends on -- retyping either should reflect what's actually
        # on file for the pair now showing, not the pair the dialog opened
        # with.
        if track_password:
            entry.bind("<KeyRelease>", lambda _event: self._refresh_password_status())
        row += 1
        ttk.Label(parent, text=hint, style="Muted.TLabel").grid(
            row=row, column=1, sticky="w", padx=(10, 0)
        )
        return row + 1

    def _combo_row(
        self,
        parent: ttk.Frame,
        row: int,
        label: str,
        variable: tk.StringVar,
        options: list[tuple[str, str]],
        hint: str,
        detail: str,
    ) -> int:
        """A readonly Combobox whose displayed labels differ from the value
        *variable* actually holds -- Tk has no native (label, value) pair
        widget, so a display-only StringVar is kept in sync with it by hand.

        *hint* is the one-line text shown under the field; the longer
        *detail* is its tooltip (#27).
        """
        label_widget = ttk.Label(parent, text=label, style="TLabel")
        label_widget.grid(row=row, column=0, sticky="w", pady=(8, 0))

        value_by_label = dict(options)
        label_by_value = {value: display for display, value in options}

        display_var = tk.StringVar(value=label_by_value.get(variable.get(), options[0][0]))
        combo = ttk.Combobox(
            parent,
            textvariable=display_var,
            values=[display for display, _value in options],
            state="readonly",
            width=30,
        )
        combo.grid(row=row, column=1, sticky="ew", pady=(8, 0), padx=(10, 0))
        # The wheel scrolls the dialog rather than silently changing the
        # value of whichever dropdown happens to be under the pointer.
        combo.bind("<MouseWheel>", lambda event: self._on_mousewheel(event) or "break")
        add_tooltip(combo, detail)
        add_tooltip(label_widget, detail)

        def _sync(*_args: object) -> None:
            variable.set(value_by_label.get(display_var.get(), variable.get()))

        display_var.trace_add("write", _sync)

        row += 1
        hint_widget = ttk.Label(parent, text=hint, style="Muted.TLabel")
        hint_widget.grid(row=row, column=1, sticky="w", padx=(10, 0))
        add_tooltip(hint_widget, detail)
        return row + 1

    # ---- Scrolling and size ---------------------------------------------

    def _body_overflows(self) -> bool:
        return self._body.winfo_reqheight() > self._canvas.winfo_height()

    def _update_scrollbar(self) -> None:
        if self._body_overflows():
            self._scrollbar.grid()
        else:
            self._scrollbar.grid_remove()
            self._canvas.yview_moveto(0)

    def _on_mousewheel(self, event: tk.Event) -> None:
        if not event.delta or not self._body_overflows():
            return
        # Windows reports multiples of 120 per notch; a precision touchpad
        # can report less, which still has to move at least one unit.
        steps = int(-event.delta / 120) or (-1 if event.delta > 0 else 1)
        self._canvas.yview_scroll(steps, "units")

    def _build_password_row(self, parent: ttk.Frame, row: int) -> int:
        ttk.Label(parent, text="Password", style="TLabel").grid(
            row=row, column=0, sticky="w", pady=(8, 0)
        )
        ttk.Entry(parent, textvariable=self._password, width=32, show="*").grid(
            row=row, column=1, sticky="ew", pady=(8, 0), padx=(10, 0)
        )
        row += 1

        self._password_status = ttk.Label(parent, text="", style="Muted.TLabel")
        self._password_status.grid(row=row, column=1, sticky="w", padx=(10, 0))
        row += 1

        clear = ttk.Button(parent, text="Clear stored password", command=self._clear_password)
        clear.grid(row=row, column=1, sticky="w", padx=(10, 0), pady=(4, 0))
        add_tooltip(
            clear,
            "Remove the password stored for this host/user when you press Save. "
            "Cancel keeps it.",
        )
        row += 1

        self._refresh_password_status()
        return row

    # ---- Behavior ---------------------------------------------------------

    def _current_pair(self) -> tuple[str, str]:
        return self._host.get().strip(), self._user.get().strip()

    def _refresh_password_status(self) -> None:
        host, user = self._current_pair()
        if self._clear_target is not None and self._clear_target == (host, user):
            text = "The stored password will be cleared on Save. Cancel keeps it."
        elif iss_credentials.get_password(host, user):
            text = "A password is stored for this host/user. Leave the field blank to keep it."
        else:
            text = (
                "No password stored. Leave the field blank to keep asking in the browser form."
            )
        self._password_status.configure(text=text)

    def _clear_password(self) -> None:
        # Only marks the credential for removal -- nothing is deleted until
        # Save, so Cancel (or closing the dialog) undoes this (#24).
        self._clear_target = self._current_pair()
        self._password.set("")
        self._refresh_password_status()

    def _on_return(self, event: tk.Event) -> str:
        """Enter saves (#25) -- unless a button has keyboard focus, in which
        case Enter activates that button, so Enter on a focused Cancel
        cancels rather than saving."""
        if isinstance(event.widget, ttk.Button):
            event.widget.invoke()
        else:
            self._save()
        return "break"

    def _save(self) -> None:
        host, user = self._current_pair()
        password = self._password.get()
        if self._clear_target is not None:
            iss_credentials.delete_password(*self._clear_target)
        if password:
            iss_credentials.set_password(host, user, password)

        self.result = {
            **self._settings,
            "host": host,
            "user": user,
            "frontend": self._frontend.get(),
            "advertise": self._advertise.get(),
            "hidpi": self._hidpi.get(),
            "decoder": self._decoder.get(),
            "audio": self._audio.get(),
            "curtain": self._curtain.get(),
            "theme": self._theme.get(),
        }
        save_settings(self.result)
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.destroy()

    def _center_on(self, parent: tk.Misc) -> None:
        """Size the dialog to its content, capped to the screen, and center it.

        The cap is what keeps Save/Cancel on screen at 125-150% scaling
        (#27): the body scrolls instead of the dialog growing past the
        bottom edge.
        """
        self.update_idletasks()
        width = self._body.winfo_reqwidth() + self._scrollbar.winfo_reqwidth()
        content = self._body.winfo_reqheight() + self._buttons.winfo_reqheight() + 2
        margin = screen_margin(float(self.tk.call("tk", "scaling")))
        height = fit_height(content, self.winfo_screenheight(), margin)
        self.minsize(min(width, 420), min(height, MIN_DIALOG_HEIGHT))
        x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
        x = max(0, min(x, self.winfo_screenwidth() - width))
        y = max(0, min(y, self.winfo_screenheight() - height - margin))
        self.geometry(f"{width}x{height}+{x}+{y}")


def edit_settings(parent: tk.Misc, settings: dict) -> dict | None:
    """Show the dialog and wait. Returns the new settings dict, or None if cancelled."""
    dialog = SettingsDialog(parent, settings)
    parent.wait_window(dialog)
    return dialog.result
