"""A card on a view's grid is as tall as what it shows: a card is not stretched to the height of the one beside it."""

import re

from nova.web import assets


def rule(css: str, selector: str) -> str:
    """What the stylesheet says for exactly this selector."""
    found = re.search(r"(?:^|[}/])\s*" + re.escape(selector) + r"\{([^}]*)\}", css)
    assert found, f"no rule for {selector}"
    return re.sub(r"\s+", "", found.group(1))


def test_a_views_rows_hold_no_height_of_their_own_and_its_cards_are_not_stretched_to_one_another():
    grid = rule(assets.CSS, ".dash-grid")
    assert "grid-auto-rows:auto" in grid and "align-items:start" in grid, grid
    assert "56px" not in grid and "stretch" not in grid, grid


def test_a_bar_has_its_label_and_its_value_on_its_own_row():
    css = assets.CSS
    assert "display:flex" in rule(css, ".bar-row") and "flex:none" in rule(css, ".bar-n")
