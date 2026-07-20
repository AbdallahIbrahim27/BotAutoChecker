"""Plotly figures.

Every figure passes through :func:`_style` so axes, fonts, hover labels and
margins are identical across the app — the thing that most often gives away a
dashboard as assembled rather than designed.

Plotly cannot read the page's CSS custom properties (it renders to its own
canvas), so colours come from :func:`ui.theme.chart_colors` explicitly.

**On the series colours.** The brand accent ``#C8FF00`` is deliberately *not*
the default series colour. It is the loudest thing in the palette and works on
helm.vision precisely because it covers so little of the page; a bar chart
painted in it would drown the numbers it exists to communicate. So volume —
the thing there is always most of — is carried by the calmer violet, and lime
is reserved for the *outcome* the product cares about: a reply arrived. That
gives every chart the same reading order at a glance: violet is what we did,
lime is what came back.
"""
from __future__ import annotations

from typing import Optional

import pandas as pd
import plotly.graph_objects as go

from ui import theme
from ui.analytics import PageStats
from ui.colors import DANGER, HELM
from ui.theme import PALETTE

# Semantic series roles, so a chart asks for meaning rather than a colour.
SERIES_SENT = HELM["violet"]      # outbound volume — what we did
SERIES_REPLY = HELM["lime"]       # replies — what came back (the brand accent)

# Large fills use the dimmed lime. At full strength a single dominant wedge
# covers a third of the card and turns the page acid green — exactly the
# failure the palette rule in ui/colors.py warns about. Full-strength lime is
# kept for marks that stay small: markers, thin lines, dots, badges.
FILL_REPLY = HELM["lime_dim"]
SERIES_RATE = HELM["orange"]      # derived rate lines
SERIES_IDLE = HELM["text_faint"]  # skipped / not-applicable
SERIES_FAIL = DANGER["base"]      # errors

# Health thresholds, shared by every per-page chart so a page is the same
# colour on all of them.
_GOOD, _OK = 70.0, 35.0


def health_colour(rate: float) -> str:
    """Bar/marker colour for a reply rate, on the shared thresholds."""
    return FILL_REPLY if rate >= _GOOD else SERIES_RATE if rate >= _OK else SERIES_FAIL


_HOVER = "%{y}"


def _style(fig: go.Figure, height: int = 300, legend: bool = False,
           margin: Optional[dict] = None) -> go.Figure:
    """Apply the shared visual language to *fig*."""
    c = theme.chart_colors()
    fig.update_layout(
        height=height,
        margin=margin or dict(l=8, r=8, t=8, b=8),
        paper_bgcolor=c["paper"],
        plot_bgcolor=c["plot"],
        font=dict(family=theme.FONT_STACK, size=12, color=c["text"]),
        showlegend=legend,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1,
                    font=dict(size=11), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor=c["surface"], bordercolor=c["border"],
                        font=dict(family=theme.FONT_STACK, size=12, color=c["text"])),
        hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor=c["border"],
                     tickfont=dict(size=11, color=c["muted"]))
    fig.update_yaxes(showgrid=True, gridcolor=c["grid"], zeroline=False,
                     linecolor="rgba(0,0,0,0)", tickfont=dict(size=11, color=c["muted"]))
    return fig


def _no_data(height: int = 300) -> go.Figure:
    """A figure that says so, rather than an empty axis box."""
    c = theme.chart_colors()
    fig = go.Figure()
    fig.add_annotation(text="Not enough data yet", showarrow=False,
                       font=dict(size=13, color=c["muted"]))
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=8, b=8),
                      paper_bgcolor=c["paper"], plot_bgcolor=c["plot"],
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


# ---------------------------------------------------------------------------
# 1 / 2 / 7 — per-page bars
# ---------------------------------------------------------------------------
def messages_per_page(pages: list[PageStats], height: int = 320) -> go.Figure:
    """Bar: messages sent per page."""
    active = [p for p in pages if p.sends > 0]
    if not active:
        return _no_data(height)
    active = sorted(active, key=lambda p: p.sends, reverse=True)
    fig = go.Figure(go.Bar(
        x=[p.name for p in active], y=[p.sends for p in active],
        marker=dict(color=SERIES_SENT,
                    line=dict(width=0), cornerradius=6),
        hovertemplate="<b>%{x}</b><br>%{y} sent<extra></extra>",
    ))
    fig.update_xaxes(tickangle=-30)
    return _style(fig, height, margin=dict(l=8, r=8, t=8, b=70))


