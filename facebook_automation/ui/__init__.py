"""Presentation layer for the Streamlit dashboard.

Namespaced under ``ui`` rather than top-level ``components``/``utils`` packages:
a top-level ``utils/`` would shadow the existing ``utils.py`` module that every
other part of the application imports, breaking the whole app at import time.

Layout::

    ui/theme.py        design tokens + global CSS (single source of styling truth)
    ui/analytics.py    pure data derivation, no Streamlit imports, fully testable
    ui/components/     reusable render helpers (cards, charts, tables, ...)
    ui/views/          one module per navigable page
"""
