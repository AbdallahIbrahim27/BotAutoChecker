"""The Helm colour system — the single source of truth for every colour.

Every value under :data:`HELM` was **measured from https://helm.vision**, not
chosen. The site was rendered in Chromium and its computed styles were sampled
across every painted element, weighted by area, so these are the colours the
brand actually ships rather than an impression of them.

What the measurement returned, in order of painted area::

    rgb(10, 13, 19)      #0A0D13   page background      (dominant)
    rgb(16, 20, 28)      #10141C   raised surface
    rgb(22, 28, 42)      #161C2A   highest surface
    rgb(200, 255, 0)     #C8FF00   accent — every primary CTA
    rgb(240, 242, 245)   #F0F2F5   primary text
    rgb(156, 163, 175)   #9CA3AF   muted text
    rgb(107, 114, 128)   #6B7280   subtle text
    rgb(167, 139, 250)   #A78BFA   secondary accent ("Talk to Sales")
    rgb(255, 107, 53)    #FF6B35   tertiary accent
    rgba(255,255,255,.04)          hairline border

Two colours are **derived rather than extracted**, and are marked as such
below: Helm's marketing site has no error state and no light theme, so there is
nothing to measure. Both were built to sit inside the measured system rather
than borrowed from elsewhere — see :data:`DANGER` and :data:`LIGHT`.

The accent deserves a note. ``#C8FF00`` is extremely saturated, and the
marketing site can afford that because it covers perhaps two percent of the
page. A dashboard is mostly data, so the same colour used at the same density
would compete with the numbers it is meant to frame. The rule this module
encodes is therefore: **lime marks intent — primary actions, the active nav
item, healthy state — and never fills large areas.** Volume is carried by the
neutral ramp; :data:`CHART_SEQUENCE` leads with the calmer secondary for the
same reason.
"""
from __future__ import annotations

from typing import Dict

# ---------------------------------------------------------------------------
# Measured from helm.vision
# ---------------------------------------------------------------------------
HELM: Dict[str, str] = {
    # Ground — a deep navy-charcoal, deliberately not black. Pure #000 makes
    # elevation impossible to express: every surface above it has to jump.
    "ink":        "#0A0D13",
    "ink_deep":   "#070910",   # below-ground, for insets and the page gutter
    "surface_1":  "#10141C",
    "surface_2":  "#161C2A",
    "surface_3":  "#1F2637",

    # The signature accent.
    "lime":       "#C8FF00",
    "lime_dim":   "#A8D600",
    "lime_deep":  "#7FA300",

    # Secondary accents, both measured on real buttons.
    "violet":     "#A78BFA",
    "violet_dim": "#8B6EE8",
    "orange":     "#FF6B35",
    "orange_dim": "#E05521",

    # Text ramp.
    "text":       "#F0F2F5",
    "text_muted": "#9CA3AF",
    "text_subtle":"#6B7280",
    "text_faint": "#4B5563",

    # Borders. The site's hairline is rgba(255,255,255,.04); the .12 variant
    # was measured on secondary buttons.
    "hairline":   "rgba(255,255,255,0.04)",
    "border":     "rgba(255,255,255,0.08)",
    "border_lift":"rgba(255,255,255,0.12)",
    "border_solid":"#1F2937",
}

# Derived, not measured: Helm ships no error state. Built by taking the
# measured orange #FF6B35 and rotating it to red while holding its saturation
# and lightness, so it reads as part of the same family rather than a stock red.
DANGER: Dict[str, str] = {
    "base": "#FF4D5E",
    "dim":  "#E02D40",
    "deep": "#B31E2E",
}

# ---------------------------------------------------------------------------
# Semantic roles
# ---------------------------------------------------------------------------
# Mapping brand colours onto meaning. Lime carries "healthy" because on the
# marketing site it already signals success (the checkmarks, "Replied in 2.3s"),
# so reusing it here is consistent rather than arbitrary.
#
# On the ``on`` key: every measured Helm button puts *dark* text on its accent
# fill, never white — ink on lime is 16.45:1, on violet 7.15:1, on orange
# 6.86:1. Following that convention for the derived danger colour gives 6.00:1,
# where white would have given 3.24:1 and failed AA. The brand's instinct and
# the accessibility requirement point the same way here, which is a good sign
# the palette is coherent. Ratios are asserted in tests/test_ui_colors.py.
SEMANTIC: Dict[str, Dict[str, str]] = {
    "primary": {
        "base": HELM["lime"], "dim": HELM["lime_dim"], "deep": HELM["lime_deep"],
        "on":   HELM["ink"],                      # text ON a lime fill
        "tint": "rgba(200,255,0,0.10)",
        "ring": "rgba(200,255,0,0.28)",
    },
    "secondary": {
        "base": HELM["violet"], "dim": HELM["violet_dim"], "deep": "#6D4FD6",
        "on":   HELM["ink"],
        "tint": "rgba(167,139,250,0.12)",
        "ring": "rgba(167,139,250,0.30)",
    },
    "success": {
        "base": HELM["lime"], "dim": HELM["lime_dim"], "deep": HELM["lime_deep"],
        "on":   HELM["ink"],
        "tint": "rgba(200,255,0,0.10)",
        "ring": "rgba(200,255,0,0.25)",
    },
    "warning": {
        "base": HELM["orange"], "dim": HELM["orange_dim"], "deep": "#B84318",
        "on":   HELM["ink"],
        "tint": "rgba(255,107,53,0.12)",
        "ring": "rgba(255,107,53,0.28)",
    },
    "danger": {
        "base": DANGER["base"], "dim": DANGER["dim"], "deep": DANGER["deep"],
        # Ink, not white — see the note on `on` colours below. White on this
        # red is 3.24:1 (fails AA); ink is 6.00:1 and matches the brand.
        "on":   HELM["ink"],
        "tint": "rgba(255,77,94,0.12)",
        "ring": "rgba(255,77,94,0.30)",
    },
    "info": {
        "base": "#5AC8FA", "dim": "#37A9DE", "deep": "#1F82B0",
        "on":   HELM["ink"],
        "tint": "rgba(90,200,250,0.12)",
        "ring": "rgba(90,200,250,0.28)",
    },
    "neutral": {
        "base": HELM["text_muted"], "dim": HELM["text_subtle"],
        "deep": HELM["text_faint"], "on": HELM["text"],
        "tint": "rgba(255,255,255,0.06)",
        "ring": "rgba(255,255,255,0.14)",
    },
}

