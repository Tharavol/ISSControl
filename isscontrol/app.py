"""The main window.

A process-status card, an install-status card, the Start/Stop pair, and a
log pane. Start/Stop drive a ManagedProcess (#5, #6); a recurring poll loop
drains its output into the log and notices when it exits on its own --
crashed, or closed from its own window -- so the UI never sits showing
"Running" for a session that has already ended (#7).

The install-status card runs an update check (#8, #9) in a background
thread on startup -- it shells out to git, which can stall or hang -- and
posts the result back through a queue the poll loop drains, since Tk is not
thread-safe to touch directly from a worker. The Update button (#10) drives
a second ManagedProcess running `pip install --upgrade`, polled the same
way as iss's own process.

Window position/size and the settings.json-only iss_path_override/iss_args
fields (#11) round-trip through `settings`: loaded in run() before the
window is placed, applied by App, and written back to disk when the window
closes.

The Settings button opens settings_dialog's SettingsDialog to edit the
connection defaults Start passes to iss (#14) and the Credential
Manager-backed password (#15); iss_launch.build_args() turns the result into
argv/stdin for start_iss().
"""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__, theme
from .iss_install import NotInstalledError
from .iss_launch import build_args
from .iss_locate import IssNotFoundError, find_iss
from .iss_update import UpdateState, UpdateStatus, UpstreamCheckError, check_for_update
from .iss_update import start_update as start_update_process
from .managed_process import ManagedProcess
from .settings import load_settings, save_settings
from .settings_dialog import describe_connection, edit_settings
from .tooltip import add_tooltip

_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)([+-]\d+)$")

# How often the poll loop drains iss's output and checks whether it's still
# running. Frequent enough that the log feels live, cheap enough to leave
# running for the lifetime of the window.
POLL_INTERVAL_MS = 400

# iss's own log formatter is "<timestamp> <LEVELNAME> <logger> | <message>"
# (see isharescreen.cli._setup_logging) -- matching it lets warnings/errors
# in its output stand out in the log pane instead of reading as plain text.
_LEVEL_RE = re.compile(r"^\S+\s+(DEBUG|INFO|WARNING|ERROR|CRITICAL)\s+\S+\s+\|")
_LEVEL_TAGS = {"WARNING": "warning", "ERROR": "error", "CRITICAL": "error"}

# What iss's browser frontend (frontend/wt/server.py) logs once its bridge
# is up -- it never opens a tab itself, only this line naming the URL to
# open by hand (see #18). Matched against the raw line, before _level_tag
# strips anything, since the URL comes after iss's own "<ts> <LEVEL> <logger>
# |" prefix.
_BROWSER_URL_RE = re.compile(r"open this URL[^:]*:\s*(\S+)")


def _invoke(button: ttk.Button) -> str:
    """Press *button* (a no-op while it is disabled) and stop the key event."""
    button.invoke()
    return "break"


def _level_tag(line: str) -> str:
    match = _LEVEL_RE.match(line)
    return _LEVEL_TAGS.get(match.group(1), "info") if match else "info"