def reply_rate_per_page(pages: list[PageStats], height: int = 320) -> go.Figure:
    """Bar: reply rate per page, coloured by health."""
    active = [p for p in pages if p.sends > 0]
    if not active:
        return _no_data(height)
    active = sorted(active, key=lambda p: p.reply_rate, reverse=True)
    colours = [health_colour(p.reply_rate) for p in active]
    fig = go.Figure(go.Bar(
        x=[p.name for p in active], y=[p.reply_rate for p in active],
        marker=dict(color=colours, line=dict(width=0), cornerradius=6),
        hovertemplate="<b>%{x}</b><br>%{y:.1f}% reply rate<extra></extra>",
    ))
    fig.update_yaxes(range=[0, 100], ticksuffix="%")
    fig.update_xaxes(tickangle=-30)
    return _style(fig, height, margin=dict(l=8, r=8, t=8, b=70))


def top_pages(pages: list[PageStats], limit: int = 8,
              height: int = 320) -> go.Figure:
    """Horizontal bar: top performing pages by reply count."""
    active = [p for p in pages if p.replies > 0]
    if not active:
        return _no_data(height)
    top = sorted(active, key=lambda p: p.replies)[-limit:]
    fig = go.Figure(go.Bar(
        y=[p.name for p in top], x=[p.replies for p in top], orientation="h",
        marker=dict(color=FILL_REPLY, line=dict(width=0),
                    cornerradius=6),
        hovertemplate="<b>%{y}</b><br>%{x} replies<extra></extra>",
    ))
    fig.update_layout(hovermode="closest")
    return _style(fig, height, margin=dict(l=8, r=8, t=8, b=8))


# ---------------------------------------------------------------------------
# 3 / 4 / 5 — time series
# ---------------------------------------------------------------------------
def _line(daily: pd.DataFrame, column: str, colour: str, label: str,
          height: int) -> go.Figure:
    if daily.empty or daily[column].sum() == 0:
        return _no_data(height)
    fig = go.Figure(go.Scatter(
        x=daily["Date"], y=daily[column], mode="lines+markers", name=label,
        line=dict(color=colour, width=2.5, shape="spline", smoothing=0.5),
        marker=dict(size=6, color=colour,
                    line=dict(width=2, color=theme.chart_colors()["surface"])),
        fill="tozeroy", fillcolor=colour.replace(")", ",0.10)").replace("rgb", "rgba")
        if colour.startswith("rgb") else _hex_alpha(colour, 0.10),
        hovertemplate=f"<b>%{{x}}</b><br>%{{y}} {label.lower()}<extra></extra>",
    ))
    _date_axis(fig, daily)
    return _style(fig, height)


def _date_axis(fig: go.Figure, daily: pd.DataFrame) -> None:
    """Force day-granular ticks on a date axis.

    With a single day of history Plotly autoscales the range to zero width and
    falls back to microsecond ticks, so the axis reads
    "23:59:59.9995 / 00:00:00 / 00:00:00.0005" — which looks like a rendering
    fault rather than one day of data. Pinning the tick format, and widening a
    degenerate range to a full day, keeps the axis legible from the first cycle.
    """
    fig.update_xaxes(type="date", tickformat="%d %b", hoverformat="%d %b %Y")
    if daily is not None and not daily.empty and len(daily) == 1:
        day = pd.Timestamp(daily["Date"].iloc[0])
        fig.update_xaxes(
            range=[day - pd.Timedelta(hours=12), day + pd.Timedelta(hours=12)],
            tickvals=[day],
        )


def _hex_alpha(hex_colour: str, alpha: float) -> str:
    """Convert ``#rrggbb`` to an ``rgba()`` string with *alpha*."""
    h = hex_colour.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def messages_over_time(daily: pd.DataFrame, height: int = 280) -> go.Figure:
    """Line: messages sent per day."""
    return _line(daily, "Sent", SERIES_SENT, "Sent", height)


def replies_over_time(daily: pd.DataFrame, height: int = 280) -> go.Figure:
    """Line: replies received per day."""
    return _line(daily, "Replies", SERIES_REPLY, "Replies", height)


