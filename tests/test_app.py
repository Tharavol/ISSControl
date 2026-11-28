"""Main-window behavior, driven headlessly against a withdrawn root.

No real iss or pip process is ever started: the iss process is a fake, and
find_iss is patched to fail so the startup update check never shells out.
"""

from __future__ import annotations

import pytest

from isscontrol import app as app_module
from isscontrol.iss_install import InstalledInfo
from isscontrol.iss_locate import IssNotFoundError
from isscontrol.iss_update import UpdateState, UpdateStatus
from isscontrol.settings import DEFAULT_SETTINGS
from isscontrol.tooltip import tooltip_for


class _FakeProcess:
    """Stands in for ManagedProcess; never launches anything."""

    def __init__(self, running: bool = True) -> None:
        self.running = running
        self.stopped = False
        self.pid = 4242

    def is_running(self) -> bool:
        return self.running

    def stop(self) -> None:
        self.stopped = True


@pytest.fixture
def main_app(root, monkeypatch: pytest.MonkeyPatch):
    def _not_found(override=None):
        raise IssNotFoundError("not found (test)")

    monkeypatch.setattr(app_module, "find_iss", _not_found)
    window = app_module.App(root, dict(DEFAULT_SETTINGS))
    yield window
    window.destroy()


def _update_available() -> UpdateStatus:
    return UpdateStatus(UpdateState.UPDATE_AVAILABLE, InstalledInfo("0.1.0", "abcdef1234"))


def _run_fake_iss(main_app) -> _FakeProcess:
    proc = _FakeProcess()
    main_app._iss = proc
    main_app._set_running_state(True, pid=proc.pid)
    return proc


class TestUpdateWhileRunning:
    def test_update_enabled_when_available_and_idle(self, main_app) -> None:
        main_app._apply_update_status(_update_available())

        assert str(main_app._update_button.cget("state")) == "normal"

    def test_update_disabled_while_iss_runs(self, main_app) -> None:
        main_app._apply_update_status(_update_available())

        _run_fake_iss(main_app)

        assert str(main_app._update_button.cget("state")) == "disabled"
        assert "Stop iss" in main_app._update_reason.cget("text")
        assert main_app._update_reason.winfo_manager() == "grid"

    def test_update_reenabled_once_iss_stops(self, main_app) -> None:
        main_app._apply_update_status(_update_available())
        proc = _run_fake_iss(main_app)

        proc.running = False
        main_app._set_running_state(False)

        assert str(main_app._update_button.cget("state")) == "normal"
        assert main_app._update_reason.winfo_manager() == ""

    def test_update_iss_refuses_while_running(self, main_app, monkeypatch) -> None:
        _run_fake_iss(main_app)
        started = []
        monkeypatch.setattr(
            app_module, "start_update_process", lambda path: started.append(path)
        )

        main_app.update_iss()

        assert started == []


class TestStartWhileUpdating:
    def _start_fake_update(self, main_app, monkeypatch) -> _FakeProcess:
        update = _FakeProcess()
        monkeypatch.setattr(app_module, "find_iss", lambda override=None: "iss.exe")
        monkeypatch.setattr(app_module, "start_update_process", lambda path: update)
        main_app._apply_update_status(_update_available())
        main_app.update_iss()
        return update

    def test_start_disabled_with_a_reason_while_updating(self, main_app, monkeypatch) -> None:
        self._start_fake_update(main_app, monkeypatch)

        assert str(main_app._start_button.cget("state")) == "disabled"
        assert "update is running" in tooltip_for(main_app._start_button).text()

    def test_start_reenabled_once_the_update_finishes(self, main_app, monkeypatch) -> None:
        update = self._start_fake_update(main_app, monkeypatch)
        update.exit_code = lambda: 0
        update.output = app_module.queue.Queue()
        update.running = False
        monkeypatch.setattr(main_app, "_check_for_update", lambda: None)

        main_app._poll_process()

        assert str(main_app._start_button.cget("state")) == "normal"
        assert "Launch iss" in tooltip_for(main_app._start_button).text()

    def test_start_iss_refuses_while_updating(self, main_app, monkeypatch) -> None:
        self._start_fake_update(main_app, monkeypatch)
        launched = []
        monkeypatch.setattr(
            app_module, "ManagedProcess", lambda *a, **k: launched.append(a)
        )

        main_app.start_iss()

        assert launched == []

    def test_stopping_iss_leaves_start_disabled_while_updating(self, main_app, monkeypatch) -> None:
        self._start_fake_update(main_app, monkeypatch)

        main_app._set_running_state(False)

        assert str(main_app._start_button.cget("state")) == "disabled"


class TestConfirmClose:
    def test_closes_without_asking_when_idle(self, main_app, monkeypatch) -> None:
        asked = []
        monkeypatch.setattr(
            app_module.messagebox, "askyesnocancel", lambda *a, **k: asked.append(a)
        )

        assert main_app.confirm_close() is True
        assert asked == []

    @pytest.mark.parametrize(
        ("answer", "closes", "stops"),
        [(True, True, True), (False, True, False), (None, False, False)],
    )
    def test_live_session_asks_first(
        self, main_app, monkeypatch, answer, closes, stops
    ) -> None:
        proc = _run_fake_iss(main_app)
        monkeypatch.setattr(app_module.messagebox, "askyesnocancel", lambda *a, **k: answer)

        assert main_app.confirm_close() is closes
        assert proc.stopped is stops


