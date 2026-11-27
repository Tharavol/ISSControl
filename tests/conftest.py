"""Shared fixtures for the widget-level tests.

Every Tk window these create stays withdrawn: the tests drive widgets by
calling their commands and reading their configuration, never by mapping a
window, moving the pointer, or taking focus on the real desktop.
"""

from __future__ import annotations

import tkinter as tk

import keyring.errors
import pytest

from isscontrol import iss_credentials, settings_dialog, theme


@pytest.fixture(scope="session")
def _session_root() -> tk.Tk:
    # One interpreter for the whole run: creating and destroying a Tk() per
    # test intermittently fails on Windows to re-read tk.tcl partway through
    # a run, so the root is shared and only its children are torn down.
    try:
        window = tk.Tk()
    except tk.TclError as error:  # no display available
        pytest.skip(f"Tk unavailable: {error}")
    window.withdraw()
    theme.apply(window)
    yield window
    window.destroy()


@pytest.fixture
def root(_session_root: tk.Tk) -> tk.Tk:
    """The themed, withdrawn root window, with any test-created children removed."""
    yield _session_root
    for child in _session_root.winfo_children():
        child.destroy()


@pytest.fixture
def fake_keyring(monkeypatch: pytest.MonkeyPatch) -> dict:
    """An in-memory stand-in so tests never touch the real credential store."""
    store: dict[tuple[str, str], str] = {}

    def fake_get(service: str, account: str) -> str | None:
        return store.get((service, account))

    def fake_set(service: str, account: str, password: str) -> None:
        store[(service, account)] = password

    def fake_delete(service: str, account: str) -> None:
        try:
            del store[(service, account)]
        except KeyError as error:
            raise keyring.errors.PasswordDeleteError("not found") from error

    monkeypatch.setattr(iss_credentials.keyring, "get_password", fake_get)
    monkeypatch.setattr(iss_credentials.keyring, "set_password", fake_set)
    monkeypatch.setattr(iss_credentials.keyring, "delete_password", fake_delete)
    return store


@pytest.fixture
def headless_dialog(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """Keep SettingsDialog withdrawn and off the real settings file.

    apply_dark_title_bar() is the first thing after construction that would
    let Tk map the dialog, so withdrawing there means it is never shown.
    grab_set() and centering both need a mapped window and are skipped.
    """
    monkeypatch.setattr(theme, "apply_dark_title_bar", lambda window: window.withdraw())
    monkeypatch.setattr(settings_dialog.SettingsDialog, "grab_set", lambda self: None)
    monkeypatch.setattr(
        settings_dialog.SettingsDialog, "_center_on", lambda self, parent: None
    )
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
