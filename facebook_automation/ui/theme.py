"""Design tokens and global CSS — the single source of styling truth.

Every colour, radius, shadow and spacing value used anywhere in the dashboard is
defined here. Components never hard-code a hex value; they read from
:data:`PALETTE` or use a semantic helper. That is what keeps a multi-page app
looking like one product rather than seven screens that happen to share a repo.

The palette follows the requested SaaS scale:

    primary  indigo   actions, active nav, primary series
    success  emerald  replies, healthy pages
    warning  amber    silent-but-not-yet-failed states
    danger   rose     errors, stopped, destructive actions
    neutral  slate    text, borders, surfaces

Both light and dark are defined as CSS custom properties on ``:root`` and
``[data-theme="dark"]``, so the theme toggle is a single attribute flip rather
than a re-render with different inline styles.
"""
from __future__ import annotations

from typing import Dict

import streamlit as st

# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------
PALETTE: Dict[str, Dict[str, str]] = {
    "primary": {"50": "#eef2ff", "100": "#e0e7ff", "300": "#a5b4fc",
                "500": "#6366f1", "600": "#4f46e5", "700": "#4338ca"},
    "success": {"50": "#ecfdf5", "100": "#d1fae5", "300": "#6ee7b7",
                "500": "#10b981", "600": "#059669", "700": "#047857"},
    "warning": {"50": "#fffbeb", "100": "#fef3c7", "300": "#fcd34d",
                "500": "#f59e0b", "600": "#d97706", "700": "#b45309"},
    "danger":  {"50": "#fff1f2", "100": "#ffe4e6", "300": "#fda4af",
                "500": "#f43f5e", "600": "#e11d48", "700": "#be123c"},
    "neutral": {"50": "#f8fafc", "100": "#f1f5f9", "200": "#e2e8f0",
                "300": "#cbd5e1", "400": "#94a3b8", "500": "#64748b",
                "600": "#475569", "700": "#334155", "800": "#1e293b",
                "900": "#0f172a", "950": "#020617"},
}

# Ordered series colours for charts with multiple categories.
CHART_SEQUENCE = [
    PALETTE["primary"]["500"],
    PALETTE["success"]["500"],
    PALETTE["warning"]["500"],
    PALETTE["danger"]["500"],
    "#8b5cf6",   # violet
    "#06b6d4",   # cyan
    "#ec4899",   # pink
    "#84cc16",   # lime
]

FONT_STACK = (
    '-apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", Roboto, '
    '"Helvetica Neue", Arial, sans-serif'
)
MONO_STACK = '"SF Mono", "Cascadia Code", "Consolas", "Roboto Mono", monospace'


def is_dark() -> bool:
    """Whether the dark theme is currently active."""
    return bool(st.session_state.get("dark_mode", False))


def chart_colors() -> Dict[str, str]:
    """Theme-aware colours for Plotly figures.

    Plotly renders to its own canvas and cannot inherit the page's CSS custom
    properties, so figures need these values passed in explicitly.
    """
    dark = is_dark()
    return {
        "paper": "rgba(0,0,0,0)",
        "plot": "rgba(0,0,0,0)",
        "text": PALETTE["neutral"]["300"] if dark else PALETTE["neutral"]["600"],
        "muted": PALETTE["neutral"]["500"] if dark else PALETTE["neutral"]["400"],
        "grid": "rgba(148,163,184,0.16)" if dark else "rgba(148,163,184,0.22)",
        "surface": PALETTE["neutral"]["800"] if dark else "#ffffff",
        "border": PALETTE["neutral"]["700"] if dark else PALETTE["neutral"]["200"],
    }