class App(ttk.Frame):
    def __init__(self, root: tk.Tk, settings: dict) -> None:
        super().__init__(root, padding=18)
        self.root = root
        self._settings = settings
        self.pack(fill="both", expand=True)

        self._iss: ManagedProcess | None = None
        self._was_running = False
        self._stopping = False
        self._browser_url: str | None = None

        self._update_proc: ManagedProcess | None = None
        # Whether the last check found upstream ahead of the install. The
        # Update button is only enabled when this is True *and* nothing
        # else rules it out (#26) -- see _refresh_update_button().
        self._update_available = False
        # Why Update is disabled when no update is on offer, for its
        # tooltip (#31) -- set alongside the install status text.
        self._update_idle_reason = "Checking for updates..."
        self._update_results: queue.Queue[tuple[str, object]] = queue.Queue()

        self._build()
        self._poll_process()
        self._check_for_update()

    # ---- Construction -------------------------------------------------------

    def _build(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        self._build_header()
        self._build_status_cards()
        self._build_actions()
        self._build_log()

    def _build_header(self) -> None:
        header = ttk.Frame(self)
        header.grid(row=0, column=0, sticky="ew")
        header.columnconfigure(0, weight=1)

        ttk.Label(header, text="ISSControl", style="Title.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            header, text="Start/stop control for iShareScreen", style="Muted.TLabel"
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

    def _build_status_cards(self) -> None:
        panel = ttk.Frame(self)
        panel.grid(row=1, column=0, sticky="ew", pady=(16, 0))
        panel.columnconfigure(0, weight=1)

        process_card = ttk.Frame(panel, style="Card.TFrame", padding=12)
        process_card.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        process_card.columnconfigure(0, weight=1)
        ttk.Label(process_card, text="iss process", style="CardHeading.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self._process_status = ttk.Label(
            process_card, text="Not running", style="CardMuted.TLabel"
        )
        self._process_status.grid(row=1, column=0, sticky="w", pady=(4, 0))

        # Only shown for the "browser" frontend, once iss has actually
        # logged its connect URL -- that frontend never opens a tab itself
        # (see #18), so this is the only way to reach it short of the log
        # pane.
        self._browser_link = ttk.Button(
            process_card,
            style="Link.TButton",
            cursor="hand2",
            command=self._open_browser_url,
        )
        self._browser_link.grid(row=2, column=0, sticky="w", pady=(4, 0))
        self._browser_link.grid_remove()
        add_tooltip(self._browser_link, "Open iss's browser frontend in the default browser.")

        install_card = ttk.Frame(panel, style="Card.TFrame", padding=12)
        install_card.grid(row=1, column=0, sticky="ew")
        install_card.columnconfigure(0, weight=1)
        ttk.Label(install_card, text="iShareScreen install", style="CardHeading.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self._install_status = ttk.Label(
            install_card, text="Checking...", style="CardMuted.TLabel"
        )
        self._install_status.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self._update_button = ttk.Button(
            install_card,
            text="Update",
            command=self.update_iss,
            state="disabled",
        )
        self._update_button.grid(row=1, column=1, sticky="e")
        add_tooltip(self._update_button, self._update_tooltip)
        # Why Update is disabled when an update *is* available (#26) --
        # reinstalling iss underneath a live session is not safe.
        self._update_reason = ttk.Label(install_card, text="", style="CardMuted.TLabel")
        self._update_reason.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        self._update_reason.grid_remove()

        defaults_card = ttk.Frame(panel, style="Card.TFrame", padding=12)
        defaults_card.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        defaults_card.columnconfigure(0, weight=1)
        ttk.Label(defaults_card, text="Connection defaults", style="CardHeading.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self._defaults_summary = ttk.Label(
            defaults_card, text="", style="CardMuted.TLabel", justify="left"
        )
        self._defaults_summary.grid(row=1, column=0, sticky="w", pady=(4, 0))
        # Wrap to the card's actual width rather than a fixed guess -- an
        # unusually long host/user/decoder value, or the window being
        # resized, must not silently clip text past the right edge.
        defaults_card.bind(
            "<Configure>",
            lambda event: self._defaults_summary.configure(
                wraplength=max(event.width - 4, 100)
            ),
        )
        self._refresh_defaults_summary()

    def _build_actions(self) -> None:
        actions = ttk.Frame(self)
        actions.grid(row=2, column=0, sticky="ew", pady=(16, 0))

        # Underlined mnemonics (#37): Alt+S Start, Alt+O Stop, Alt+E Settings
        # -- all three begin with S, so only Start gets that letter.
        self._start_button = ttk.Button(
            actions, text="Start", underline=0, style="Accent.TButton", command=self.start_iss
        )
        self._start_button.pack(side="left")
        add_tooltip(self._start_button, self._start_tooltip)

        self._stop_button = ttk.Button(
            actions,
            text="Stop",
            underline=2,
            style="Danger.TButton",
            command=self.stop_iss,
            state="disabled",
        )
        self._stop_button.pack(side="left", padx=(8, 0))
        add_tooltip(
            self._stop_button,
            lambda: (
                "End the iss session and everything it started (Alt+O)."
                if self.is_iss_running()
                else "iss is not running."
            ),
        )

        settings_button = ttk.Button(
            actions, text="Settings...", underline=1, command=self.open_settings
        )
        settings_button.pack(side="right")
        add_tooltip(
            settings_button,
            "Edit connection defaults, the stored password, and the theme (Ctrl+,).",
        )
        self._settings_button = settings_button
        self._bind_shortcuts()

    def _bind_shortcuts(self) -> None:
        """Main-window keyboard shortcuts (#37). Each goes through the
        button's invoke(), so a disabled button's shortcut does nothing too.
        While Settings is open its grab keeps these from reaching the main
        window."""
        shortcuts = {
            "<Control-Return>": self._start_button,
            "<Control-KP_Enter>": self._start_button,
            "<Control-comma>": self._settings_button,
            "<Alt-s>": self._start_button,
            "<Alt-S>": self._start_button,
            "<Alt-o>": self._stop_button,
            "<Alt-O>": self._stop_button,
            "<Alt-e>": self._settings_button,
            "<Alt-E>": self._settings_button,
        }
        for sequence, button in shortcuts.items():
            self.root.bind(sequence, lambda _event, b=button: _invoke(b))

    def _build_log(self) -> None:
        holder = ttk.Frame(self)
        holder.grid(row=3, column=0, sticky="nsew", pady=(16, 0))
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)

        self._log = tk.Text(
            holder,
            height=12,
            wrap="word",
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            font=theme.FONT_MONO,
            padx=10,
            pady=8,
            state="disabled",
        )
        self._log.grid(row=0, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(holder, orient="vertical", command=self._log.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self._log.configure(yscrollcommand=scrollbar.set)

        self._style_log()
        # Right-click (or the Menu key / Shift+F10) opens Copy / Select all /
        # Clear / Save as... (#35). Ctrl+A selects everything, which Tk's
        # Text does not do on its own on Windows.
        for sequence in ("<Button-3>", "<App>", "<Shift-F10>"):
            self._log.bind(sequence, self._show_log_menu)
        self._log.bind("<Control-a>", lambda _event: self._select_all_log() or "break")
        self._append_log("muted", "Ready.")

    def _style_log(self) -> None:
        """Apply the active palette to the log pane and its level tags."""
        self._log.configure(
            background=theme.BG_INPUT,
            foreground=theme.FG,
            insertbackground=theme.FG,
            selectbackground=theme.ACCENT,
            selectforeground=theme.ACCENT_TEXT,
            highlightbackground=theme.CONTROL_BORDER,
            # Focused (clicked into, or tabbed to for keyboard scrolling
            # and copying): outlined like a focused entry (#30).
            highlightcolor=theme.ACCENT_FG,
        )
        for level, color in theme.LOG_COLORS.items():
            self._log.tag_configure(level, foreground=color)
        # Selection above the level tags, so selected text is drawn in
        # selectforeground rather than keeping its level color on the
        # selection fill.
        self._log.tag_raise("sel")

    # ---- Settings -----------------------------------------------------------

    def open_settings(self) -> None:
        updated = edit_settings(self.root, self._settings)
        if updated is not None:
            self._settings = updated
            self._refresh_defaults_summary()
            # Re-resolved on every save, not only when the choice changed:
            # with "Match Windows", the Windows setting itself may have
            # changed since startup.
            self.apply_theme()

    def apply_theme(self) -> None:
        """Switch to the palette the "theme" setting resolves to (#32).

        ttk widgets restyle themselves; the log's tk.Text was given explicit
        colors at creation and is updated by hand.
        """
        theme.apply(self.root, theme.resolve_mode(self._settings.get("theme", "system")))
        theme.apply_title_bar(self.root)
        self._style_log()

    def _refresh_defaults_summary(self) -> None:
        self._defaults_summary.configure(text=describe_connection(self._settings))

    # ---- Process control --------------------------------------------------

    def _find_iss(self) -> Path:
        return find_iss(override=self._settings.get("iss_path_override") or None)

    def start_iss(self) -> None:
        if self._iss is not None and self._iss.is_running():
            return
        if self.is_updating():
            # The button is disabled in this state; this guards any other
            # path in, mirroring update_iss() while iss runs.
            self._append_log("warning", "Wait for the update to finish before starting iss.")
            return
        try:
            iss_path = self._find_iss()
        except IssNotFoundError as error:
            self._append_log("error", str(error))
            messagebox.showerror("Can't find iss", str(error), parent=self.root)
            return

        args, stdin_data = build_args(self._settings)
        self._append_log("step", f"Starting {iss_path}")
        self._iss = ManagedProcess(iss_path, args, stdin_data=stdin_data)
        self._iss.start()
        self._was_running = True
        self._browser_url = None
        self._browser_link.grid_remove()
        self._set_running_state(True, pid=self._iss.pid)

    def stop_iss(self) -> None:
        if self._iss is None or not self._iss.is_running():
            return
        self._append_log("step", "Stopping iss...")
        self._stopping = True
        self._iss.stop()
        # The button/status state resets once the poll loop below observes
        # the process has actually exited, not here -- taskkill asks it to
        # die, it doesn't confirm it has.

    # ---- Update ------------------------------------------------------------

    def is_iss_running(self) -> bool:
        return self._iss is not None and self._iss.is_running()

    def is_updating(self) -> bool:
        return self._update_proc is not None and self._update_proc.is_running()

    def _start_tooltip(self) -> str:
        """The Start button's hint: what it does, or why it is disabled."""
        if self.is_iss_running():
            return "iss is already running."
        if self.is_updating():
            return "An update is running -- Start is available again once it finishes."
        return "Launch iss with the connection defaults above (Ctrl+Enter)."

    def _refresh_start_button(self) -> None:
        """Enable Start only while iss is not running and no update is
        reinstalling it underneath."""
        enabled = not self.is_iss_running() and not self.is_updating()
        self._start_button.configure(state="normal" if enabled else "disabled")

    def update_iss(self) -> None:
        if self.is_updating():
            return
        if self.is_iss_running():
            # The button is disabled in this state; this guards any other
            # path in (#26).
            self._append_log("warning", "Stop iss before updating it.")
            return
        try:
            iss_path = self._find_iss()
            self._update_proc = start_update_process(iss_path)
        except (IssNotFoundError, NotInstalledError) as error:
            self._append_log("error", str(error))
            return
        self._append_log("step", "Updating iShareScreen...")
        self._refresh_update_button()
        self._refresh_start_button()

    def _check_for_update(self) -> None:
        self._install_status.configure(
            text="Checking for updates...", style="CardMuted.TLabel"
        )
        self._update_idle_reason = "Checking for updates..."
        threading.Thread(target=self._check_for_update_worker, daemon=True).start()

    def _check_for_update_worker(self) -> None:
        try:
            iss_path = self._find_iss()
            status = check_for_update(iss_path)
        except (IssNotFoundError, NotInstalledError, UpstreamCheckError) as error:
            self._update_results.put(("error", str(error)))
            return
        self._update_results.put(("status", status))

    def _apply_update_status(self, status: UpdateStatus) -> None:
        short = status.installed.commit[:7] if status.installed.commit else None
        if status.state is UpdateState.UP_TO_DATE:
            self._install_status.configure(text=f"Up to date ({short})", style="Ok.TLabel")
            self._update_available = False
            self._update_idle_reason = "iShareScreen is already up to date."
        elif status.state is UpdateState.UPDATE_AVAILABLE:
            self._install_status.configure(
                text=f"Update available (installed {short})", style="Warn.TLabel"
            )
            self._update_available = True
        else:  # UNVERSIONED
            self._install_status.configure(
                text=f"Installed v{status.installed.version} (not a tracked git checkout)",
                style="CardMuted.TLabel",
            )
            self._update_available = False
            self._update_idle_reason = (
                "Not installed from a tracked git checkout, so there is nothing to "
                "compare against upstream."
            )
        self._refresh_update_button()

    def _update_tooltip(self) -> str:
        """The Update button's hint: what it does, or why it is disabled."""
        if self.is_updating():
            return "An update is already running."
        if not self._update_available:
            return self._update_idle_reason
        if self.is_iss_running():
            return "Stop iss first -- updating underneath a live session is unsafe."
        return "Reinstall iShareScreen from upstream into the Python environment iss uses."

    def _refresh_update_button(self) -> None:
        """Enable Update only when an update is available, no update is
        already running, and iss is not running (#26)."""
        updating = self.is_updating()
        blocked_by_session = self._update_available and self.is_iss_running()
        enabled = self._update_available and not updating and not blocked_by_session
        self._update_button.configure(state="normal" if enabled else "disabled")
        if blocked_by_session and not updating:
            self._update_reason.configure(text="Stop iss to update -- it is running now.")
            self._update_reason.grid()
        else:
            self._update_reason.grid_remove()

    def _poll_process(self) -> None:
        if self._iss is not None:
            self._drain_output(self._iss)
            running = self._iss.is_running()
            if self._was_running and not running:
                if self._stopping:
                    # A forced kill always reports a nonzero exit code, so
                    # that alone can't distinguish "we stopped it" (expected)
                    # from "it died" (worth a warning) -- the flag does.
                    self._append_log("success", "iss stopped.")
                else:
                    code = self._iss.exit_code()
                    self._append_log(
                        "info" if not code else "warning",
                        f"iss exited on its own (code {code})." if code else "iss exited.",
                    )
                self._stopping = False
                self._browser_url = None
                self._browser_link.grid_remove()
                self._set_running_state(False)
            self._was_running = running

        if self._update_proc is not None:
            self._drain_output(self._update_proc)
            if not self._update_proc.is_running():
                code = self._update_proc.exit_code()
                if code == 0:
                    self._append_log("success", "Update complete.")
                else:
                    self._append_log("error", f"Update failed (exit code {code}).")
                self._update_proc = None
                self._refresh_start_button()
                self._check_for_update()

        self._drain_update_results()
        self.after(POLL_INTERVAL_MS, self._poll_process)

    def _drain_update_results(self) -> None:
        while True:
            try:
                kind, payload = self._update_results.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                self._apply_update_status(payload)
            else:
                self._install_status.configure(text=payload, style="Warn.TLabel")
                self._update_available = False
                self._update_idle_reason = (
                    "The update check failed; the reason is shown on this card."
                )
                self._refresh_update_button()

    def _drain_output(self, proc: ManagedProcess) -> None:
        while True:
            try:
                line = proc.output.get_nowait()
            except queue.Empty:
                break
            self._append_log(_level_tag(line), line)
            if proc is self._iss and self._browser_url is None:
                match = _BROWSER_URL_RE.search(line)
                if match:
                    self._show_browser_link(match.group(1))

    def _show_browser_link(self, url: str) -> None:
        self._browser_url = url
        self._browser_link.configure(text=f"Open {url} ↗")
        self._browser_link.grid()

    def _open_browser_url(self) -> None:
        if self._browser_url:
            webbrowser.open(self._browser_url)

    def _set_running_state(self, running: bool, pid: int | None = None) -> None:
        if running:
            self._process_status.configure(text=f"Running (PID {pid})", style="Ok.TLabel")
            self._stop_button.configure(state="normal")
        else:
            self._process_status.configure(text="Not running", style="CardMuted.TLabel")
            self._stop_button.configure(state="disabled")
        self._refresh_start_button()
        self._refresh_update_button()

    def confirm_close(self) -> bool:
        """Whether the window may close now; asks first if iss is running (#26).

        Closing ISSControl does not end iss on its own -- the child keeps
        running with nothing left to stop it from -- so the choice is
        offered: Yes stops iss and closes, No closes and leaves it running,
        Cancel keeps the window open.
        """
        if not self.is_iss_running():
            return True
        answer = messagebox.askyesnocancel(
            "iss is still running",
            "An iss session is still running.\n\n"
            "Stop it before closing ISSControl?\n\n"
            "Yes: stop iss and close.  No: close and leave iss running.  "
            "Cancel: keep ISSControl open.",
            icon="warning",
            parent=self.root,
        )
        if answer is None:
            return False
        if answer:
            self.stop_iss()
        return True

    # ---- Log ------------------------------------------------------------------

    def _build_log_menu(self) -> tk.Menu:
        """A fresh context menu, so it picks up the active palette."""
        menu = tk.Menu(
            self._log,
            tearoff=False,
            background=theme.BG_RAISED,
            foreground=theme.FG,
            activebackground=theme.ACCENT,
            activeforeground=theme.ACCENT_TEXT,
            disabledforeground=theme.FG_DIM,
            borderwidth=1,
            relief="solid",
        )
        has_selection = bool(self._log.tag_ranges("sel"))
        menu.add_command(
            label="Copy",
            accelerator="Ctrl+C",
            command=self._copy_log_selection,
            state="normal" if has_selection else "disabled",
        )
        menu.add_command(
            label="Select all", accelerator="Ctrl+A", command=self._select_all_log
        )
        menu.add_separator()
        menu.add_command(label="Clear", command=self._clear_log)
        menu.add_command(label="Save as...", command=self._save_log_as)
        return menu

    def _show_log_menu(self, event: tk.Event) -> str:
        menu = self._build_log_menu()
        if event.x_root or event.y_root:
            x, y = event.x_root, event.y_root
        else:  # keyboard-invoked: open at the log's top-left corner
            x, y = self._log.winfo_rootx() + 10, self._log.winfo_rooty() + 10
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()
        return "break"

    def _copy_log_selection(self) -> None:
        if not self._log.tag_ranges("sel"):
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(self._log.get("sel.first", "sel.last"))

    def _select_all_log(self) -> None:
        self._log.tag_add("sel", "1.0", "end-1c")

    def _clear_log(self) -> None:
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")

    def _log_text(self) -> str:
        return self._log.get("1.0", "end-1c")

    def _save_log_as(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save log as",
            defaultextension=".log",
            initialfile="isscontrol.log",
            filetypes=[("Log files", "*.log"), ("Text files", "*.txt"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            Path(path).write_text(self._log_text(), encoding="utf-8")
        except OSError as error:
            messagebox.showerror("Couldn't save the log", str(error), parent=self.root)

    def _append_log(self, level: str, message: str) -> None:
        self._log.configure(state="normal")
        self._log.insert("end", message + "\n", level)
        self._log.see("end")
        self._log.configure(state="disabled")


def _initial_geometry(root: tk.Tk, settings: dict) -> str:
    """A Tk geometry string for *settings*, clamped to the current screen.

    The saved x/y can point at a monitor that is no longer connected (a
    laptop undocked since the last session, say) -- clamping rather than
    trusting it outright means the window still opens somewhere reachable
    instead of off the visible desktop.
    """
    width = min(settings["window_width"], root.winfo_screenwidth())
    height = min(settings["window_height"], root.winfo_screenheight())
    x, y = settings["window_x"], settings["window_y"]
    if x is None or y is None:
        return f"{width}x{height}"
    x = max(0, min(x, root.winfo_screenwidth() - 100))
    y = max(0, min(y, root.winfo_screenheight() - 100))
    return f"{width}x{height}+{x}+{y}"


def _save_window_geometry(root: tk.Tk, settings: dict) -> None:
    match = _GEOMETRY_RE.match(root.geometry())
    if not match:
        return
    width, height, x, y = match.groups()
    settings["window_width"] = int(width)
    settings["window_height"] = int(height)
    settings["window_x"] = int(x)
    settings["window_y"] = int(y)


def run() -> int:
    """Create the window and run until it closes."""
    theme.enable_dpi_awareness()
    theme.set_app_user_model_id()

    settings = load_settings()

    root = tk.Tk()
    root.title(f"ISSControl {__version__}")
    root.geometry(_initial_geometry(root, settings))
    root.minsize(520, 440)
    theme.apply(root, theme.resolve_mode(settings["theme"]))
    theme.apply_title_bar(root)
    theme.apply_icon(root)

    app = App(root, settings)

    def _on_close() -> None:
        if not app.confirm_close():
            return
        # Not the *settings* dict load_settings() returned above -- once
        # Settings has been opened and saved, app._settings points at a new
        # dict (open_settings() reassigns it rather than mutating this one
        # in place), and that's the copy with whatever was actually changed
        # this session. Saving the stale original here silently reverted
        # every field the Settings dialog itself had already written to
        # disk, the moment the window closed.
        _save_window_geometry(root, app._settings)
        save_settings(app._settings)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()
    return 0
