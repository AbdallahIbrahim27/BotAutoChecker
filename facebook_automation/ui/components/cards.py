"""KPI cards, per-page analytics cards, section headings and empty states."""
from __future__ import annotations

from contextlib import contextmanager
from html import escape
from typing import Iterator, Optional, Sequence

import streamlit as st

from ui.analytics import (HEALTH_DEGRADED, HEALTH_DOWN, HEALTH_HEALTHY,
                          PageStats, format_duration, relative_time)
from ui import icons
from ui.components.badges import health_badge, platform_badge

# tone -> (text colour var, tint background). Both sides come from the same
# semantic token, so a tone can never be half-updated.
_TONES = {
    "primary":   ("var(--primary)",   "var(--primary-tint)"),
    "secondary": ("var(--secondary)", "var(--secondary-tint)"),
    "success":   ("var(--success)",   "var(--success-tint)"),
    "warning":   ("var(--warning)",   "var(--warning-tint)"),
    "danger":    ("var(--danger)",    "var(--danger-tint)"),
    "info":      ("var(--info)",      "var(--info-tint)"),
    "neutral":   ("var(--text-muted)","var(--neutral-tint)"),
}

_HEALTH_BAR = {
    HEALTH_HEALTHY: "var(--success)",
    HEALTH_DEGRADED: "var(--warning)",
    HEALTH_DOWN: "var(--danger)",
}

# Distinguishes "this metric has no trend concept" (omit the pill entirely) from
# "this metric has a trend but no baseline to compare against" (show "no prior
# data"). Collapsing the two put a meaningless pill on every static card.
NO_TREND = object()


def _icon(name: str, size: int = 16) -> str:
    """Resolve an icon name to inline SVG, passing through anything else.

    Callers used to pass a Unicode glyph directly. Those render from whatever
    font happens to carry them, so they shifted weight and baseline between
    platforms and several were simply missing on Windows. Names now resolve to
    a real SVG; an unrecognised value is still emitted verbatim so no caller
    breaks mid-migration.
    """
    svg = icons.get(name, size=size)
    return svg or escape(name)


def section(title: str, subtitle: str = "") -> None:
    """Render a section heading with an optional muted subtitle."""
    sub = f'<span class="sec-s">{escape(subtitle)}</span>' if subtitle else ""
    st.markdown(
        f'<div class="sec"><span class="sec-t">{escape(title)}</span>{sub}</div>',
        unsafe_allow_html=True,
    )


def _trend_html(delta: Optional[float], invert: bool = False) -> str:
    """Render a trend pill.

    *invert* marks metrics where a rise is bad (errors, silent pages), so the
    colour reflects whether the change is *good*, not merely whether it is up.
    """
    if delta is None:
        return '<span class="trend trend-flat">no prior data</span>'
    if abs(delta) < 0.05:
        return '<span class="trend trend-flat">→ 0%</span>'
    good = (delta < 0) if invert else (delta > 0)
    arrow = "↑" if delta > 0 else "↓"
    cls = "trend-up" if good else "trend-down"
    return f'<span class="trend {cls}">{arrow} {abs(delta):.0f}%</span>'


def kpi(
    label: str,
    value: str,
    icon: str,
    tone: str = "primary",
    subtitle: str = "",
    delta=NO_TREND,
    invert_trend: bool = False,
) -> None:
    """Render one KPI card: icon, title, large number, subtitle and trend.

    Pass *delta* only for metrics that genuinely have a period-over-period
    comparison; omit it and no trend pill is drawn.
    """
    colour, tint = _TONES.get(tone, _TONES["primary"])
    foot = "" if delta is NO_TREND else _trend_html(delta, invert_trend)
    sub = f'<span class="kpi-sub">{escape(subtitle)}</span>' if subtitle else ""
    glyph = _icon(icon)
    st.markdown(
        f"""<div class="card">
  <div class="kpi-top">
    <span class="kpi-label">{escape(label)}</span>
    <span class="kpi-ico" style="background:{tint};color:{colour}">{glyph}</span>
  </div>
  <div class="kpi-value">{escape(value)}</div>
  <div class="kpi-foot">{foot}{sub}</div>
</div>""",
        unsafe_allow_html=True,
    )


def kpi_row(cards: Sequence[dict], columns: int = 4) -> None:
    """Render *cards* in a responsive grid of *columns* per row."""
    for start in range(0, len(cards), columns):
        chunk = cards[start:start + columns]
        cols = st.columns(len(chunk), gap="medium")
        for col, spec in zip(cols, chunk):
            with col:
                kpi(**spec)


