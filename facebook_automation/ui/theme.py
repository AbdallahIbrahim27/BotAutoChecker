"""Global stylesheet and theme tokens — the single source of styling truth.

Colour values are **not** defined here. They live in :mod:`ui.colors`, measured
from helm.vision, and this module's only job is to project them onto CSS custom
properties and then style Streamlit's DOM with them. Keeping the two apart
means the palette can be re-measured or re-tuned without touching a line of
layout, and it is what lets ``tests/test_ui_colors.py`` assert contrast against
the same values the page actually renders.

Both themes are expressed entirely as CSS custom properties, and the *active*
one is written straight onto ``:root``. That is deliberate rather than
convenient: Streamlit strips ``<script>`` tags out of ``st.markdown``, so a
theme that depended on a JS-set ``[data-theme]`` attribute would silently never
activate. Attribute-scoped copies are emitted as well, so a host that does
stamp the attribute resolves to the same palette instead of fighting this one.
**Dark is the default**, matching Helm.

Two Streamlit-specific mechanisms in here are load-bearing and easy to break;
both are commented at their definition:

* the ``.card-marker`` + ``:has()`` rule, which is the only way to make a real
  Streamlit container render as a card, and
* the ``stExpandSidebarButton`` override, without which a collapsed sidebar
  cannot be reopened.
"""
from __future__ import annotations

from typing import Dict

import streamlit as st

from ui.colors import (CHART_SEQUENCE, FONT_IMPORT, FONT_STACK, HELM, LIGHT,
                       LIGHT_SEMANTIC, MONO_STACK, RADIUS, SEMANTIC, SHADOW,
                       TYPE_SCALE)

# Re-exported so existing imports (`from ui.theme import PALETTE`) keep working.
# The dashboard's charts were written against a 50/500/600 tonal scale, so the
# Helm colours are projected onto that shape rather than rewriting every call
# site. New code should import from ui.colors directly.
PALETTE: Dict[str, Dict[str, str]] = {
    role: {
        "50":  spec["tint"],
        "100": spec["tint"],
        "300": spec["dim"],
        "400": spec["dim"],
        "500": spec["base"],
        "600": spec["base"],
        "700": spec["deep"],
    }
    for role, spec in SEMANTIC.items()
}
PALETTE["neutral"].update({
    "50": HELM["surface_1"], "100": HELM["surface_2"], "200": HELM["surface_3"],
    "300": HELM["text_faint"], "400": HELM["text_subtle"],
    "500": HELM["text_subtle"], "600": HELM["text_muted"],
    "700": HELM["text_muted"], "800": HELM["surface_2"], "900": HELM["ink"],
})

__all__ = ["PALETTE", "CHART_SEQUENCE", "FONT_STACK", "MONO_STACK",
           "is_dark", "chart_colors", "inject"]


# ---------------------------------------------------------------------------
# Theme state
# ---------------------------------------------------------------------------
def is_dark() -> bool:
    """Whether dark mode is active.

    Defaults to ``True``: helm.vision is a dark product and this dashboard is
    meant to read as part of it, so dark is the intended appearance rather than
    an option. The choice persists in session state across reruns.
    """
    return bool(st.session_state.get("dark_mode", True))


def chart_colors() -> Dict[str, str]:
    """Theme-resolved colours for Plotly.

    Plotly renders to its own canvas and cannot read CSS custom properties, so
    every figure colour has to be handed over explicitly. This is the one
    bridge between the stylesheet and the charts; keeping it as a single
    function is what stops the two drifting apart.
    """
    if is_dark():
        return {
            "paper": "rgba(0,0,0,0)",
            "plot": "rgba(0,0,0,0)",
            "surface": HELM["surface_2"],
            "text": HELM["text"],
            "muted": HELM["text_muted"],
            "subtle": HELM["text_subtle"],
            "grid": "rgba(255,255,255,0.055)",
            "border": "rgba(255,255,255,0.10)",
            "accent": HELM["lime"],
        }
    return {
        "paper": "rgba(0,0,0,0)",
        "plot": "rgba(0,0,0,0)",
        "surface": LIGHT["surface_1"],
        "text": LIGHT["text"],
        "muted": LIGHT["text_muted"],
        "subtle": LIGHT["text_subtle"],
        "grid": "rgba(10,13,19,0.07)",
        "border": "rgba(10,13,19,0.12)",
        "accent": LIGHT["accent"],
    }


def semantic(role: str) -> str:
    """The theme-correct base colour for a semantic *role*.

    Light mode uses the computed-darker variants from :mod:`ui.colors`, because
    the dark-theme accents fail contrast on a white ground.
    """
    if is_dark():
        return SEMANTIC.get(role, SEMANTIC["neutral"])["base"]
    return LIGHT_SEMANTIC.get(role, LIGHT_SEMANTIC["neutral"])


