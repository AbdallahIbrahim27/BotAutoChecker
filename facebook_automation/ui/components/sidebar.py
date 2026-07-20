"""Sidebar navigation and runner status.

Uses ``streamlit-option-menu`` for the nav list because it gives a genuinely
highlighted active item with icons — the one thing Streamlit's own widgets
cannot express. Everything around it is styled from the shared tokens so the
component does not read as bolted on.
"""
from __future__ import annotations

from typing import List, Tuple

import streamlit as st
from streamlit_option_menu import option_menu

from ui.colors import HELM, LIGHT, LIGHT_SEMANTIC, SEMANTIC
from ui.components.badges import badge

# (label, bootstrap icon name)
NAV_ITEMS: List[Tuple[str, str]] = [
    ("Dashboard", "grid-1x2-fill"),
    ("Send Messages", "send-fill"),
    ("Received Replies", "chat-left-text-fill"),
    ("Pages", "collection-fill"),
    ("Analytics", "graph-up-arrow"),
    ("Settings", "gear-fill"),
    ("Logs", "journal-text"),
]


def _menu_styles(dark: bool) -> dict:
    """Style overrides so the nav matches the app's design tokens.

    The component renders in its own iframe, so it cannot read the page's CSS
    custom properties — "transparent" here still shows the iframe's own white
    default. Every colour therefore has to be passed in explicitly, resolved
    from the same palette the stylesheet uses so the two cannot drift.
    """
    if dark:
        surface = HELM["ink_deep"]
        text = HELM["text_muted"]
        hover = HELM["surface_2"]
        accent = SEMANTIC["primary"]["base"]
        on_accent = SEMANTIC["primary"]["on"]
        ring = "rgba(200,255,0,.22)"
    else:
        surface = LIGHT["ink_deep"]
        text = LIGHT["text_muted"]
        hover = LIGHT["surface_3"]
        accent = LIGHT_SEMANTIC["primary"]
        on_accent = LIGHT["accent_on"]
        ring = "rgba(101,128,0,.22)"

    return {
        "container": {"padding": "0", "background-color": surface},
        "icon": {"font-size": "0.92rem"},
        "nav-link": {
            "font-size": "0.845rem",
            "font-weight": "560",
            "letter-spacing": "-0.008em",
            "color": text,
            "padding": "0.56rem 0.75rem",
            "margin": "0.13rem 0",
            "border-radius": "8px",
            "--hover-color": hover,
        },
        "nav-link-selected": {
            "background-color": accent,
            "color": on_accent,
            "font-weight": "700",
            "box-shadow": f"0 2px 10px {ring}",
        },
    }


def render(active: str, dark: bool, running: bool, version: str = "2.0.0",
           active_pages: int = 0) -> str:
    """Render the sidebar and return the selected nav label."""
    with st.sidebar:
        st.markdown(
            """<div class="sb-brand">
  <div class="sb-mark">H</div>
  <div style="min-width:0">
    <div class="sb-name">BotChecker</div>
    <div class="sb-ver">by Helm</div>
  </div>
</div>""",
            unsafe_allow_html=True,
        )

        labels = [item[0] for item in NAV_ITEMS]
        selected = option_menu(
            menu_title=None,
            options=labels,
            icons=[item[1] for item in NAV_ITEMS],
            default_index=labels.index(active) if active in labels else 0,
            styles=_menu_styles(dark),
            # The key includes the theme on purpose: the component caches its
            # iframe against the key and will not re-render for a styles change
            # alone, so a theme toggle would leave the nav on the old palette.
            # Re-mounting is safe because default_index restores the selection.
            key=f"nav_{'dark' if dark else 'light'}",
        )

        # Connection status lives here as well as in the header, so it stays
        # visible on every screen even once the header has scrolled away.
        st.markdown(
            f"""<div class="sb-status">
  <span style="color:var(--text-subtle)">Runner</span>
  {badge("monitoring" if running else "stopped")}
</div>
<div class="sb-status">
  <span style="color:var(--text-subtle)">Pages</span>
  <span style="font-family:var(--mono);font-weight:600;color:var(--text)">
    {active_pages} active</span>
</div>""",
            unsafe_allow_html=True,
        )

        st.markdown(
            f"""<div class="sb-foot">
  <div>BotChecker v{version}</div>
  <div style="color:var(--text-faint)">Messenger uptime monitoring</div>
</div>""",
            unsafe_allow_html=True,
        )
    return selected
