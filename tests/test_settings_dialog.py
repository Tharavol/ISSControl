from __future__ import annotations

from tkinter import ttk

import pytest

from isscontrol import iss_credentials
from isscontrol.settings import DEFAULT_SETTINGS
from isscontrol.settings_dialog import SettingsDialog, describe_connection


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
