"""Sidebar navigation.

Uses ``streamlit-option-menu`` for the nav list because it gives a genuinely
highlighted active item with icons — the one thing Streamlit's own widgets
cannot express. Everything around it is styled from the shared tokens so the
component does not look bolted on.
"""
from __future__ import annotations

from typing import List, Tuple

import streamlit as st
from streamlit_option_menu import option_menu

from ui.theme import PALETTE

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
    from the same palette the stylesheet uses.
    """
    text = PALETTE["neutral"]["300"] if dark else PALETTE["neutral"]["600"]
    hover = PALETTE["neutral"]["800"] if dark else PALETTE["neutral"]["100"]
    surface = PALETTE["neutral"]["900"] if dark else "#ffffff"
    return {
        "container": {"padding": "0", "background-color": surface},
        "icon": {"font-size": "0.95rem"},
        "nav-link": {
            "font-size": "0.86rem",
            "font-weight": "550",
            "color": text,
            "padding": "0.55rem 0.75rem",
            "margin": "0.12rem 0",
            "border-radius": "10px",
            "--hover-color": hover,
        },
        "nav-link-selected": {
            "background-color": PALETTE["primary"]["600"],
            "color": "white",
            "font-weight": "620",
            "box-shadow": "0 2px 8px rgba(79,70,229,.30)",
        },
    }


def render(active: str, dark: bool, running: bool, version: str = "1.2.0") -> str:
    """Render the sidebar and return the selected nav label."""
    with st.sidebar:
        st.markdown(
            """<div class="sb-brand">
  <div class="sb-mark">◆</div>
  <div style="min-width:0">
    <div class="sb-name">BotChecker</div>
    <div class="sb-ver">Messenger monitoring</div>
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

        st.markdown(
            f"""<div class="sb-foot">
  <div>Runner&nbsp;·&nbsp;
    <b style="color:{'var(--success-600)' if running else 'var(--text-muted)'}">
    {'active' if running else 'idle'}</b></div>
  <div>Version {version}</div>
</div>""",
            unsafe_allow_html=True,
        )
    return selected