def page_card(stats: PageStats) -> None:
    """Render the dedicated analytics card for one Facebook page."""
    bar_colour = _HEALTH_BAR.get(stats.health, "var(--text-subtle)")
    width = min(100.0, max(0.0, stats.reply_rate))
    inactive = (
        '<span class="badge badge-neutral" style="margin-left:.3rem">'
        '<span class="dot"></span>Not configured</span>'
        if not stats.configured else ""
    )
    st.markdown(
        f"""<div class="card">
  <div class="pcard-h">
    <div style="min-width:0">
      <div class="pcard-n">{escape(stats.name)}</div>
      <div style="margin-top:.35rem;display:flex;gap:.3rem;flex-wrap:wrap">
        {platform_badge(stats.platform)}{health_badge(stats.health)}{inactive}</div>
    </div>
  </div>

  <div class="pcard-k">Reply rate</div>
  <div style="display:flex;align-items:center;gap:.6rem">
    <div class="bar" style="flex:1"><div class="bar-f"
         style="width:{width}%;background:{bar_colour}"></div></div>
    <span style="font-size:.85rem;font-weight:650;color:var(--text);
                 font-variant-numeric:tabular-nums">{stats.reply_rate:.0f}%</span>
  </div>

  <div class="pcard-g">
    <div class="pcard-i"><span class="pcard-v">{stats.sends}</span>
      <span class="pcard-k">Sent</span></div>
    <div class="pcard-i"><span class="pcard-v">{stats.replies}</span>
      <span class="pcard-k">Replies</span></div>
    <div class="pcard-i"><span class="pcard-v">{format_duration(stats.avg_response)}</span>
      <span class="pcard-k">Avg resp</span></div>
  </div>

  <div class="pcard-m">
    <span>Last sent&nbsp;<b style="color:var(--text)">{relative_time(stats.last_sent)}</b></span>
    <span>Last reply&nbsp;<b style="color:var(--text)">{relative_time(stats.last_reply)}</b></span>
  </div>
</div>""",
        unsafe_allow_html=True,
    )


def page_card_grid(pages: Sequence[PageStats], columns: int = 3) -> None:
    """Render page cards in a responsive grid."""
    for start in range(0, len(pages), columns):
        chunk = pages[start:start + columns]
        cols = st.columns(len(chunk), gap="medium")
        for col, stats in zip(cols, chunk):
            with col:
                page_card(stats)


@contextmanager
def surface(title: str = "", subtitle: str = "") -> Iterator[None]:
    """A card that genuinely contains the widgets rendered inside it.

    ``st.markdown('<div class="card">')`` cannot do this — Streamlit's sanitiser
    closes the div straight away, so the card renders empty and the chart or
    table appears outside it. ``st.container(border=True)`` is the only
    construct that actually wraps subsequent elements; :mod:`ui.theme` restyles
    its wrapper to match ``.card``.

    Usage::

        with cards.surface("Reply rate", "per page"):
            st.plotly_chart(figure)
    """
    # border=True is required: it is what makes Streamlit emit the wrapper node
    # that can be styled at all. With border=False there is no wrapper, so the
    # card has nothing to attach to. theme.py overrides Streamlit's own border.
    with st.container(border=True):
        # Invisible hook: theme.py selects the wrapping container via :has().
        # Streamlit's own container testid is shared with generic layout nodes,
        # so styling it directly would restyle unrelated parts of the page.
        sub = f'<div class="card-sub">{escape(subtitle)}</div>' if subtitle else ""
        heading = f'<div class="card-title">{escape(title)}</div>{sub}' if title else ""
        st.markdown(f'<span class="card-marker"></span>{heading}',
                    unsafe_allow_html=True)
        yield


def chart_card(title: str, subtitle: str, figure) -> None:
    """Render one titled Plotly figure inside a card."""
    with surface(title, subtitle):
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})


def empty_state(title: str, subtitle: str = "", icon: str = "info") -> None:
    """Render a styled empty state instead of a blank area."""
    sub = f'<div class="empty-s">{escape(subtitle)}</div>' if subtitle else ""
    st.markdown(
        f"""<div class="empty">
  <div class="empty-ico">{_icon(icon, 22)}</div>
  <div class="empty-t">{escape(title)}</div>
  {sub}
</div>""",
        unsafe_allow_html=True,
    )


def skeleton(height: int = 90, count: int = 1) -> None:
    """Render shimmer placeholders while data loads."""
    blocks = "".join(
        f'<div class="skel" style="height:{height}px;margin-bottom:.7rem"></div>'
        for _ in range(count)
    )
    st.markdown(blocks, unsafe_allow_html=True)


def info_card(title: str, body: str, icon: str = "i", tone: str = "primary") -> None:
    """A compact card for explanatory copy."""
    colour, tint = _TONES.get(tone, _TONES["primary"])
    st.markdown(
        f"""<div class="card" style="display:flex;gap:.85rem;align-items:flex-start">
  <span class="kpi-ico" style="background:{tint};color:{colour}">{_icon(icon)}</span>
  <div style="min-width:0">
    <div style="font-size:.88rem;font-weight:620;color:var(--text);
                margin-bottom:.2rem">{escape(title)}</div>
    <div style="font-size:.82rem;color:var(--text-muted);line-height:1.6">{body}</div>
  </div>
</div>""",
        unsafe_allow_html=True,
    )
