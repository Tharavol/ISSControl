"""Tooltip logic, without ever showing one: show() would map a window."""

from __future__ import annotations

from tkinter import ttk

import pytest

from isscontrol import tooltip


class _Event:
    x_root = 100
    y_root = 200


@pytest.fixture
def button(root):
    return ttk.Button(root, text="Go")


class TestTooltip:
    def test_static_text(self, button) -> None:
        assert tooltip.Tooltip(button, "Does a thing.").text() == "Does a thing."

    def test_callable_text_is_evaluated_each_time(self, button) -> None:
        state = {"reason": "first"}
        tip = tooltip.Tooltip(button, lambda: state["reason"])

        state["reason"] = "second"

        assert tip.text() == "second"

    def test_none_from_callable_means_no_text(self, button) -> None:
        assert tooltip.Tooltip(button, lambda: None).text() == ""

    def test_enter_schedules_and_leave_cancels(self, button, monkeypatch) -> None:
        shown = []
        tip = tooltip.Tooltip(button, "Hint")
        monkeypatch.setattr(tip, "show", lambda: shown.append(True))

        tip._on_enter(_Event())
        assert tip._after_id is not None

        tip._on_leave()
        assert tip._after_id is None
        assert shown == []

    def test_bindings_are_added_not_replaced(self, button) -> None:
        button.bind("<Enter>", lambda event: None)

        tooltip.Tooltip(button, "Hint")

        # Two handlers chained in one binding script.
        assert button.bind("<Enter>").count("\n") >= 1

    def test_position_stays_on_screen(self, button) -> None:
        tip = tooltip.Tooltip(button, "Hint")
        tip._pointer = (button.winfo_screenwidth() - 5, button.winfo_screenheight() - 5)

        x, y = tip._position(200, 40)

        assert x + 200 <= button.winfo_screenwidth()
        assert y + 40 <= button.winfo_screenheight()

    def test_delay_is_about_half_a_second(self) -> None:
        assert tooltip.DELAY_MS == 500

    def test_registry_finds_and_forgets_the_tooltip(self, root) -> None:
        widget = ttk.Button(root, text="Go")
        tip = tooltip.Tooltip(widget, "Hint")

        assert tooltip.tooltip_for(widget) is tip

        name = str(widget)
        widget.destroy()

        assert name not in tooltip._by_widget
