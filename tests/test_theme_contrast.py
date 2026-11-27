"""WCAG 2.x contrast checks for the palette, computed numerically.

Text pairs must reach 4.5:1; non-text pairs (control outlines, indicators,
scrollbar thumbs, focus rings) 3:1. Disabled states are exempt under WCAG
and are not checked. Colors are read back from the configured ttk style
where possible, so a style that stops using the intended color fails here
rather than only in review.

Every check runs once per palette (#32): the module-level fixture below
applies dark, then light, to the shared withdrawn root.
"""

from __future__ import annotations

from tkinter import ttk

import pytest

from isscontrol import theme

TEXT_MIN = 4.5
NON_TEXT_MIN = 3.0


@pytest.fixture(autouse=True, params=sorted(theme.PALETTES))
def palette(request, root) -> str:
    theme.apply(root, request.param)
    yield request.param
    theme.apply(root, "dark")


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
        for *spec, value in style.map(name, option):
            # Tk returns each entry either as (states..., value) or as
            # ((states...), value) depending on the Python/Tk version.
            states = [
                s for part in spec for s in (part.split() if isinstance(part, str) else part)
            ]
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


class TestNonTextContrast:
    @pytest.mark.parametrize("style_name", ["TEntry", "TCombobox", "TButton"])
    @pytest.mark.parametrize("surface_name", ["BG", "BG_RAISED"])
    def test_control_outline(self, root, style_name: str, surface_name: str) -> None:
        border = ttk.Style(root).lookup(style_name, "bordercolor")

        assert contrast(border, getattr(theme, surface_name)) >= NON_TEXT_MIN

    @pytest.mark.parametrize("option", ["upperbordercolor", "lowerbordercolor"])
    @pytest.mark.parametrize("state", [None, "selected"])
    def test_checkbox_indicator_outline(self, root, option: str, state: str | None) -> None:
        border = _state_color(ttk.Style(root), "TCheckbutton", option, state)

        assert contrast(border, theme.BG) >= NON_TEXT_MIN

    def test_checkbox_tick_on_selected_fill(self, root) -> None:
        style = ttk.Style(root)
        fill = _state_color(style, "TCheckbutton", "indicatorbackground", "selected")
        tick = style.lookup("TCheckbutton", "indicatorforeground")

        assert contrast(tick, fill) >= NON_TEXT_MIN

    @pytest.mark.parametrize("state", [None, "active", "pressed"])
    def test_scrollbar_thumb_against_trough(self, root, state: str | None) -> None:
        style = ttk.Style(root)
        thumb = _state_color(style, "Vertical.TScrollbar", "background", state)
        trough = style.lookup("Vertical.TScrollbar", "troughcolor")

        assert contrast(thumb, trough) >= NON_TEXT_MIN
        arrow = style.lookup("Vertical.TScrollbar", "arrowcolor")
        assert contrast(arrow, thumb) >= NON_TEXT_MIN

    def test_log_pane_outline(self) -> None:
        assert contrast(theme.CONTROL_BORDER, theme.BG) >= NON_TEXT_MIN


class TestFocusIndicator:
    """The focus indicator must differ at 3:1 from the fill and the surface (#30)."""

    @pytest.mark.parametrize(
        "style_name", ["TButton", "Accent.TButton", "Danger.TButton", "TCheckbutton"]
    )
    @pytest.mark.parametrize("state", [None, "active", "pressed"])
    def test_ring_against_fill(self, root, style_name: str, state: str | None) -> None:
        style = ttk.Style(root)
        ring = style.lookup(style_name, "focuscolor")
        if style_name == "TCheckbutton":
            # The checkbutton ring surrounds its label, drawn on the window.
            fill = style.lookup(style_name, "background")
        else:
            fill = _state_color(style, style_name, "background", state)

        assert contrast(ring, fill) >= NON_TEXT_MIN, (style_name, state)

    @pytest.mark.parametrize("style_name", ["TButton", "Accent.TButton", "Danger.TButton"])
    @pytest.mark.parametrize("surface_name", ["BG", "BG_RAISED"])
    def test_focused_button_outline_against_surface(
        self, root, style_name: str, surface_name: str
    ) -> None:
        border = _state_color(ttk.Style(root), style_name, "bordercolor", "focus")

        assert contrast(border, getattr(theme, surface_name)) >= NON_TEXT_MIN

    @pytest.mark.parametrize("surface_name", ["BG", "BG_RAISED"])
    def test_checkbutton_ring_against_surface(self, root, surface_name: str) -> None:
        ring = ttk.Style(root).lookup("TCheckbutton", "focuscolor")

        assert contrast(ring, getattr(theme, surface_name)) >= NON_TEXT_MIN

    @pytest.mark.parametrize("style_name", ["TEntry", "TCombobox"])
    @pytest.mark.parametrize("surface_name", ["BG", "BG_RAISED", "BG_INPUT"])
    def test_field_focus_outline(self, root, style_name: str, surface_name: str) -> None:
        border = _state_color(ttk.Style(root), style_name, "bordercolor", "focus")

        assert contrast(border, getattr(theme, surface_name)) >= NON_TEXT_MIN

    def test_buttons_use_a_solid_ring(self, root) -> None:
        # focussolid is honored from Tk 8.6.11 on; earlier Tk draws a dotted ring.
        assert str(ttk.Style(root).lookup("TButton", "focussolid")) in ("1", "True", "true")


class TestPalettes:
    def test_palettes_define_the_same_colors(self) -> None:
        assert set(theme.DARK) == set(theme.LIGHT)

    def test_apply_switches_module_colors(self, root, palette: str) -> None:
        assert theme.PALETTES[palette]["BG"] == theme.BG
        assert theme.IS_DARK is (palette == "dark")
        assert theme.LOG_COLORS["info"] == theme.PALETTES[palette]["FG"]
        assert ttk.Style(root).lookup("TFrame", "background") == theme.BG


class TestCardWidgets:
    """Link and disabled-button styling on cards (#35)."""

    @pytest.mark.parametrize("state", [None, "active"])
    def test_link_text_on_card(self, root, state: str | None) -> None:
        style = ttk.Style(root)
        foreground = _state_color(style, "Link.TButton", "foreground", state)
        background = _state_color(style, "Link.TButton", "background", state)

        assert background == theme.BG_RAISED
        assert contrast(foreground, background) >= TEXT_MIN

    def test_link_is_underlined(self, root) -> None:
        assert "underline" in str(ttk.Style(root).lookup("Link.TButton", "font"))

    def test_disabled_button_keeps_card_fill(self, root) -> None:
        style = ttk.Style(root)
        disabled = style.lookup("TButton", "background", ("disabled",))

        assert disabled == theme.BG_RAISED
