from __future__ import annotations

import pytest

from isscontrol import settings, settings_dialog, theme


class TestResolveMode:
    @pytest.mark.parametrize("choice", ["light", "dark"])
    def test_explicit_choice_wins(self, monkeypatch: pytest.MonkeyPatch, choice: str) -> None:
        monkeypatch.setattr(theme, "system_prefers_dark", lambda: choice == "light")

        assert theme.resolve_mode(choice) == choice

    @pytest.mark.parametrize(("prefers_dark", "expected"), [(True, "dark"), (False, "light")])
    def test_system_follows_windows(
        self, monkeypatch: pytest.MonkeyPatch, prefers_dark: bool, expected: str
    ) -> None:
        monkeypatch.setattr(theme, "system_prefers_dark", lambda: prefers_dark)

        assert theme.resolve_mode("system") == expected

    def test_unknown_choice_means_system(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(theme, "system_prefers_dark", lambda: False)

        assert theme.resolve_mode("purple") == "light"


class _FakeKey:
    def __enter__(self) -> _FakeKey:
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class TestSystemPrefersDark:
    """Reads a fake registry; the real one is never queried here."""

    @pytest.fixture
    def fake_winreg(self, monkeypatch: pytest.MonkeyPatch):
        winreg = pytest.importorskip("winreg")
        monkeypatch.setattr(theme.sys, "platform", "win32")
        monkeypatch.setattr(winreg, "OpenKey", lambda root, path: _FakeKey())
        return winreg

    @pytest.mark.parametrize(("value", "expected"), [(0, True), (1, False)])
    def test_reads_apps_use_light_theme(
        self, fake_winreg, monkeypatch, value, expected
    ) -> None:
        monkeypatch.setattr(fake_winreg, "QueryValueEx", lambda key, name: (value, 4))

        assert theme.system_prefers_dark() is expected

    def test_missing_value_counts_as_dark(self, fake_winreg, monkeypatch) -> None:
        def _missing(key, name):
            raise FileNotFoundError(name)

        monkeypatch.setattr(fake_winreg, "QueryValueEx", _missing)

        assert theme.system_prefers_dark() is True


class TestThemeChoices:
    def test_default_is_system(self) -> None:
        assert settings.DEFAULT_SETTINGS["theme"] == "system"

    def test_dialog_offers_every_choice(self) -> None:
        assert [value for _label, value in settings_dialog.THEME_OPTIONS] == list(
            theme.THEME_CHOICES
        )


class TestFonts:
    def test_no_text_smaller_than_10pt(self) -> None:
        for name in ("FONT", "FONT_BOLD", "FONT_SMALL", "FONT_MONO", "FONT_TITLE"):
            assert getattr(theme, name)[1] >= 10, name