# ---------------------------------------------------------------------------
# Token block
# ---------------------------------------------------------------------------
def _dark_tokens() -> str:
    """Token declarations for the dark theme (no selector)."""
    d = HELM
    sem_dark = "".join(
        f"  --{role}: {s['base']};\n"
        f"  --{role}-dim: {s['dim']};\n"
        f"  --{role}-deep: {s['deep']};\n"
        f"  --{role}-on: {s['on']};\n"
        f"  --{role}-tint: {s['tint']};\n"
        f"  --{role}-ring: {s['ring']};\n"
        for role, s in SEMANTIC.items()
    )
    return f"""
  /* ---- ground & surfaces (dark, the default) ---- */
  --bg: {d['ink']};
  --bg-deep: {d['ink_deep']};
  --surface: {d['surface_1']};
  --surface-2: {d['surface_2']};
  --surface-3: {d['surface_3']};
  --surface-hover: rgba(255,255,255,0.035);

  /* ---- text ---- */
  --text: {d['text']};
  --text-muted: {d['text_muted']};
  --text-subtle: {d['text_subtle']};
  --text-faint: {d['text_faint']};

  /* ---- lines ---- */
  --hairline: {d['hairline']};
  --border: {d['border']};
  --border-lift: {d['border_lift']};

  /* ---- semantic roles ---- */
{sem_dark}
  --accent: var(--primary);
  --accent-on: var(--primary-on);
  --accent-tint: var(--primary-tint);
  --accent-ring: var(--primary-ring);

  /* ---- form ---- */
  --r-sm: {RADIUS['sm']};
  --r-md: {RADIUS['md']};
  --r-lg: {RADIUS['lg']};
  --r-pill: {RADIUS['pill']};
  --sh-sm: {SHADOW['sm']};
  --sh-md: {SHADOW['md']};
  --sh-lg: {SHADOW['lg']};
  --sh-xl: {SHADOW['xl']};
  --font: {FONT_STACK};
  --mono: {MONO_STACK};

  /* One easing curve everywhere. Mixed easings are a large part of why an
     interface feels assembled rather than designed. */
  --ease: cubic-bezier(.4, 0, .2, 1);
  --dur: 140ms;
"""


def _light_tokens() -> str:
    """Token declarations for the light theme (no selector)."""
    ligh = LIGHT
    sem_light = "".join(
        f"  --{role}: {colour};\n  --{role}-dim: {colour};\n"
        for role, colour in LIGHT_SEMANTIC.items()
    )
    return f"""
  --bg: {ligh['ink']};
  --bg-deep: {ligh['ink_deep']};
  --surface: {ligh['surface_1']};
  --surface-2: {ligh['surface_2']};
  --surface-3: {ligh['surface_3']};
  --surface-hover: rgba(10,13,19,0.035);
  --text: {ligh['text']};
  --text-muted: {ligh['text_muted']};
  --text-subtle: {ligh['text_subtle']};
  --text-faint: {ligh['text_faint']};
  --hairline: {ligh['hairline']};
  --border: {ligh['border']};
  --border-lift: {ligh['border_lift']};
{sem_light}
  --primary-on: {ligh['accent_on']};
  --primary-tint: {ligh['accent_tint']};
  --primary-ring: rgba(101,128,0,0.28);
  --danger-on: #FFFFFF;
  --warning-on: #FFFFFF;
  --secondary-on: #FFFFFF;
  --info-on: #FFFFFF;
  --success-on: {ligh['accent_on']};
  --neutral-on: {ligh['text']};
  --success-tint: rgba(101,128,0,0.10);
  --warning-tint: rgba(219,59,0,0.10);
  --danger-tint: rgba(238,0,23,0.09);
  --info-tint: rgba(6,126,181,0.10);
  --secondary-tint: rgba(128,87,248,0.10);
  --neutral-tint: rgba(10,13,19,0.05);
  --accent: var(--primary);
  --accent-on: var(--primary-on);
  --accent-tint: var(--primary-tint);
  --accent-ring: var(--primary-ring);
  --sh-sm: 0 1px 2px rgba(10,13,19,0.05);
  --sh-md: 0 4px 14px rgba(10,13,19,0.07);
  --sh-lg: 0 12px 32px rgba(10,13,19,0.10);
  --sh-xl: 0 24px 60px rgba(10,13,19,0.13), 0 0 0 1px rgba(10,13,19,0.05);
"""