def daily_monitoring(daily: pd.DataFrame, height: int = 300) -> go.Figure:
    """Combined line: sends vs replies per day, with the reply-rate trend."""
    if daily.empty:
        return _no_data(height)
    c = theme.chart_colors()
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=daily["Date"], y=daily["Sent"], name="Sent", mode="lines+markers",
        line=dict(color=SERIES_SENT, width=2.5, shape="spline",
                  smoothing=0.5),
        marker=dict(size=5), fill="tozeroy",
        fillcolor=_hex_alpha(SERIES_SENT, 0.08),
    ))
    fig.add_trace(go.Scatter(
        x=daily["Date"], y=daily["Replies"], name="Replies", mode="lines+markers",
        line=dict(color=SERIES_REPLY, width=2.5, shape="spline",
                  smoothing=0.5),
        marker=dict(size=5), fill="tozeroy",
        fillcolor=_hex_alpha(SERIES_REPLY, 0.10),
    ))
    fig.add_trace(go.Scatter(
        x=daily["Date"], y=daily["ReplyRate"], name="Reply rate", yaxis="y2",
        mode="lines", line=dict(color=SERIES_RATE, width=1.8,
                                dash="dot"),
    ))
    fig.update_layout(
        yaxis2=dict(overlaying="y", side="right", range=[0, 100], ticksuffix="%",
                    showgrid=False, tickfont=dict(size=11, color=c["muted"])),
    )
    _date_axis(fig, daily)
    return _style(fig, height, legend=True, margin=dict(l=8, r=8, t=34, b=8))


# ---------------------------------------------------------------------------
# 6 — donut
# ---------------------------------------------------------------------------
def reply_breakdown(replies: int, no_replies: int, skipped: int = 0,
                    errors: int = 0, height: int = 300) -> go.Figure:
    """Donut: reply vs no-reply vs skipped vs error."""
    pairs = [
        ("Replied", replies, FILL_REPLY),
        ("No reply", no_replies, SERIES_RATE),
        ("Skipped", skipped, SERIES_IDLE),
        ("Errors", errors, SERIES_FAIL),
    ]
    pairs = [p for p in pairs if p[1] > 0]
    if not pairs:
        return _no_data(height)

    total = sum(p[1] for p in pairs)
    rate = replies / total * 100 if total else 0
    c = theme.chart_colors()
    fig = go.Figure(go.Pie(
        labels=[p[0] for p in pairs], values=[p[1] for p in pairs], hole=0.66,
        marker=dict(colors=[p[2] for p in pairs],
                    line=dict(color=c["surface"], width=2)),
        textinfo="none",
        hovertemplate="<b>%{label}</b><br>%{value} (%{percent})<extra></extra>",
        sort=False,
    ))
    fig.add_annotation(
        text=f"<b style='font-size:24px'>{rate:.0f}%</b><br>"
             f"<span style='font-size:11px;color:{c['muted']}'>replied</span>",
        showarrow=False, font=dict(color=c["text"], family=theme.FONT_STACK),
    )
    fig.update_layout(hovermode="closest")
    return _style(fig, height, legend=True, margin=dict(l=8, r=8, t=34, b=8))


# ---------------------------------------------------------------------------
# 8 — gauge
# ---------------------------------------------------------------------------
def success_gauge(rate: float, height: int = 280) -> go.Figure:
    """Gauge: overall reply-rate health."""
    c = theme.chart_colors()
    colour = health_colour(rate)
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=rate,
        number=dict(suffix="%", font=dict(size=34, color=c["text"],
                                          family=theme.FONT_STACK)),
        gauge=dict(
            axis=dict(range=[0, 100], tickwidth=1, tickcolor=c["muted"],
                      tickfont=dict(size=10, color=c["muted"])),
            bar=dict(color=colour, thickness=0.7),
            bgcolor="rgba(0,0,0,0)",
            borderwidth=0,
            steps=[
                dict(range=[0, 35], color=_hex_alpha(SERIES_FAIL, 0.10)),
                dict(range=[35, 70], color=_hex_alpha(SERIES_RATE, 0.10)),
                dict(range=[70, 100], color=_hex_alpha(SERIES_REPLY, 0.10)),
            ],
            threshold=dict(line=dict(color=c["muted"], width=2), thickness=0.8,
                           value=70),
        ),
    ))
    fig.update_layout(height=height, margin=dict(l=24, r=24, t=24, b=8),
                      paper_bgcolor=c["paper"], plot_bgcolor=c["plot"],
                      font=dict(family=theme.FONT_STACK, color=c["text"]))
    return fig


