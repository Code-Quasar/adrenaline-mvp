"""Finds every node's tables for Alembic: by convention, a node's `models.py`.

A new sub-layer with tables needs no edit here; its `models.py` is imported
because its folder is a node of the engine graph.
"""

import importlib

from adrenaline.kernel.registry import Registry


def import_all_models() -> None:
    for node in Registry.discover().nodes.values():
        if (node.path / "models.py").is_file():
            importlib.import_module(f"{node.module}.models")
