"""One module per navigable screen.

Every view takes a :class:`ui.views.context.DashboardData` snapshot and renders
it. Views never load files themselves — the snapshot is built once per script
run so all screens agree on the same data.
"""