class TestApplyTheme:
    def test_switching_palette_restyles_the_log(self, root, main_app, monkeypatch) -> None:
        monkeypatch.setattr(app_module.theme, "apply_title_bar", lambda window: None)
        main_app._settings["theme"] = "light"
        try:
            main_app.apply_theme()

            assert main_app._log.cget("background") == app_module.theme.LIGHT["BG_INPUT"]
            assert (
                main_app._log.tag_cget("info", "foreground") == (app_module.theme.LIGHT["FG"])
            )
        finally:
            app_module.theme.apply(root, "dark")


class TestUpdateTooltip:
    def test_explains_why_disabled_while_running(self, main_app) -> None:
        main_app._apply_update_status(_update_available())
        _run_fake_iss(main_app)

        assert "Stop iss" in main_app._update_tooltip()

    def test_explains_up_to_date(self, main_app) -> None:
        main_app._apply_update_status(
            UpdateStatus(UpdateState.UP_TO_DATE, InstalledInfo("0.1.0", "abcdef1234"))
        )

        assert "up to date" in main_app._update_tooltip()

    def test_describes_action_when_enabled(self, main_app) -> None:
        main_app._apply_update_status(_update_available())

        assert main_app._update_tooltip().startswith("Reinstall")

    def test_start_and_stop_hints_follow_state(self, main_app) -> None:
        start_tip = _tooltip_for(main_app._start_button)
        stop_tip = _tooltip_for(main_app._stop_button)
        assert "Launch" in start_tip.text()
        assert "not running" in stop_tip.text()

        _run_fake_iss(main_app)

        assert "already running" in start_tip.text()
        assert "End" in stop_tip.text()


def _tooltip_for(widget):
    tip = tooltip_for(widget)
    assert tip is not None, widget
    return tip


class TestLogMenu:
    def test_menu_entries(self, main_app) -> None:
        menu = main_app._build_log_menu()
        labels = [
            menu.entrycget(i, "label")
            for i in range(menu.index("end") + 1)
            if menu.type(i) == "command"
        ]

        assert labels == ["Copy", "Select all", "Clear", "Save as..."]

    def test_copy_disabled_without_selection(self, main_app) -> None:
        menu = main_app._build_log_menu()

        assert str(menu.entrycget(0, "state")) == "disabled"

    def test_select_all_then_copy(self, main_app, monkeypatch) -> None:
        # Never touch the real system clipboard.
        copied: list[str] = []
        monkeypatch.setattr(main_app.root, "clipboard_clear", lambda: copied.clear())
        monkeypatch.setattr(main_app.root, "clipboard_append", copied.append)
        main_app._append_log("info", "second line")

        main_app._select_all_log()
        assert str(main_app._build_log_menu().entrycget(0, "state")) == "normal"
        main_app._copy_log_selection()

        assert copied == ["Ready.\nsecond line\n"]

    def test_clear_empties_the_log(self, main_app) -> None:
        main_app._clear_log()

        assert main_app._log_text() == ""
        assert str(main_app._log.cget("state")) == "disabled"

    def test_save_as_writes_the_log(self, main_app, monkeypatch, tmp_path) -> None:
        target = tmp_path / "out.log"
        monkeypatch.setattr(
            app_module.filedialog, "asksaveasfilename", lambda **kwargs: str(target)
        )

        main_app._save_log_as()

        assert target.read_text(encoding="utf-8") == "Ready.\n"

    def test_save_as_cancelled_writes_nothing(self, main_app, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **kwargs: "")

        main_app._save_log_as()

        assert list(tmp_path.iterdir()) == []

    def test_right_click_is_bound(self, main_app) -> None:
        assert main_app._log.bind("<Button-3>")


class TestShortcuts:
    @pytest.mark.parametrize(
        "sequence", ["<Control-Return>", "<Control-comma>", "<Alt-s>", "<Alt-o>", "<Alt-e>"]
    )
    def test_bound_on_the_main_window(self, root, main_app, sequence: str) -> None:
        assert root.bind(sequence)

    def test_mnemonics_are_underlined(self, main_app) -> None:
        def underlined(button) -> str:
            return str(button.cget("text"))[int(button.cget("underline"))]

        assert underlined(main_app._start_button) == "S"
        assert underlined(main_app._stop_button) == "o"
        assert underlined(main_app._settings_button) == "e"

    def test_shortcut_respects_disabled_state(self, main_app) -> None:
        pressed = []
        main_app._stop_button.configure(command=lambda: pressed.append("stop"))

        main_app._stop_button.configure(state="disabled")
        assert app_module._invoke(main_app._stop_button) == "break"
        assert pressed == []

        main_app._stop_button.configure(state="normal")
        app_module._invoke(main_app._stop_button)
        assert pressed == ["stop"]
