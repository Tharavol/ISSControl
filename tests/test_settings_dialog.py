from __future__ import annotations

from tkinter import ttk

import pytest

from isscontrol import iss_credentials, settings_dialog
from isscontrol.settings import DEFAULT_SETTINGS
from isscontrol.settings_dialog import SettingsDialog, describe_connection

# The real sizing method, saved before the headless fixture stubs it out.
_REAL_CENTER_ON = SettingsDialog._center_on


class TestDescribeConnection:
    def test_never_mentions_password(self) -> None:
        settings = {**DEFAULT_SETTINGS, "host": "mac.local", "user": "me"}

        summary = describe_connection(settings)

        assert "password" not in summary.lower()

    def test_blank_host_and_user_show_placeholder(self) -> None:
        summary = describe_connection(dict(DEFAULT_SETTINGS))

        assert "(not set)" in summary

    def test_host_and_user_appear_verbatim(self) -> None:
        settings = {**DEFAULT_SETTINGS, "host": "mac.local", "user": "me"}

        summary = describe_connection(settings)

        assert "mac.local" in summary
        assert "me" in summary

    def test_frontend_uses_dialog_labels_not_raw_value(self) -> None:
        settings = {**DEFAULT_SETTINGS, "frontend": "desktop"}

        summary = describe_connection(settings)

        assert "Native window" in summary
        assert "desktop" not in summary.lower()

    def test_unrecognized_value_falls_back_to_raw_string(self) -> None:
        settings = {**DEFAULT_SETTINGS, "decoder": "some-future-decoder"}

        summary = describe_connection(settings)

        assert "some-future-decoder" in summary

    def test_audio_and_curtain_state_are_shown(self) -> None:
        settings = {**DEFAULT_SETTINGS, "audio": False, "curtain": False}

        summary = describe_connection(settings)

        assert "audio off" in summary
        assert "curtain off" in summary


@pytest.fixture
def dialog(root, fake_keyring, headless_dialog):
    """A SettingsDialog for mac.local/me, with a password already stored."""
    fake_keyring[(iss_credentials.SERVICE_NAME, "me@mac.local")] = "stored-secret"
    settings = {**DEFAULT_SETTINGS, "host": "mac.local", "user": "me"}
    window = SettingsDialog(root, settings)
    assert window.wm_state() == "withdrawn"
    yield window
    if window.winfo_exists():
        window.destroy()


class TestClearStoredPassword:
    def test_clear_does_not_delete_immediately(self, dialog, fake_keyring) -> None:
        dialog._clear_password()

        assert iss_credentials.get_password("mac.local", "me") == "stored-secret"
        assert "cleared on Save" in dialog._password_status.cget("text")

    def test_cancel_after_clear_keeps_stored_password(self, dialog) -> None:
        dialog._clear_password()
        dialog._cancel()

        assert dialog.result is None
        assert iss_credentials.get_password("mac.local", "me") == "stored-secret"

    def test_save_after_clear_removes_it(self, dialog) -> None:
        dialog._clear_password()
        dialog._save()

        assert dialog.result is not None
        assert iss_credentials.get_password("mac.local", "me") is None

    def test_new_password_typed_after_clear_is_stored(self, dialog) -> None:
        dialog._clear_password()
        dialog._password.set("new-secret")
        dialog._save()

        assert iss_credentials.get_password("mac.local", "me") == "new-secret"

    def test_save_without_clear_keeps_stored_password(self, dialog) -> None:
        dialog._save()

        assert iss_credentials.get_password("mac.local", "me") == "stored-secret"


class _FakeEvent:
    def __init__(self, widget) -> None:
        self.widget = widget