# ---------------------------------------------------------------------------
# Global stylesheet
# ---------------------------------------------------------------------------
def _css() -> str:
    """Return the full global stylesheet."""
    n = PALETTE["neutral"]
    p, s, w, d = (PALETTE["primary"], PALETTE["success"],
                  PALETTE["warning"], PALETTE["danger"])
    return f"""
<style>
:root {{
  --font: {FONT_STACK};
  --mono: {MONO_STACK};

  --primary-50:{p['50']};  --primary-100:{p['100']}; --primary-300:{p['300']};
  --primary-500:{p['500']}; --primary-600:{p['600']}; --primary-700:{p['700']};
  --success-50:{s['50']};  --success-100:{s['100']}; --success-500:{s['500']};
  --success-600:{s['600']};
  --warning-50:{w['50']};  --warning-100:{w['100']}; --warning-500:{w['500']};
  --warning-600:{w['600']};
  --danger-50:{d['50']};   --danger-100:{d['100']};  --danger-500:{d['500']};
  --danger-600:{d['600']};

  --bg:            {n['50']};
  --surface:       #ffffff;
  --surface-hover: {n['50']};
  --border:        {n['200']};
  --border-strong: {n['300']};
  --text:          {n['900']};
  --text-muted:    {n['500']};
  --text-subtle:   {n['400']};

  --radius-sm: 8px;
  --radius:    14px;
  --radius-lg: 18px;

  --shadow-xs: 0 1px 2px rgba(15,23,42,.05);
  --shadow-sm: 0 1px 3px rgba(15,23,42,.07), 0 1px 2px rgba(15,23,42,.04);
  --shadow:    0 4px 12px -2px rgba(15,23,42,.08), 0 2px 6px -2px rgba(15,23,42,.05);
  --shadow-lg: 0 12px 28px -6px rgba(15,23,42,.13), 0 4px 10px -4px rgba(15,23,42,.07);

  --space-2:.5rem; --space-3:.75rem; --space-4:1rem; --space-6:1.5rem;
}}

[data-theme="dark"] {{
  --bg:            {n['950']};
  --surface:       {n['900']};
  --surface-hover: {n['800']};
  --border:        {n['800']};
  --border-strong: {n['700']};
  --text:          {n['50']};
  --text-muted:    {n['400']};
  --text-subtle:   {n['500']};

  --shadow-xs: 0 1px 2px rgba(0,0,0,.4);
  --shadow-sm: 0 1px 3px rgba(0,0,0,.45);
  --shadow:    0 4px 14px -2px rgba(0,0,0,.55);
  --shadow-lg: 0 14px 32px -8px rgba(0,0,0,.65);
}}

/* ---------- base ---------- */
html, body, [class*="css"], .stApp {{ font-family: var(--font); }}
.stApp {{ background: var(--bg); color: var(--text); }}

/* Reclaim Streamlit's very generous default chrome. */
.block-container {{
  padding: 1.4rem 2.2rem 4rem !important;
  max-width: 1600px;
}}
#MainMenu, footer, header[data-testid="stHeader"] {{ visibility: hidden; height: 0; }}
[data-testid="stDecoration"] {{ display: none; }}

h1,h2,h3,h4 {{ color: var(--text); font-weight: 650; letter-spacing: -.018em; }}
h1 {{ font-size: 1.7rem; }}
h2 {{ font-size: 1.24rem; }}
h3 {{ font-size: 1.02rem; }}
a {{ color: var(--primary-600); }}

/* ---------- section heading ---------- */
.sec {{
  display:flex; align-items:baseline; gap:.6rem;
  margin: 1.9rem 0 .9rem;
}}
.sec-t {{ font-size:1.06rem; font-weight:650; color:var(--text); letter-spacing:-.015em; }}
.sec-s {{ font-size:.8rem; color:var(--text-subtle); }}

/* ---------- card ---------- */
.card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 1.15rem 1.25rem;
  box-shadow: var(--shadow-sm);
  transition: box-shadow .18s ease, transform .18s ease, border-color .18s ease;
  height: 100%;
}}
.card:hover {{
  box-shadow: var(--shadow);
  transform: translateY(-2px);
  border-color: var(--border-strong);
}}

/* Cards that contain live widgets (charts, tables).

   st.markdown('<div class="card">') cannot wrap a widget — Streamlit's
   sanitiser closes the div immediately, so the card renders empty and the chart
   lands outside it. st.container() is the only construct that genuinely
   contains subsequent elements, but its wrapper testid is shared with generic
   layout nodes, so ui.components.cards.surface() drops an invisible marker
   inside and we select the ancestor with :has(). That keeps the hook stable
   across Streamlit's emotion-hash and testid churn. */
.card-marker {{ display:none; }}
/* Only the innermost marked wrapper becomes a card. Without the :not(), an
   outer layout wrapper that merely *contains* a card would also match and the
   result is a card drawn around a card. */
[data-testid="stLayoutWrapper"]:has(.card-marker):not(:has([data-testid="stLayoutWrapper"] .card-marker)) {{
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--radius) !important;
  padding: 1.05rem 1.2rem !important;
  box-shadow: var(--shadow-sm);
  transition: box-shadow .18s ease, border-color .18s ease, transform .18s ease;
}}
[data-testid="stLayoutWrapper"]:has(.card-marker):not(:has([data-testid="stLayoutWrapper"] .card-marker)):hover {{
  box-shadow: var(--shadow);
  border-color: var(--border-strong) !important;
  transform: translateY(-2px);
}}
/* An ancestor wrapper that merely *contains* cards must stay invisible,
   otherwise Streamlit's own container chrome draws a second box around the row. */
[data-testid="stLayoutWrapper"]:has([data-testid="stLayoutWrapper"] .card-marker) {{
  border: none !important;
  background: transparent !important;
  box-shadow: none !important;
  padding: 0 !important;
}}

/* Plotly needs a transparent backdrop inside the card. */
[data-testid="stLayoutWrapper"] .js-plotly-plot .main-svg {{
  background: transparent !important;
}}
.card-title {{
  font-size:.735rem; font-weight:600; color:var(--text-muted);
  text-transform:uppercase; letter-spacing:.06em;
}}
.card-sub {{ font-size:.78rem; color:var(--text-subtle); margin-bottom:.15rem; }}

/* ---------- KPI ---------- */
.kpi-top {{ display:flex; align-items:center; justify-content:space-between; margin-bottom:.7rem; }}
.kpi-ico {{
  width:34px; height:34px; border-radius:10px;
  display:flex; align-items:center; justify-content:center;
  font-size:1rem; flex-shrink:0;
}}
.kpi-label {{
  font-size:.735rem; font-weight:600; color:var(--text-muted);
  text-transform:uppercase; letter-spacing:.06em;
}}
.kpi-value {{
  font-size:1.95rem; font-weight:700; color:var(--text);
  line-height:1.1; letter-spacing:-.03em; font-variant-numeric: tabular-nums;
}}
.kpi-foot {{ display:flex; align-items:center; gap:.45rem; margin-top:.5rem; flex-wrap:wrap; }}
.kpi-sub {{ font-size:.78rem; color:var(--text-subtle); }}
.trend {{
  display:inline-flex; align-items:center; gap:.2rem;
  font-size:.75rem; font-weight:650; padding:.1rem .4rem;
  border-radius:6px; font-variant-numeric: tabular-nums;
}}
.trend-up   {{ color:var(--success-600); background:var(--success-50); }}
.trend-down {{ color:var(--danger-600);  background:var(--danger-50); }}
.trend-flat {{ color:var(--text-subtle); background:var(--surface-hover); }}
[data-theme="dark"] .trend-up   {{ background:rgba(16,185,129,.14); color:#34d399; }}
[data-theme="dark"] .trend-down {{ background:rgba(244,63,94,.14);  color:#fb7185; }}
[data-theme="dark"] .trend-flat {{ background:rgba(148,163,184,.13); }}

/* ---------- badges ---------- */
.badge {{
  display:inline-flex; align-items:center; gap:.34rem;
  padding:.2rem .58rem; border-radius:999px;
  font-size:.735rem; font-weight:600; line-height:1.5;
  white-space:nowrap; border:1px solid transparent;
}}
.badge .dot {{ width:6px; height:6px; border-radius:50%; background:currentColor; flex-shrink:0; }}
.badge-success {{ color:var(--success-600); background:var(--success-50); border-color:var(--success-100); }}
.badge-danger  {{ color:var(--danger-600);  background:var(--danger-50);  border-color:var(--danger-100); }}
.badge-warning {{ color:var(--warning-600); background:var(--warning-50); border-color:var(--warning-100); }}
.badge-primary {{ color:var(--primary-600); background:var(--primary-50); border-color:var(--primary-100); }}
.badge-neutral {{ color:var(--text-muted);  background:var(--surface-hover); border-color:var(--border); }}
[data-theme="dark"] .badge-success {{ background:rgba(16,185,129,.13); border-color:rgba(16,185,129,.24); color:#34d399; }}
[data-theme="dark"] .badge-danger  {{ background:rgba(244,63,94,.13);  border-color:rgba(244,63,94,.24);  color:#fb7185; }}
[data-theme="dark"] .badge-warning {{ background:rgba(245,158,11,.13); border-color:rgba(245,158,11,.24); color:#fbbf24; }}
[data-theme="dark"] .badge-primary {{ background:rgba(99,102,241,.15); border-color:rgba(99,102,241,.26); color:#a5b4fc; }}

/* pulsing dot for live states */
.dot-live {{ animation: pulse 2s cubic-bezier(.4,0,.6,1) infinite; }}
@keyframes pulse {{ 0%,100%{{opacity:1}} 50%{{opacity:.35}} }}

/* ---------- header ---------- */
.hdr {{
  display:flex; align-items:center; justify-content:space-between;
  gap:1rem; flex-wrap:wrap;
  padding:.9rem 1.25rem; margin-bottom:.4rem;
  background:var(--surface); border:1px solid var(--border);
  border-radius:var(--radius); box-shadow:var(--shadow-xs);
}}
.hdr-l {{ display:flex; align-items:center; gap:.8rem; min-width:0; }}
.hdr-logo {{
  width:38px; height:38px; border-radius:11px; flex-shrink:0;
  background:linear-gradient(135deg, var(--primary-500), var(--primary-700));
  display:flex; align-items:center; justify-content:center;
  font-size:1.1rem; box-shadow:0 3px 8px rgba(79,70,229,.32);
}}
.hdr-title {{ font-size:1.02rem; font-weight:650; color:var(--text); line-height:1.25; }}
.hdr-sub {{ font-size:.76rem; color:var(--text-subtle); }}
.hdr-r {{ display:flex; align-items:center; gap:.5rem; flex-wrap:wrap; }}

/* ---------- page analytics card ---------- */
.pcard-h {{ display:flex; align-items:flex-start; justify-content:space-between; gap:.6rem; margin-bottom:.9rem; }}
.pcard-n {{ font-size:.94rem; font-weight:650; color:var(--text); line-height:1.3; word-break:break-word; }}
.pcard-g {{ display:grid; grid-template-columns:repeat(3,1fr); gap:.6rem; margin-bottom:.9rem; }}
.pcard-i {{ display:flex; flex-direction:column; gap:.1rem; }}
.pcard-v {{ font-size:1.12rem; font-weight:650; color:var(--text); font-variant-numeric:tabular-nums; }}
.pcard-k {{ font-size:.68rem; color:var(--text-subtle); text-transform:uppercase; letter-spacing:.05em; }}
.pcard-m {{ display:flex; justify-content:space-between; font-size:.75rem; color:var(--text-muted); padding-top:.55rem; border-top:1px solid var(--border); }}

/* progress bar */
.bar {{ height:6px; border-radius:999px; background:var(--surface-hover); overflow:hidden; margin:.15rem 0 .7rem; }}
.bar-f {{ height:100%; border-radius:999px; transition:width .5s cubic-bezier(.4,0,.2,1); }}

/* ---------- activity feed ---------- */
.feed {{ display:flex; flex-direction:column; }}
.feed-i {{
  display:flex; gap:.75rem; padding:.62rem .3rem;
  border-bottom:1px solid var(--border); transition:background .15s ease;
}}
.feed-i:last-child {{ border-bottom:none; }}
.feed-i:hover {{ background:var(--surface-hover); }}
.feed-ico {{
  width:26px; height:26px; border-radius:8px; flex-shrink:0;
  display:flex; align-items:center; justify-content:center; font-size:.76rem;
}}
.feed-b {{ flex:1; min-width:0; }}
.feed-t {{ font-size:.83rem; color:var(--text); line-height:1.45; }}
.feed-t b {{ font-weight:620; }}
.feed-m {{ font-size:.72rem; color:var(--text-subtle); margin-top:.08rem; }}

/* ---------- empty state ---------- */
.empty {{
  display:flex; flex-direction:column; align-items:center; justify-content:center;
  padding:3rem 1.5rem; text-align:center;
  background:var(--surface); border:1px dashed var(--border-strong);
  border-radius:var(--radius);
}}
.empty-ico {{
  width:50px; height:50px; border-radius:14px; margin-bottom:.9rem;
  background:var(--surface-hover); display:flex; align-items:center;
  justify-content:center; font-size:1.4rem; opacity:.85;
}}
.empty-t {{ font-size:.95rem; font-weight:620; color:var(--text); margin-bottom:.3rem; }}
.empty-s {{ font-size:.83rem; color:var(--text-subtle); max-width:24rem; line-height:1.55; }}

/* ---------- skeleton ---------- */
.skel {{
  background:linear-gradient(90deg,var(--surface-hover) 25%,var(--border) 50%,var(--surface-hover) 75%);
  background-size:200% 100%; animation:shimmer 1.4s infinite; border-radius:var(--radius-sm);
}}
@keyframes shimmer {{ 0%{{background-position:200% 0}} 100%{{background-position:-200% 0}} }}

/* ---------- buttons ---------- */
.stButton > button {{
  border-radius:10px; font-weight:600; font-size:.85rem;
  border:1px solid var(--border); background:var(--surface); color:var(--text);
  padding:.44rem .9rem; box-shadow:var(--shadow-xs);
  transition:all .16s ease;
}}
.stButton > button:hover {{
  border-color:var(--primary-300); color:var(--primary-600);
  transform:translateY(-1px); box-shadow:var(--shadow-sm);
}}
.stButton > button[kind="primary"] {{
  background:var(--primary-600); border-color:var(--primary-600); color:#fff;
  box-shadow:0 2px 6px rgba(79,70,229,.28);
}}
.stButton > button[kind="primary"]:hover {{
  background:var(--primary-700); border-color:var(--primary-700); color:#fff;
  box-shadow:0 4px 12px rgba(79,70,229,.36);
}}
.stButton > button:disabled {{ opacity:.5; transform:none; box-shadow:none; }}

/* danger buttons are opted into with a wrapper */
.danger-zone .stButton > button {{
  border-color:var(--danger-100); color:var(--danger-600); background:var(--danger-50);
}}
.danger-zone .stButton > button:hover {{
  background:var(--danger-600); border-color:var(--danger-600); color:#fff;
}}
[data-theme="dark"] .danger-zone .stButton > button {{
  background:rgba(244,63,94,.12); border-color:rgba(244,63,94,.28); color:#fb7185;
}}

/* ---------- sidebar ---------- */
/* !important is required: Streamlit sets the sidebar background from its own
   theme with higher specificity, so without it the sidebar stays light while
   the rest of the app switches to dark. */
section[data-testid="stSidebar"],
section[data-testid="stSidebar"] > div,
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{
  background:var(--surface) !important;
}}
section[data-testid="stSidebar"] {{ border-right:1px solid var(--border) !important; }}
section[data-testid="stSidebar"] > div {{ padding-top:1rem; }}
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span {{ color:var(--text); }}
/* The nav is a custom component in its own iframe and cannot inherit these
   variables; it is themed through streamlit-option-menu's styles argument. */
section[data-testid="stSidebar"] iframe {{ background:transparent !important; }}
.sb-brand {{ display:flex; align-items:center; gap:.6rem; padding:.2rem .3rem 1rem; }}
.sb-mark {{
  width:32px;height:32px;border-radius:9px;flex-shrink:0;
  background:linear-gradient(135deg,var(--primary-500),var(--primary-700));
  display:flex;align-items:center;justify-content:center;font-size:.95rem;
  box-shadow:0 3px 8px rgba(79,70,229,.3);
}}
.sb-name {{ font-size:.9rem;font-weight:660;color:var(--text);line-height:1.2; }}
.sb-ver  {{ font-size:.68rem;color:var(--text-subtle); }}
.sb-foot {{
  font-size:.7rem;color:var(--text-subtle);padding:.7rem .3rem 0;
  border-top:1px solid var(--border);margin-top:.7rem;line-height:1.6;
}}

/* ---------- tables ---------- */
[data-testid="stDataFrame"] {{
  border:1px solid var(--border); border-radius:var(--radius); overflow:hidden;
  box-shadow:var(--shadow-xs);
}}

/* ---------- tabs ---------- */
.stTabs [data-baseweb="tab-list"] {{ gap:.3rem; border-bottom:1px solid var(--border); }}
.stTabs [data-baseweb="tab"] {{
  height:2.3rem; padding:0 .9rem; border-radius:8px 8px 0 0;
  font-size:.86rem; font-weight:600; color:var(--text-muted);
}}
.stTabs [aria-selected="true"] {{ color:var(--primary-600) !important; }}

/* ---------- misc streamlit ---------- */
[data-testid="stMetric"] {{
  background:var(--surface); border:1px solid var(--border);
  border-radius:var(--radius); padding:.9rem 1rem; box-shadow:var(--shadow-xs);
}}
div[data-testid="stExpander"] {{
  border:1px solid var(--border); border-radius:var(--radius);
  background:var(--surface); box-shadow:var(--shadow-xs);
}}
hr {{ border-color:var(--border); margin:1.4rem 0; }}
code {{ font-family:var(--mono); font-size:.82em; }}

/* ---------- responsive ---------- */
@media (max-width:1200px) {{ .block-container {{ padding:1.2rem 1.4rem 3rem !important; }} }}
@media (max-width:900px) {{
  .pcard-g {{ grid-template-columns:repeat(2,1fr); }}
  .hdr {{ flex-direction:column; align-items:flex-start; }}
  .hdr-r {{ width:100%; }}
}}
@media (max-width:640px) {{
  .block-container {{ padding:.9rem .8rem 2.5rem !important; }}
  .kpi-value {{ font-size:1.6rem; }}
  h1 {{ font-size:1.35rem; }}
  .pcard-g {{ grid-template-columns:1fr 1fr; }}
}}

/* honour reduced-motion preferences */
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration:.01ms !important; animation-iteration-count:1 !important;
    transition-duration:.01ms !important;
  }}
}}
</style>
"""


def inject(dark: bool) -> None:
    """Apply the global stylesheet and set the active colour scheme.

    ``data-theme`` is stamped on the document root so every rule switches from
    one attribute rather than each component re-rendering with different inline
    styles. Streamlit runs the app inside the same document, so the attribute
    has to be set via a tiny script on each run.
    """
    st.markdown(_css(), unsafe_allow_html=True)
    st.markdown(
        f"""<script>
        (function () {{
            const root = window.parent.document.documentElement;
            root.setAttribute('data-theme', '{"dark" if dark else "light"}');
        }})();
        </script>""",
        unsafe_allow_html=True,
    )
    # The script above cannot run inside Streamlit's sanitised markdown in every
    # version, so mirror the switch with a CSS-only fallback that scopes the
    # dark tokens to the app container.
    if dark:
        st.markdown(
            "<style>:root{--bg:#020617;--surface:#0f172a;--surface-hover:#1e293b;"
            "--border:#1e293b;--border-strong:#334155;--text:#f8fafc;"
            "--text-muted:#94a3b8;--text-subtle:#64748b;}</style>",
            unsafe_allow_html=True,
        )