# ---------------------------------------------------------------------------
# 9 — heatmap
# ---------------------------------------------------------------------------
def hourly_heatmap(grid: pd.DataFrame, height: int = 300) -> go.Figure:
    """Heatmap: sends by weekday and hour."""
    if grid.empty or grid.to_numpy().sum() == 0:
        return _no_data(height)
    fig = go.Figure(go.Heatmap(
        z=grid.to_numpy(),
        x=[f"{h:02d}" for h in grid.columns],
        y=list(grid.index),
        # Violet -> lime ramp. A single-hue fade to the accent means the
        # busiest cells land on the brand colour, so the eye is drawn to peak
        # activity without a second hue entering the palette.
        colorscale=[[0.0, _hex_alpha(SERIES_SENT, 0.06)],
                    [0.45, _hex_alpha(SERIES_SENT, 0.55)],
                    [0.80, _hex_alpha(SERIES_REPLY, 0.65)],
                    [1.0, SERIES_REPLY]],
        showscale=False,
        xgap=2, ygap=2,
        hovertemplate="<b>%{y} %{x}:00</b><br>%{z} sent<extra></extra>",
    ))
    fig.update_layout(hovermode="closest")
    fig.update_yaxes(autorange="reversed")
    return _style(fig, height, margin=dict(l=8, r=8, t=8, b=8))


# ---------------------------------------------------------------------------
# Response-time distribution
# ---------------------------------------------------------------------------
def response_distribution(samples: pd.Series, height: int = 280) -> go.Figure:
    """Histogram: how long replies took to arrive."""
    if samples is None or samples.empty:
        return _no_data(height)
    fig = go.Figure(go.Histogram(
        x=samples, nbinsx=min(24, max(6, len(samples) // 3)),
        marker=dict(color=SERIES_SENT, line=dict(width=0)),
        hovertemplate="%{y} replies in %{x}s<extra></extra>",
    ))
    fig.update_layout(hovermode="closest", bargap=0.06)
    fig.update_xaxes(ticksuffix="s")
    return _style(fig, height)


# ---------------------------------------------------------------------------
# 11 — recent activity timeline
# ---------------------------------------------------------------------------
# Outcome -> (colour, legend label). Ordered so the legend reads best-to-worst.
_OUTCOME_STYLE = {
    "Reply":    (SERIES_REPLY, "Replied"),
    "No reply": (SERIES_RATE,  "No reply"),
    "Skipped":  (SERIES_IDLE,  "Skipped"),
    "Error":    (SERIES_FAIL,  "Error"),
}


def activity_timeline(history: pd.DataFrame, limit: int = 220,
                      height: int = 340) -> go.Figure:
    """Scatter: every recent attempt, page against time, coloured by outcome.

    The other charts aggregate — they answer "how much" and "how often". This
    one deliberately does not, because the failure this tool exists to catch is
    a *pattern*: one page's row going amber while its neighbours stay lime, or
    every page failing inside the same ten minutes. A daily total averages
    exactly that signal away. Plotting each attempt as a point on its page's
    own row makes an outage visible as a shape rather than a number.
    """
    if history is None or history.empty:
        return _no_data(height)

    recent = history.sort_values("Timestamp").tail(limit)
    if recent.empty:
        return _no_data(height)

    # Order rows worst-first so the pages needing attention sit at the top,
    # matching how every table and card list in the app is sorted.
    order = (recent.groupby("Page")["IsReply"].mean().sort_values().index.tolist())

    fig = go.Figure()
    for outcome, (colour, label) in _OUTCOME_STYLE.items():
        subset = recent[recent["Outcome"] == outcome]
        if subset.empty:
            continue
        fig.add_trace(go.Scatter(
            x=subset["Timestamp"], y=subset["Page"],
            mode="markers", name=label,
            marker=dict(size=9, color=colour, symbol="circle",
                        line=dict(width=1.5,
                                  color=theme.chart_colors()["surface"])),
            customdata=subset["ExecutionTime"],
            hovertemplate=("<b>%{y}</b><br>" + label
                           + "<br>%{x|%d %b %H:%M:%S}"
                           + "<br>%{customdata:.1f}s<extra></extra>"),
        ))

    if not fig.data:
        return _no_data(height)

    fig.update_layout(hovermode="closest")
    fig.update_yaxes(categoryorder="array", categoryarray=order,
                     showgrid=True, automargin=True)
    fig.update_xaxes(showgrid=False)
    return _style(fig, height, legend=True,
                  margin=dict(l=8, r=8, t=34, b=8))
