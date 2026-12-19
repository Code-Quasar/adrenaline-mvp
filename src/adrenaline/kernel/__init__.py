"""The engine kernel: how layers, groups and capabilities describe themselves.

Every folder under `adrenaline/` (except `core` and `kernel`) is a node of the
engine graph and carries a `manifest.py`. The kernel discovers them, checks
their declared dependencies against the real imports, builds the live graph,
constructs capabilities through their factories and decides, per run mode,
what may really run. Nothing in a layer is registered by hand.
"""