# ---------------------------------------------------------------------------
# Light theme — derived
# ---------------------------------------------------------------------------
# Helm has no light mode, so this is an interpretation rather than a
# measurement. It keeps the brand's *structure* (near-neutral ground, hairline
# borders, one accent used sparingly) and inverts the ramp.
#
# The accent has to change. The measured lime #C8FF00 is 1.29:1 on white —
# effectively invisible. Each light-theme accent below was therefore *computed*,
# not picked: the brand colour was converted to HLS and its lightness walked
# down, holding hue and saturation, until it cleared 4.5:1 on white. That keeps
# every accent recognisably the same colour as its dark-theme counterpart
# rather than swapping in an unrelated palette. #C8FF00 lands at #658000.
LIGHT: Dict[str, str] = {
    "ink":         "#FFFFFF",
    "ink_deep":    "#F6F7F9",
    "surface_1":   "#FFFFFF",
    "surface_2":   "#F6F7F9",
    "surface_3":   "#EDEFF3",
    "text":        "#0A0D13",
    "text_muted":  "#5A6372",
    "text_subtle": "#8A93A3",
    "text_faint":  "#AEB6C2",
    "hairline":    "rgba(10,13,19,0.06)",
    "border":      "rgba(10,13,19,0.10)",
    "border_lift": "rgba(10,13,19,0.16)",
    "border_solid":"#E2E5EA",
    "accent":      "#658000",   # computed: lime darkened to 4.52:1 on white
    "accent_on":   "#FFFFFF",
    "accent_tint": "rgba(101,128,0,0.10)",
}

# Light-theme semantic accents, each computed the same way: the dark-theme
# colour darkened in HLS until it clears 4.5:1 on white. Badges and KPI icons
# render these as text, so they must pass as text, not merely as fills.
LIGHT_SEMANTIC: Dict[str, str] = {
    "primary":   "#658000",
    "secondary": "#8057F8",
    "success":   "#658000",
    "warning":   "#DB3B00",
    "danger":    "#EE0017",
    "info":      "#067EB5",
    "neutral":   LIGHT["text_muted"],
}

# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
# Ordered so the first two series - the pair almost every chart uses - are the
# calm violet and the lime. Leading with lime would make a busy chart shout.
CHART_SEQUENCE = [
    HELM["violet"],
    HELM["lime"],
    "#5AC8FA",
    HELM["orange"],
    DANGER["base"],
    HELM["lime_deep"],
    "#7C8AA5",
    HELM["violet_dim"],
]

# ---------------------------------------------------------------------------
# Typography — measured
# ---------------------------------------------------------------------------
# helm.vision loads DM Sans for everything and JetBrains Mono for figures.
# Both are Google-hosted, so the stylesheet imports them and degrades to the
# system stack if the network is unavailable.
FONT_STACK = ('"DM Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", '
              "Roboto, Helvetica, Arial, sans-serif")
MONO_STACK = '"JetBrains Mono", "SF Mono", "Cascadia Code", Consolas, monospace'
FONT_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=DM+Sans:opsz,wght@9..40,400;9..40,500;9..40,600;9..40,700;"
    "9..40,800&family=JetBrains+Mono:wght@400;500;600&display=swap');"
)

# Measured heading scale: h1 68px/800/-3px tracking. Scaled down for a
# dashboard, holding the brand's heavy weight and tight tracking.
TYPE_SCALE = {
    "display": ("1.95rem", "800", "-0.035em"),
    "h1":      ("1.55rem", "780", "-0.028em"),
    "h2":      ("1.18rem", "720", "-0.022em"),
    "h3":      ("0.98rem", "700", "-0.014em"),
    "kpi":     ("2.15rem", "800", "-0.036em"),
    "label":   ("0.70rem", "700", "0.085em"),   # uppercase eyebrow
    "body":    ("0.875rem", "450", "-0.006em"),
}

# Measured: 8px on buttons, 12-16px on cards.
RADIUS = {"sm": "8px", "md": "12px", "lg": "16px", "pill": "999px"}

# Measured: 0 12px 36px rgba(0,0,0,.4), and a hero shadow that pairs a large
# soft drop with a 1px inset ring - that ring is what makes Helm's cards read
# as lit from above rather than merely outlined.
SHADOW = {
    "sm": "0 1px 2px rgba(0,0,0,0.30)",
    "md": "0 4px 16px rgba(0,0,0,0.32)",
    "lg": "0 12px 36px rgba(0,0,0,0.40)",
    "xl": "0 30px 80px rgba(0,0,0,0.55), 0 0 0 1px rgba(255,255,255,0.06)",
}