def _tokens(dark: bool) -> str:
    """Emit the token block for the *active* theme.

    The active theme is declared directly on ``:root`` rather than behind a
    ``[data-theme]`` attribute, because **Streamlit strips ``<script>`` tags out
    of ``st.markdown``** — so the attribute cannot be set reliably, and a theme
    that depends on it would silently never activate. Writing the live values to
    ``:root`` makes the switch work with no JavaScript at all.

    The attribute-scoped blocks are emitted as well, so that if a host *does*
    stamp ``data-theme`` (Streamlit's own theme toggle does, in some versions)
    it still resolves to the same palette rather than fighting this one.
    """
    active = _dark_tokens() if dark else _light_tokens()
    return f""":root {{
{active}
}}
[data-theme="dark"] {{
{_dark_tokens()}
}}
[data-theme="light"] {{
{_light_tokens()}
}}
"""


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------
def _css(dark: bool) -> str:
    """The whole stylesheet, with *dark* deciding which tokens go live."""
    t = TYPE_SCALE
    return f"""
{FONT_IMPORT}
{_tokens(dark)}

/* ===================================================================
   BASE
   =================================================================== */
html, body, [class*="css"], .stApp {{
  font-family: var(--font);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  font-feature-settings: "cv11", "ss01";
}}
.stApp {{ background: var(--bg); color: var(--text); }}

.block-container {{
  padding: 1.5rem 2.4rem 5rem !important;
  max-width: 1640px;
}}

/* Streamlit's own chrome. Hidden with `visibility` rather than `display` on
   purpose — see the sidebar-control rule below, which depends on being able to
   turn one descendant back on. */
#MainMenu, footer, header[data-testid="stHeader"] {{ visibility: hidden; height: 0; }}
[data-testid="stDecoration"] {{ display: none; }}

/* The sidebar's expand control lives INSIDE that hidden header, so the rule
   above also hid it — and a collapsed sidebar then had nothing left to click,
   making it unreachable without a full page reload. `visibility` is the one
   hiding mechanism a descendant can override back to `visible`; `display:none`
   on the header could not be undone this way. */
[data-testid="stExpandSidebarButton"] {{
  visibility: visible !important;
  z-index: 100;
  color: var(--text-muted) !important;
}}
[data-testid="stExpandSidebarButton"]:hover {{ color: var(--accent) !important; }}

/* ===================================================================
   TYPOGRAPHY
   =================================================================== */
h1, h2, h3, h4 {{ color: var(--text); font-family: var(--font); }}
h1 {{ font-size:{t['h1'][0]}; font-weight:{t['h1'][1]}; letter-spacing:{t['h1'][2]}; }}
h2 {{ font-size:{t['h2'][0]}; font-weight:{t['h2'][1]}; letter-spacing:{t['h2'][2]}; }}
h3 {{ font-size:{t['h3'][0]}; font-weight:{t['h3'][1]}; letter-spacing:{t['h3'][2]}; }}
p, li, label {{ font-size:{t['body'][0]}; color: var(--text-muted); line-height:1.65; }}
a {{ color: var(--accent); text-decoration: none; }}
a:hover {{ text-decoration: underline; }}
code, kbd, pre, .mono {{ font-family: var(--mono); font-size:.8rem; }}
code {{
  background: var(--surface-2); color: var(--accent);
  padding:.08rem .34rem; border-radius:5px;
  border:1px solid var(--hairline);
}}

/* ===================================================================
   ACCESSIBILITY — focus
   =================================================================== */
/* :focus-visible only, so a mouse click does not leave a ring behind but
   keyboard navigation is always unmistakable. A single ring token means the
   focus indicator is identical on buttons, inputs, tabs and links. */
*:focus {{ outline: none; }}
*:focus-visible,
[data-testid^="stBaseButton"]:focus-visible,
[data-testid="stSidebar"] a:focus-visible,
input:focus-visible, select:focus-visible, textarea:focus-visible,
[role="tab"]:focus-visible, [role="button"]:focus-visible, summary:focus-visible {{
  outline: 2px solid var(--accent) !important;
  outline-offset: 2px !important;
  border-radius: var(--r-sm);
}}

@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration:.001ms !important; animation-iteration-count:1 !important;
    transition-duration:.001ms !important; scroll-behavior:auto !important;
  }}
}}

/* ===================================================================
   SECTION HEADING
   =================================================================== */
.sec {{ display:flex; align-items:baseline; gap:.65rem; margin:2.1rem 0 1rem; }}
.sec:first-of-type {{ margin-top:.4rem; }}
.sec-t {{
  font-size:{t['h2'][0]}; font-weight:{t['h2'][1]};
  letter-spacing:{t['h2'][2]}; color:var(--text);
}}
.sec-s {{ font-size:.82rem; color:var(--text-subtle); font-weight:450; }}

/* ===================================================================
   CARD
   =================================================================== */
.card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--r-lg);
  padding: 1.15rem 1.3rem;
  box-shadow: var(--sh-sm);
  transition: border-color var(--dur) var(--ease),
              transform var(--dur) var(--ease),
              box-shadow var(--dur) var(--ease);
}}
.card:hover {{
  border-color: var(--border-lift);
  transform: translateY(-1px);
  box-shadow: var(--sh-md);
}}

.card-marker {{ display:none; }}
.card-title {{
  font-size:.9rem; font-weight:660; color:var(--text);
  letter-spacing:-.012em; margin-bottom:.12rem;
}}
.card-sub {{ font-size:.78rem; color:var(--text-subtle); margin-bottom:.7rem; }}

/* A Streamlit container is the only construct that genuinely wraps the widgets
   rendered after it — `st.markdown('<div class="card">')` cannot, because the
   sanitiser closes the div immediately. So `cards.surface()` opens a bordered
   container and drops an invisible `.card-marker` inside, and we select the
   ancestor with :has().
   The :not() is essential: without it an outer layout wrapper that merely
   *contains* a card would match too, and every card would render inside a
   second, larger card. Only the innermost marked wrapper becomes a card. */
[data-testid="stLayoutWrapper"]:has(.card-marker):not(:has([data-testid="stLayoutWrapper"] .card-marker)) {{
  background: var(--surface) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--r-lg) !important;
  padding: 1.15rem 1.3rem !important;
  box-shadow: var(--sh-sm) !important;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}}
[data-testid="stLayoutWrapper"]:has(.card-marker):not(:has([data-testid="stLayoutWrapper"] .card-marker)):hover {{
  border-color: var(--border-lift) !important;
  box-shadow: var(--sh-md) !important;
}}
/* Neutralise the wrapper that merely contains a card, so it adds no chrome. */
[data-testid="stLayoutWrapper"]:has([data-testid="stLayoutWrapper"] .card-marker) {{
  border:none !important; background:transparent !important;
  box-shadow:none !important; padding:0 !important;
}}
[data-testid="stLayoutWrapper"] .js-plotly-plot .main-svg {{ background:transparent !important; }}

/* ===================================================================
   KPI CARD
   =================================================================== */
.kpi-top {{ display:flex; align-items:flex-start; justify-content:space-between; gap:.7rem; }}
.kpi-label {{
  font-size:{t['label'][0]}; font-weight:{t['label'][1]};
  letter-spacing:{t['label'][2]}; text-transform:uppercase;
  color:var(--text-subtle);
}}
.kpi-ico {{
  display:flex; align-items:center; justify-content:center;
  width:32px; height:32px; border-radius:9px; flex:none;
  border:1px solid var(--hairline);
  transition: transform var(--dur) var(--ease);
}}
.card:hover .kpi-ico,
[data-testid="stLayoutWrapper"]:hover .kpi-ico {{ transform: scale(1.06); }}
.kpi-value {{
  font-size:{t['kpi'][0]}; font-weight:{t['kpi'][1]};
  letter-spacing:{t['kpi'][2]}; color:var(--text);
  line-height:1.08; margin:.5rem 0 .18rem;
  font-variant-numeric: tabular-nums;
}}
.kpi-foot {{ display:flex; align-items:center; gap:.45rem; flex-wrap:wrap; min-height:1.2rem; }}
.kpi-sub {{ font-size:.76rem; color:var(--text-subtle); }}

.trend {{
  display:inline-flex; align-items:center; gap:.2rem;
  font-size:.72rem; font-weight:640; padding:.11rem .42rem;
  border-radius: var(--r-pill); font-variant-numeric: tabular-nums;
}}
.trend-up {{ color:var(--success); background:var(--success-tint); }}
.trend-down {{ color:var(--danger); background:var(--danger-tint); }}
.trend-flat {{ color:var(--text-subtle); background:var(--neutral-tint); }}

/* ===================================================================
   BADGES
   =================================================================== */
.badge {{
  display:inline-flex; align-items:center; gap:.34rem;
  font-size:.72rem; font-weight:600; letter-spacing:-.005em;
  padding:.2rem .55rem; border-radius: var(--r-pill);
  border:1px solid transparent; white-space:nowrap;
}}
.badge-primary   {{ color:var(--primary);   background:var(--primary-tint);   border-color:var(--primary-ring); }}
.badge-secondary {{ color:var(--secondary); background:var(--secondary-tint); border-color:var(--secondary-ring); }}
.badge-success   {{ color:var(--success);   background:var(--success-tint);   border-color:var(--success-ring); }}
.badge-warning   {{ color:var(--warning);   background:var(--warning-tint);   border-color:var(--warning-ring); }}
.badge-danger    {{ color:var(--danger);    background:var(--danger-tint);    border-color:var(--danger-ring); }}
.badge-info      {{ color:var(--info);      background:var(--info-tint);      border-color:var(--info-ring); }}
.badge-neutral   {{ color:var(--text-muted);background:var(--neutral-tint);   border-color:var(--border); }}

.dot {{ width:5px; height:5px; border-radius:50%; background:currentColor; flex:none; }}
/* The live dot is the only motion on an idle page, which is what makes
   "monitoring" legible at a glance without reading the label. */
.dot-live {{ animation: pulse 2s var(--ease) infinite; }}
@keyframes pulse {{
  0%, 100% {{ opacity:1; box-shadow:0 0 0 0 currentColor; }}
  50% {{ opacity:.55; box-shadow:0 0 0 3px transparent; }}
}}

/* ===================================================================
   HEADER
   =================================================================== */
.hdr {{
  display:flex; align-items:center; justify-content:space-between;
  gap:1.2rem; flex-wrap:wrap;
  background: var(--surface);
  border:1px solid var(--border); border-radius: var(--r-lg);
  padding:.95rem 1.25rem; margin-bottom:1.1rem;
  box-shadow: var(--sh-sm);
}}
.hdr-l {{ display:flex; align-items:center; gap:.85rem; min-width:0; }}
.hdr-logo {{
  width:38px; height:38px; border-radius:11px; flex:none;
  display:flex; align-items:center; justify-content:center;
  background: var(--accent); color: var(--accent-on);
  font-weight:800; font-size:.95rem; letter-spacing:-.04em;
  box-shadow: 0 3px 12px var(--accent-ring);
}}
.hdr-title {{
  font-size:{t['h1'][0]}; font-weight:{t['h1'][1]};
  letter-spacing:{t['h1'][2]}; color:var(--text); line-height:1.15;
}}
.hdr-sub {{ font-size:.79rem; color:var(--text-subtle); }}
.hdr-r {{ display:flex; align-items:center; gap:.5rem; flex-wrap:wrap; justify-content:flex-end; }}
.hdr-clock {{
  font-family:var(--mono); font-size:.78rem; font-weight:500;
  color:var(--text-muted); font-variant-numeric:tabular-nums;
  padding:.2rem .5rem; border-radius:var(--r-sm);
  background:var(--surface-2); border:1px solid var(--hairline);
}}

/* ===================================================================
   SIDEBAR
   =================================================================== */
/* !important throughout: Streamlit's own sidebar background rule is more
   specific than a plain class selector and would otherwise win in dark mode. */
section[data-testid="stSidebar"],
section[data-testid="stSidebar"] > div,
section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{
  background: var(--bg-deep) !important;
}}
section[data-testid="stSidebar"] {{ border-right:1px solid var(--border) !important; }}
section[data-testid="stSidebar"] > div {{ padding-top:.85rem; }}
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] p,
section[data-testid="stSidebar"] span {{ color:var(--text); }}
/* The nav component renders in an iframe with its own white default. */
section[data-testid="stSidebar"] iframe {{ background:transparent !important; }}

.sb-brand {{
  display:flex; align-items:center; gap:.65rem;
  padding:.35rem .25rem 1rem; margin-bottom:.35rem;
  border-bottom:1px solid var(--hairline);
}}
.sb-mark {{
  width:30px; height:30px; border-radius:9px; flex:none;
  display:flex; align-items:center; justify-content:center;
  background:var(--accent); color:var(--accent-on);
  font-weight:800; font-size:.8rem; letter-spacing:-.04em;
}}
.sb-name {{
  font-size:.92rem; font-weight:750; color:var(--text);
  letter-spacing:-.025em; line-height:1.2;
}}
.sb-ver {{ font-size:.7rem; color:var(--text-subtle); }}
.sb-foot {{
  margin-top:1.1rem; padding-top:.8rem;
  border-top:1px solid var(--hairline);
  font-size:.72rem; color:var(--text-subtle); line-height:1.9;
}}
.sb-status {{
  display:flex; align-items:center; justify-content:space-between;
  gap:.5rem; padding:.5rem .6rem; margin:.15rem 0 .5rem;
  background:var(--surface); border:1px solid var(--hairline);
  border-radius:var(--r-sm); font-size:.74rem;
}}

/* ===================================================================
   BUTTONS
   =================================================================== */
/* Selected by testid, NOT by `.stButton > button`. That child combinator broke
   the moment a button was given `help=`: Streamlit then wraps it in two tooltip
   <span>s, so the button is no longer a direct child and every rule silently
   stopped matching - the buttons kept Streamlit's white base and floated as
   bright rectangles on the dark ground. The testid matches wherever the button
   ends up in the tree.

   !important is still required: Streamlit's emotion class lands later in the
   cascade at equal specificity. */
[data-testid^="stBaseButton"] {{
  font-family:var(--font) !important; font-size:.83rem; font-weight:620;
  letter-spacing:-.008em;
  border-radius: var(--r-sm) !important;
  border:1px solid var(--border-lift) !important;
  background: var(--surface-2) !important; color: var(--text) !important;
  padding:.46rem .95rem; min-height:38px;
  transition: background var(--dur) var(--ease),
              border-color var(--dur) var(--ease),
              transform var(--dur) var(--ease),
              box-shadow var(--dur) var(--ease);
}}
[data-testid^="stBaseButton"]:hover {{
  background: var(--surface-3) !important;
  border-color: var(--accent-ring) !important;
  transform: translateY(-1px);
  box-shadow: var(--sh-sm);
}}
[data-testid^="stBaseButton"]:active {{ transform: translateY(0); }}
[data-testid^="stBaseButton"][kind="primary"] {{
  background: var(--accent) !important; color: var(--accent-on) !important;
  border-color: var(--accent) !important; font-weight:700;
}}
[data-testid^="stBaseButton"][kind="primary"]:hover {{
  background: var(--primary-dim) !important; border-color: var(--primary-dim) !important;
  box-shadow: 0 4px 16px var(--accent-ring);
}}
/* !important here too, and specifically to beat the *primary* rule above.
   Without it a disabled primary keeps its lime fill and merely drops to 42%
   opacity, which renders as a muddy olive slab rather than reading as
   unavailable. A disabled control should recede to the surface, not become a
   dimmer version of the loudest colour on the page. */
[data-testid^="stBaseButton"]:disabled,
[data-testid^="stBaseButton"]:disabled:hover {{
  opacity:.55 !important; transform:none !important; box-shadow:none !important;
  cursor:not-allowed;
  background: var(--surface-2) !important;
  border-color: var(--border) !important;
  color: var(--text-faint) !important;
}}

/* Destructive actions opt in by wrapping in .danger-zone, so a red button can
   never appear by accident. */
.danger-zone [data-testid^="stBaseButton"] {{
  color: var(--danger) !important; border-color: var(--danger-ring) !important;
  background: var(--danger-tint) !important;
}}
.danger-zone [data-testid^="stBaseButton"]:hover {{
  background: var(--danger) !important; color: var(--danger-on) !important;
  border-color: var(--danger) !important;
  box-shadow: 0 4px 16px var(--danger-ring);
}}

/* ===================================================================
   FORMS
   =================================================================== */
.stTextInput input, .stTextArea textarea, .stNumberInput input,
[data-baseweb="select"] > div, [data-baseweb="input"] > div {{
  background: var(--surface-2) !important;
  border:1px solid var(--border) !important;
  border-radius: var(--r-sm) !important;
  color: var(--text) !important;
  font-family: var(--font) !important; font-size:.84rem !important;
  transition: border-color var(--dur) var(--ease), box-shadow var(--dur) var(--ease);
}}
.stTextInput input:focus, .stTextArea textarea:focus,
[data-baseweb="select"] > div:focus-within {{
  border-color: var(--accent) !important;
  box-shadow: 0 0 0 3px var(--accent-tint) !important;
}}
.stTextInput input::placeholder, .stTextArea textarea::placeholder {{ color: var(--text-faint) !important; }}
[data-baseweb="popover"] li:hover {{ background: var(--accent-tint) !important; }}
[data-baseweb="tag"] {{
  background: var(--accent-tint) !important; color: var(--accent) !important;
  border-radius: var(--r-sm) !important;
}}
[data-testid="stWidgetLabel"] p {{
  font-size:.76rem !important; font-weight:600 !important;
  color: var(--text-muted) !important; letter-spacing:-.004em;
}}
/* Slider + toggle. Streamlit paints both in its own red, which is the single
   most off-brand element left on the page once the buttons are fixed. BaseWeb
   renders them as nested unlabelled divs, so these select structurally rather
   than by class — the class names are emotion-generated and change between
   releases, so matching on them would silently stop working on upgrade. */
[data-testid="stSlider"] [role="slider"] {{
  background: var(--accent) !important;
  box-shadow: 0 0 0 3px var(--accent-tint) !important;
  border-color: var(--accent) !important;
}}
[data-testid="stSlider"] [data-baseweb="slider"] > div > div:first-child > div:first-child {{
  background: var(--accent) !important;
}}
[data-testid="stThumbValue"] {{ color: var(--accent) !important; }}

/* Toggle: the checked track, plus its knob. */
label[data-baseweb="checkbox"] span[aria-hidden="true"]:first-child {{
  background-color: var(--accent) !important;
}}
[data-baseweb="checkbox"] [role="checkbox"][aria-checked="true"] {{
  background: var(--accent) !important; border-color: var(--accent) !important;
}}
[data-testid="stCheckbox"] svg, [data-baseweb="checkbox"] svg {{
  fill: var(--accent-on) !important;
}}

/* ===================================================================
   TABS / EXPANDER / ALERTS
   =================================================================== */
.stTabs [data-baseweb="tab-list"] {{
  gap:.15rem; border-bottom:1px solid var(--border); background:transparent;
}}
.stTabs [data-baseweb="tab"] {{
  font-size:.83rem; font-weight:600; color:var(--text-muted);
  padding:.55rem .9rem; border-radius: var(--r-sm) var(--r-sm) 0 0;
  transition: color var(--dur) var(--ease), background var(--dur) var(--ease);
}}
.stTabs [data-baseweb="tab"]:hover {{ color:var(--text); background:var(--surface-hover); }}
.stTabs [aria-selected="true"] {{ color: var(--accent) !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background: var(--accent) !important; }}

div[data-testid="stExpander"] {{
  background: var(--surface); border:1px solid var(--border);
  border-radius: var(--r-md); overflow:hidden;
}}
div[data-testid="stExpander"] summary {{
  font-size:.83rem; font-weight:600; color:var(--text); padding:.65rem .9rem;
}}
div[data-testid="stExpander"] summary:hover {{ background: var(--surface-hover); }}

[data-testid="stAlert"] {{
  border-radius: var(--r-md); border:1px solid var(--border);
  background: var(--surface-2); font-size:.83rem;
}}
[data-testid="stNotification"] {{ border-radius: var(--r-md); }}
[data-testid="stToast"] {{
  background: var(--surface-2) !important; border:1px solid var(--border-lift) !important;
  border-radius: var(--r-md) !important; color: var(--text) !important;
}}

/* ===================================================================
   TABLES
   =================================================================== */
[data-testid="stDataFrame"] {{
  border:1px solid var(--border); border-radius: var(--r-md);
  overflow:hidden; background: var(--surface);
}}
[data-testid="stDataFrame"] [role="columnheader"] {{
  background: var(--surface-2) !important;
  font-size:.72rem !important; font-weight:680 !important;
  text-transform:uppercase; letter-spacing:.05em;
  color: var(--text-subtle) !important;
  position:sticky; top:0; z-index:2;
}}
[data-testid="stDataFrame"] [role="gridcell"] {{
  font-size:.82rem !important; color: var(--text) !important;
}}
[data-testid="stDataFrame"] [role="row"]:hover {{ background: var(--surface-hover) !important; }}
[data-testid="stTable"] table {{ border-collapse:separate; border-spacing:0; }}

/* ===================================================================
   ACTIVITY FEED
   =================================================================== */
.feed {{ display:flex; flex-direction:column; max-height:430px; overflow-y:auto; }}
.feed-i {{
  display:flex; align-items:flex-start; gap:.7rem;
  padding:.62rem .1rem; border-bottom:1px solid var(--hairline);
  transition: background var(--dur) var(--ease);
}}
.feed-i:last-child {{ border-bottom:none; }}
.feed-i:hover {{ background: var(--surface-hover); }}
.feed-ico {{
  width:26px; height:26px; border-radius:8px; flex:none;
  display:flex; align-items:center; justify-content:center;
  border:1px solid var(--hairline);
}}
.feed-b {{ flex:1; min-width:0; }}
.feed-t {{ font-size:.81rem; color:var(--text); font-weight:520; }}
.feed-m {{ font-size:.75rem; color:var(--text-subtle); line-height:1.5;
           overflow:hidden; text-overflow:ellipsis; }}

/* ===================================================================
   PAGE CARD
   =================================================================== */
.pcard-h {{ display:flex; align-items:flex-start; justify-content:space-between; gap:.6rem; }}
.pcard-n {{
  font-size:.9rem; font-weight:680; color:var(--text);
  letter-spacing:-.015em; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;
}}
.pcard-k {{
  font-size:{t['label'][0]}; font-weight:{t['label'][1]};
  letter-spacing:{t['label'][2]}; text-transform:uppercase;
  color:var(--text-subtle); display:block; margin:.85rem 0 .35rem;
}}
.pcard-g {{
  display:grid; grid-template-columns:repeat(3,1fr); gap:.5rem;
  margin-top:1rem; padding-top:.85rem; border-top:1px solid var(--hairline);
}}
.pcard-i {{ display:flex; flex-direction:column; gap:.1rem; }}
.pcard-i .pcard-k {{ margin:0; }}
.pcard-v {{
  font-size:1.02rem; font-weight:720; color:var(--text);
  letter-spacing:-.02em; font-variant-numeric:tabular-nums;
}}
.pcard-m {{
  display:flex; justify-content:space-between; gap:.5rem; flex-wrap:wrap;
  margin-top:.85rem; padding-top:.7rem; border-top:1px solid var(--hairline);
  font-size:.73rem; color:var(--text-subtle);
}}

.bar {{ height:5px; background:var(--surface-3); border-radius:var(--r-pill); overflow:hidden; }}
.bar-f {{ height:100%; border-radius:var(--r-pill); transition:width .5s var(--ease); }}

/* ===================================================================
   EMPTY STATE + SKELETON
   =================================================================== */
.empty {{
  display:flex; flex-direction:column; align-items:center; justify-content:center;
  text-align:center; padding:3rem 1.5rem;
  background:var(--surface); border:1px dashed var(--border);
  border-radius:var(--r-lg);
}}
.empty-ico {{
  width:46px; height:46px; border-radius:13px; margin-bottom:.9rem;
  display:flex; align-items:center; justify-content:center;
  background:var(--surface-2); color:var(--text-subtle);
  border:1px solid var(--hairline);
}}
.empty-t {{ font-size:.94rem; font-weight:660; color:var(--text); letter-spacing:-.015em; }}
.empty-s {{ font-size:.81rem; color:var(--text-subtle); margin-top:.35rem; max-width:400px; line-height:1.6; }}

.skel {{
  background: linear-gradient(90deg, var(--surface) 25%, var(--surface-3) 50%, var(--surface) 75%);
  background-size:200% 100%;
  animation: shimmer 1.5s infinite linear;
  border-radius: var(--r-md);
}}
@keyframes shimmer {{ 0% {{background-position:200% 0}} 100% {{background-position:-200% 0}} }}

/* Fade content in so a rerun reads as a transition rather than a flash. */
.block-container > div {{ animation: rise .26s var(--ease); }}
@keyframes rise {{ from {{opacity:0; transform:translateY(4px)}} to {{opacity:1; transform:none}} }}

/* ===================================================================
   SCROLLBARS
   =================================================================== */
::-webkit-scrollbar {{ width:9px; height:9px; }}
::-webkit-scrollbar-track {{ background:transparent; }}
::-webkit-scrollbar-thumb {{
  background:var(--border-lift); border-radius:var(--r-pill);
  border:2px solid transparent; background-clip:content-box;
}}
::-webkit-scrollbar-thumb:hover {{ background:var(--text-faint); background-clip:content-box; }}
* {{ scrollbar-width: thin; scrollbar-color: var(--border-lift) transparent; }}

/* ===================================================================
   TOOLTIP
   =================================================================== */
[data-baseweb="tooltip"], [role="tooltip"] {{
  background: var(--surface-3) !important;
  color: var(--text) !important;
  border:1px solid var(--border-lift) !important;
  border-radius: var(--r-sm) !important;
  font-size:.76rem !important; font-family:var(--font) !important;
  box-shadow: var(--sh-lg) !important;
}}

/* ===================================================================
   RESPONSIVE
   =================================================================== */
@media (max-width:1400px) {{ .block-container {{ padding:1.4rem 1.8rem 4rem !important; }} }}
@media (max-width:1100px) {{
  .block-container {{ padding:1.2rem 1.2rem 3.5rem !important; }}
  .kpi-value {{ font-size:1.85rem; }}
  .hdr {{ padding:.85rem 1rem; }}
  .pcard-g {{ grid-template-columns:repeat(3,1fr); gap:.35rem; }}
}}
@media (max-width:820px) {{
  .block-container {{ padding:1rem .9rem 3rem !important; }}
  .hdr {{ flex-direction:column; align-items:flex-start; gap:.75rem; }}
  .hdr-r {{ justify-content:flex-start; }}
  .hdr-title {{ font-size:1.3rem; }}
  .kpi-value {{ font-size:1.7rem; }}
  .sec {{ margin:1.6rem 0 .8rem; flex-direction:column; gap:.15rem; align-items:flex-start; }}
}}
@media (max-width:560px) {{
  .block-container {{ padding:.8rem .65rem 2.5rem !important; }}
  .card {{ padding:.95rem 1rem; }}
  .kpi-value {{ font-size:1.55rem; }}
  .pcard-g {{ grid-template-columns:repeat(2,1fr); }}
  .pcard-m {{ flex-direction:column; gap:.2rem; }}
  .empty {{ padding:2rem 1rem; }}
  /* Streamlit keeps columns side by side below this width, which squeezes KPI
     cards to unreadable slivers; stacking is the only way they stay legible. */
  [data-testid="stHorizontalBlock"] {{ flex-direction:column !important; gap:.7rem !important; }}
  [data-testid="stColumn"] {{ width:100% !important; flex:1 1 100% !important; min-width:0 !important; }}
}}
"""


# ---------------------------------------------------------------------------
# Injection
# ---------------------------------------------------------------------------
def inject(dark: bool | None = None) -> None:
    """Inject the stylesheet for the active theme.

    Pure CSS, no JavaScript: :func:`_tokens` writes the live theme's values
    straight onto ``:root``, so the switch cannot be defeated by Streamlit's
    HTML sanitiser (which removes ``<script>`` tags). ``color-scheme`` is set in
    the same pass so the browser paints native form controls, scrollbars and
    autofill in the matching theme rather than leaving light-mode widgets
    stranded on a dark page.
    """
    if dark is None:
        dark = is_dark()
    scheme = "dark" if dark else "light"
    st.markdown(
        f"<style>{_css(dark)}\n"
        f":root {{ color-scheme: {scheme}; }}\n"
        f"html, body, .stApp {{ color-scheme: {scheme}; }}</style>",
        unsafe_allow_html=True,
    )
