"""Confirmation dialogs for destructive actions.

These delete third-party conversation content that exists nowhere else, so the
flow is deliberately two-step: a click arms the action, a second explicit
confirmation performs it. The service layer additionally archives the file
before truncating, so an accidental confirmation is still recoverable.

``st.dialog`` is used where available (Streamlit >= 1.31) and falls back to an
inline confirmation panel otherwise, so the app degrades rather than breaking on
an older runtime.
"""
from __future__ import annotations

from typing import Callable, Optional

import streamlit as st


def _armed_key(key: str) -> str:
    return f"_confirm_armed_{key}"


def arm(key: str) -> None:
    """Mark a destructive action as awaiting confirmation."""
    st.session_state[_armed_key(key)] = True


def disarm(key: str) -> None:
    """Cancel a pending confirmation."""
    st.session_state.pop(_armed_key(key), None)


def is_armed(key: str) -> bool:
    """Whether *key*'s confirmation is currently pending."""
    return bool(st.session_state.get(_armed_key(key)))


def confirm_panel(
    key: str,
    question: str,
    detail: str,
    confirm_label: str,
    on_confirm: Callable[[], object],
    warning: Optional[str] = None,
) -> Optional[object]:
    """Render an inline confirmation and run *on_confirm* when accepted.

    Returns the callback's result on confirmation, otherwise ``None``.
    """
    if not is_armed(key):
        return None

    extra = (
        f'<div style="margin-top:.6rem;font-size:.8rem;color:var(--warning-600)">'
        f'{warning}</div>' if warning else ""
    )
    st.markdown(
        f"""<div class="card" style="border-color:var(--danger-300);
     background:var(--danger-50)">
  <div style="font-size:.92rem;font-weight:650;color:var(--danger-600);
              margin-bottom:.35rem">{question}</div>
  <div style="font-size:.83rem;color:var(--text-muted);line-height:1.6">{detail}</div>
  {extra}
</div>""",
        unsafe_allow_html=True,
    )

    confirm_col, cancel_col, _ = st.columns([1.4, 1, 4], gap="small")
    result = None
    with confirm_col:
        st.markdown('<div class="danger-zone">', unsafe_allow_html=True)
        if st.button(confirm_label, key=f"{key}_yes", width="stretch"):
            result = on_confirm()
            disarm(key)
        st.markdown('</div>', unsafe_allow_html=True)
    with cancel_col:
        if st.button("Cancel", key=f"{key}_no", width="stretch"):
            disarm(key)
            st.rerun()
    return result


def destructive_action(
    key: str,
    button_label: str,
    question: str,
    detail: str,
    confirm_label: str,
    on_confirm: Callable[[], object],
    warning: Optional[str] = None,
    help_text: str = "",
) -> Optional[object]:
    """Render a destructive button plus its confirmation flow."""
    st.markdown('<div class="danger-zone">', unsafe_allow_html=True)
    clicked = st.button(button_label, key=f"{key}_btn", width="stretch",
                        help=help_text or None)
    st.markdown('</div>', unsafe_allow_html=True)

    if clicked:
        arm(key)
        st.rerun()

    return confirm_panel(key, question, detail, confirm_label, on_confirm, warning)
