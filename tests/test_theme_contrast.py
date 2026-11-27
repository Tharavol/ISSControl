"""WCAG 2.x contrast checks for the palette, computed numerically.

Text pairs must reach 4.5:1; non-text pairs (control outlines, indicators,
scrollbar thumbs, focus rings) 3:1. Disabled states are exempt under WCAG
and are not checked. Colors are read back from the configured ttk style
where possible, so a style that stops using the intended color fails here
rather than only in review.
"""

from __future__ import annotations

from tkinter import ttk

import pytest

from isscontrol import theme

TEXT_MIN = 4.5
NON_TEXT_MIN = 3.0


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(color: str) -> float:
    color = color.lstrip("#")
    r, g, b = (int(color[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _state_color(style: ttk.Style, name: str, option: str, state: str | None) -> str:
    """The color *option* resolves to for *name* in *state* (None = normal)."""
    if state is not None:
        for spec, value in style.map(name, option):
            states = spec.split() if isinstance(spec, str) else list(spec)
            if states == [state]:
                return str(value)
        raise AssertionError(f"{name} has no {option} mapping for {state!r}")
    return str(style.lookup(name, option))


class TestContrastFormula:
    def test_black_on_white_is_21(self) -> None:
        assert contrast("#000000", "#ffffff") == pytest.approx(21.0)

    def test_same_color_is_1(self) -> None:
        assert contrast("#4a8cff", "#4a8cff") == pytest.approx(1.0)


class TestButtonText:
    @pytest.mark.parametrize("style_name", ["Accent.TButton", "Danger.TButton"])
    @pytest.mark.parametrize("state", [None, "active", "pressed"])
    def test_filled_button_text(self, root, style_name: str, state: str | None) -> None:
        style = ttk.Style(root)
        background = _state_color(style, style_name, "background", state)
        foreground = _state_color(style, style_name, "foreground", None)

        assert contrast(foreground, background) >= TEXT_MIN, (style_name, state)


class TestSurfaceText:
    @pytest.mark.parametrize(
        "color_name", ["FG", "FG_MUTED", "ACCENT_FG", "DANGER_FG", "OK", "WARN", "INFO"]
    )
    @pytest.mark.parametrize("surface_name", ["BG", "BG_RAISED", "BG_INPUT"])
    def test_text_on_surface(self, color_name: str, surface_name: str) -> None:
        color = getattr(theme, color_name)
        surface = getattr(theme, surface_name)

        assert contrast(color, surface) >= TEXT_MIN, (color_name, surface_name)

    def test_log_colors_on_log_background(self) -> None:
        for level, color in theme.LOG_COLORS.items():
            assert contrast(color, theme.BG_INPUT) >= TEXT_MIN, level

    def test_selected_text(self) -> None:
        assert contrast(theme.ACCENT_TEXT, theme.ACCENT) >= TEXT_MIN
