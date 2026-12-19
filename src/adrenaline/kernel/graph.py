"""GraphBuilder: the registry as the JSON the engine map draws.

The output is deterministic (sorted, no timestamps) so a committed snapshot
can be compared in tests and reviewed in diffs.
"""

from typing import Any

from adrenaline.kernel.contract import (
    CapabilityManifest,
    LayerManifest,
    MiddlewareManifest,
    Status,
    ToolManifest,
)
from adrenaline.kernel.registry import Node, Registry

type Json = dict[str, Any]


class GraphBuilder:
    def __init__(self, registry: Registry) -> None:
        self._registry = registry

    def build(self) -> Json:
        registry = self._registry
        ordered = sorted(registry.nodes.values(), key=lambda n: (registry.rank(n.id), n.id))
        nodes = [self._node(node) for node in ordered]
        edges = [
            {"source": e.source, "target": e.target}
            for e in sorted(registry.edges, key=lambda e: (e.source, e.target))
        ]
        counts = {str(status): 0 for status in Status}
        for node in registry.capabilities():
            counts[str(registry.status(node.id))] += 1
        return {
            "version": 2,
            "layers": [node.id for node in registry.layers()],
            "middleware": [node.id for node in registry.middleware()],
            "nodes": nodes,
            "edges": edges,
            "counts": counts,
        }

    def _node(self, node: Node) -> Json:
        manifest = node.manifest
        data: Json = {
            "id": node.id,
            "kind": str(manifest.kind),
            "title": manifest.title,
            "summary": manifest.summary,
            "layer": node.layer,
            "area": str(self._registry.area(node.id)),
            "parent": node.parent,
            "status": str(self._registry.status(node.id)),
        }
        if isinstance(manifest, LayerManifest):
            data |= {"rank": manifest.rank, "hands_on": manifest.hands_on}
        if isinstance(manifest, ToolManifest):
            data |= {"sources": list(manifest.sources), "fills": manifest.fills}
        if isinstance(manifest, MiddlewareManifest):
            data |= {"order": manifest.order, "applies": [str(c) for c in manifest.applies]}
        if isinstance(manifest, CapabilityManifest):
            data |= {
                "cost": str(manifest.cost),
                "depends_on": list(manifest.depends_on),
                "consumes": list(manifest.consumes),
                "produces": list(manifest.produces),
                "settings": [setting.model_dump(mode="json") for setting in manifest.settings],
                "partial": manifest.partial,
            }
        return data

    def text(self) -> str:
        """The graph as an indented tree, for the terminal."""
        marks = {Status.WORKING: "●", Status.PARTIAL: "◐", Status.PLANNED: "○"}
        lines: list[str] = []

        def walk(node: Node, depth: int) -> None:
            status = self._registry.status(node.id)
            manifest = node.manifest
            cost = f"  [{manifest.cost}]" if isinstance(manifest, CapabilityManifest) else ""
            lines.append(f"{'  ' * depth}{marks[status]} {node.id}  {manifest.title}{cost}")
            for child in sorted(self._registry.children(node.id), key=lambda n: n.id):
                walk(child, depth + 1)

        area = None
        for layer in self._registry.layers():
            current = self._registry.area(layer.id)
            if current is not area:
                lines.append(f"── {current} " + "─" * 40)
                area = current
            walk(layer, 0)
        counts = self.build()["counts"]
        lines.append("")
        lines.append(
            f"● working {counts['working']}   ◐ partial {counts['partial']}   "
            f"○ planned {counts['planned']}"
        )
        return "\n".join(lines)
