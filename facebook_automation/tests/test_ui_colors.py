"""Contrast and integrity checks for the Helm colour system.

These are real assertions, not documentation. The palette makes specific
accessibility claims — that muted text clears WCAG AA, that the light theme
substitutes a darker accent because the brand lime fails on white — and a
claim that is not tested is only an intention.
"""
from __future__ import annotations

import pytest

from ui import colors


# ---------------------------------------------------------------------------
# WCAG 2.1 relative luminance / contrast
# ---------------------------------------------------------------------------
def _srgb_to_linear(channel: float) -> float:
    return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4


def luminance(hex_colour: str) -> float:
    """WCAG relative luminance of an ``#rrggbb`` colour."""
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return (0.2126 * _srgb_to_linear(r)
            + 0.7152 * _srgb_to_linear(g)
            + 0.0722 * _srgb_to_linear(b))


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio between two ``#rrggbb`` colours (1.0 - 21.0)."""
    la, lb = luminance(a), luminance(b)
    lighter, darker = max(la, lb), min(la, lb)
    return (lighter + 0.05) / (darker + 0.05)


# ---------------------------------------------------------------------------
# Dark theme — the default, so it carries the strictest expectations
# ---------------------------------------------------------------------------
DARK_BG = colors.HELM["ink"]


@pytest.mark.parametrize("name,minimum", [
    ("text", 7.0),          # AAA body text
    ("text_muted", 4.5),    # AA body text
    ("text_subtle", 3.0),   # AA large / non-essential only
])
def test_dark_text_ramp_meets_contrast(name, minimum):
    """Each step of the text ramp clears the bar claimed for it."""
    ratio = contrast(colors.HELM[name], DARK_BG)
    assert ratio >= minimum, f"{name} is {ratio:.2f}:1 on {DARK_BG}, needs {minimum}:1"


@pytest.mark.parametrize("role", ["primary", "success", "warning", "danger", "info"])
def test_semantic_colours_are_legible_on_dark(role):
    """Every semantic accent is readable as text on the dark ground.

    Badges and KPI icons render the accent as *text*, not just as a fill, so
    3:1 (WCAG AA for large/UI text) is the floor.
    """
    ratio = contrast(colors.SEMANTIC[role]["base"], DARK_BG)
    assert ratio >= 3.0, f"{role} is only {ratio:.2f}:1 on the dark ground"


@pytest.mark.parametrize("role", ["primary", "secondary", "success", "warning", "danger"])
def test_button_label_is_legible_on_its_own_fill(role):
    """The ``on`` colour is readable against its own filled button."""
    spec = colors.SEMANTIC[role]
    ratio = contrast(spec["on"], spec["base"])
    assert ratio >= 4.5, f"{role} label is {ratio:.2f}:1 on its fill"


# ---------------------------------------------------------------------------
# Light theme — derived, and the derivation has a specific justification
# ---------------------------------------------------------------------------
def test_brand_lime_would_fail_on_white():
    """The reason light mode substitutes a darker accent.

    Pinning this stops someone "restoring brand consistency" by putting the
    measured lime back into the light theme, where it is unreadable.
    """
    assert contrast(colors.HELM["lime"], "#FFFFFF") < 2.0


def test_light_accent_passes_where_the_brand_lime_does_not():
    ratio = contrast(colors.LIGHT["accent"], colors.LIGHT["ink"])
    assert ratio >= 4.5, f"light accent is {ratio:.2f}:1 on white"


@pytest.mark.parametrize("role", ["primary", "secondary", "success",
                                  "warning", "danger", "info"])
def test_light_semantics_are_legible_as_text_on_white(role):
    """Badges render these as text, so they must pass as text."""
    ratio = contrast(colors.LIGHT_SEMANTIC[role], colors.LIGHT["ink"])
    assert ratio >= 4.5, f"light {role} is {ratio:.2f}:1 on white"


def test_light_semantics_cover_every_dark_role():
    """A role present in one theme but not the other renders as ``None``."""
    assert set(colors.LIGHT_SEMANTIC) == set(colors.SEMANTIC)


@pytest.mark.parametrize("name,minimum", [("text", 7.0), ("text_muted", 4.5)])
def test_light_text_ramp_meets_contrast(name, minimum):
    ratio = contrast(colors.LIGHT[name], colors.LIGHT["ink"])
    assert ratio >= minimum, f"light {name} is {ratio:.2f}:1"


def test_light_button_label_is_legible():
    ratio = contrast(colors.LIGHT["accent_on"], colors.LIGHT["accent"])
    assert ratio >= 4.0, f"light button label is {ratio:.2f}:1"


# ---------------------------------------------------------------------------
# Structural integrity
# ---------------------------------------------------------------------------
def test_every_semantic_role_is_complete():
    """A missing key would render as a literal ``None`` in the CSS."""
    required = {"base", "dim", "deep", "on", "tint", "ring"}
    for role, spec in colors.SEMANTIC.items():
        assert required <= set(spec), f"{role} is missing {required - set(spec)}"


def test_all_palette_hex_values_are_wellformed():
    """Guards against the kind of typo a string slice can introduce."""
    for source in (colors.HELM, colors.LIGHT, colors.DANGER):
        for key, value in source.items():
            if not value.startswith("#"):
                continue  # rgba() entries are checked separately
            assert len(value) == 7, f"{key}={value!r} is not #rrggbb"
            int(value[1:], 16)  # raises ValueError on a non-hex digit


def test_chart_sequence_is_distinct_and_visible():
    """Repeated colours in a series make two lines indistinguishable."""
    assert len(colors.CHART_SEQUENCE) == len(set(colors.CHART_SEQUENCE))
    for colour in colors.CHART_SEQUENCE:
        assert contrast(colour, DARK_BG) >= 2.5, f"{colour} is too dim to plot"


def test_chart_sequence_does_not_lead_with_the_loudest_colour():
    """Encodes the palette's central rule: lime marks intent, it does not fill.

    A one-series chart takes CHART_SEQUENCE[0]; if that were the brand lime,
    every default chart would shout.
    """
    assert colors.CHART_SEQUENCE[0] != colors.HELM["lime"]


def test_dark_ground_is_not_pure_black():
    """Pure black leaves no room to express elevation."""
    assert colors.HELM["ink"] != "#000000"
    assert luminance(colors.HELM["ink"]) > 0.0
    # ...and each surface step is genuinely lighter than the one below it.
    steps = [colors.HELM[k] for k in ("ink_deep", "ink", "surface_1", "surface_2", "surface_3")]
    lums = [luminance(s) for s in steps]
    assert lums == sorted(lums), f"surface ramp is not monotonic: {lums}"
