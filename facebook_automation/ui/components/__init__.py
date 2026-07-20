"""Reusable render helpers.

Each module owns one visual concern and returns/renders markup built from the
tokens in :mod:`ui.theme`. No module here reads the filesystem or manages
process state — they receive already-derived data from :mod:`ui.analytics` and
:mod:`service`.
"""