class TestReturnKey:
    def test_return_is_bound_on_the_dialog(self, dialog) -> None:
        assert dialog.bind("<Return>")
        assert dialog.bind("<KP_Enter>")

    def test_return_in_a_field_saves(self, dialog) -> None:
        entry = next(w for w in _descendants(dialog) if isinstance(w, ttk.Entry))

        dialog._on_return(_FakeEvent(entry))

        assert dialog.result is not None

    def test_return_on_focused_cancel_cancels(self, dialog) -> None:
        cancel = next(
            w
            for w in _descendants(dialog)
            if isinstance(w, ttk.Button) and w.cget("text") == "Cancel"
        )

        dialog._on_return(_FakeEvent(cancel))

        assert dialog.result is None
        assert not dialog.winfo_exists()


def _descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from _descendants(child)


class TestLabels:
    def test_frontend_is_labelled_without_jargon(self, dialog) -> None:
        labels = [w.cget("text") for w in _descendants(dialog) if isinstance(w, ttk.Label)]

        assert "Open session in" in labels
        assert "Frontend" not in labels


class TestLayout:
    """Grouping, one-line hints and a scrollable body (#27)."""

    def test_grouped_under_headings(self, dialog) -> None:
        headings = [
            w.cget("text")
            for w in _descendants(dialog)
            if isinstance(w, ttk.Label) and str(w.cget("style")) == "Heading.TLabel"
        ]

        assert headings == ["Connection", "Display", "Session"]

    def test_hints_are_one_line(self, dialog) -> None:
        for widget in _descendants(dialog):
            if isinstance(widget, ttk.Label) and str(widget.cget("style")) == "Muted.TLabel":
                assert "\n" not in str(widget.cget("text")), widget.cget("text")

    def test_dialog_is_resizable(self, dialog) -> None:
        assert dialog.resizable() == (True, True)

    def test_save_and_cancel_are_outside_the_scrolled_body(self, dialog) -> None:
        body = set(map(str, _descendants(dialog._body)))
        buttons = [
            w
            for w in _descendants(dialog)
            if isinstance(w, ttk.Button) and w.cget("text") in ("Save", "Cancel")
        ]

        assert len(buttons) == 2
        assert not any(str(b) in body for b in buttons)

    @pytest.mark.parametrize(
        ("content", "screen", "expected"), [(500, 1080, 500), (900, 768, 648)]
    )
    def test_fit_height(self, content: int, screen: int, expected: int) -> None:
        assert settings_dialog.fit_height(content, screen) == expected

    def test_margin_grows_with_scaling(self) -> None:
        assert settings_dialog.screen_margin(96 / 72) == settings_dialog.SCREEN_MARGIN
        assert (
            settings_dialog.screen_margin(96 / 72 * 1.5) == settings_dialog.SCREEN_MARGIN * 1.5
        )

    def test_fits_1366x768_at_150_percent(self, root, dialog, monkeypatch) -> None:
        """Lays the dialog out at 150% Tk scaling on a fake 1366x768 screen.

        Only the computed geometry is checked: the dialog stays withdrawn,
        so this cannot confirm what Windows actually draws.
        """
        previous = root.tk.call("tk", "scaling")
        root.tk.call("tk", "scaling", 96 / 72 * 1.5)
        try:
            window = SettingsDialog(root, dict(DEFAULT_SETTINGS))
            monkeypatch.setattr(window, "winfo_screenheight", lambda: 768)
            monkeypatch.setattr(window, "winfo_screenwidth", lambda: 1366)

            # A withdrawn window reports 1x1 until mapped, so the requested
            # geometry string is captured instead of read back.
            requested: list[str] = []
            monkeypatch.setattr(window, "geometry", requested.append)

            _REAL_CENTER_ON(window, root)

            width, height = (int(v) for v in requested[-1].split("+")[0].split("x"))
            # The scaling Tk reads back, not the value set: Tk stores it via
            # the screen's millimetre size, so 150% can read back as ~1.497
            # (as on the CI runner), and the dialog's margin is computed from
            # what Tk reports.
            margin = settings_dialog.screen_margin(float(root.tk.call("tk", "scaling")))
            assert height + margin <= 768
            assert width <= 1366
            assert window._buttons.winfo_reqheight() < height
            assert window.wm_state() == "withdrawn"
            window.destroy()
        finally:
            root.tk.call("tk", "scaling", previous)
