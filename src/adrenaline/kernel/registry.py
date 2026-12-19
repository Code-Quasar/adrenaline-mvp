"""Discovery: every `manifest.py` under the package becomes a node.

The registry is read from the file system each time it is built, so adding a
folder with a manifest changes the graph with no other edit. Imports are read
from source (never executed) to derive the real dependency edges.
"""

import ast
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

from adrenaline.kernel.contract import (
    Area,
    CapabilityManifest,
    GroupManifest,
    Kind,
    LayerManifest,
    Manifest,
    Status,
)

PACKAGE = "adrenaline"
ROOT = Path(__file__).resolve().parent.parent
# Shared by everything and not part of the graph.
OUTSIDE = frozenset({"core", "kernel"})
MANIFEST = "manifest"
BEHAVIOUR = "capability"
# A feature's tools live in `<feature>/tools/<tool>/`; the `tools` folder is not a node.
TOOLS = "tools"


class RegistryError(Exception):
    """A manifest is missing, malformed or contradicts the code."""


@dataclass(frozen=True, slots=True)
class Node:
    id: str
    manifest: Manifest
    path: Path

    @property
    def kind(self) -> Kind:
        return self.manifest.kind

    @property
    def layer(self) -> str:
        return self.id.split(".", 1)[0]

    @property
    def parent(self) -> str | None:
        if "." not in self.id:
            return None
        parent = self.id.rsplit(".", 1)[0]
        return parent.removesuffix(f".{TOOLS}") if parent.endswith(f".{TOOLS}") else parent

    @property
    def implemented(self) -> bool:
        """Behaviour exists: a `capability.py`, or a `__main__.py` for a command line."""
        return any((self.path / name).is_file() for name in (f"{BEHAVIOUR}.py", "__main__.py"))

    @property
    def module(self) -> str:
        return f"{PACKAGE}.{self.id}"


@dataclass(frozen=True, slots=True)
class Edge:
    source: str
    target: str


@dataclass(slots=True)
class Registry:
    root: Path = ROOT
    nodes: dict[str, Node] = field(default_factory=dict[str, Node])

    @classmethod
    def discover(cls, root: Path = ROOT) -> Registry:
        registry = cls(root=root)
        for path in sorted(root.rglob(f"{MANIFEST}.py")):
            folder = path.parent
            parts = folder.relative_to(root).parts
            if not parts or parts[0] in OUTSIDE or "__pycache__" in parts:
                continue
            node_id = ".".join(parts)
            registry.nodes[node_id] = Node(node_id, load_manifest(node_id, path), folder)
        return registry

    # Lookups -------------------------------------------------------------

    def get(self, node_id: str) -> Node:
        try:
            return self.nodes[node_id]
        except KeyError:
            raise RegistryError(f"no node {node_id!r}") from None

    def layers(self) -> list[Node]:
        nodes = [n for n in self.nodes.values() if n.kind is Kind.LAYER]
        return sorted(nodes, key=lambda n: _layer(n).rank)

    def children(self, node_id: str | None) -> list[Node]:
        return [n for n in self.nodes.values() if n.parent == node_id]

    def capabilities(self) -> list[Node]:
        """Every node that does work: features, tools, middleware, platform parts."""
        return [n for n in self.nodes.values() if isinstance(n.manifest, CapabilityManifest)]

    def middleware(self) -> list[Node]:
        """The middleware chain, in order."""
        found = [n for n in self.nodes.values() if n.kind is Kind.MIDDLEWARE]
        return sorted(found, key=lambda n: getattr(n.manifest, "order", 0))

    def rank(self, node_id: str) -> int:
        return _layer(self.get(node_id.split(".", 1)[0])).rank

    def area(self, node_id: str) -> Area:
        return _layer(self.get(node_id.split(".", 1)[0])).area

    def owner(self, module: str) -> Node | None:
        """The deepest node whose package contains `module`."""
        if not module.startswith(f"{PACKAGE}."):
            return None
        parts = module.split(".")[1:]
        for size in range(len(parts), 0, -1):
            node = self.nodes.get(".".join(parts[:size]))
            if node is not None:
                return node
        return None

    def status(self, node_id: str) -> Status:
        node = self.get(node_id)
        if isinstance(node.manifest, CapabilityManifest):
            if not node.implemented:
                return Status.PLANNED
            return Status.PARTIAL if node.manifest.partial else Status.WORKING
        statuses = {self.status(child.id) for child in self.children(node_id)}
        if not statuses or statuses == {Status.PLANNED}:
            return Status.PLANNED
        return Status.WORKING if statuses == {Status.WORKING} else Status.PARTIAL

    # Source facts ----------------------------------------------------------

    def files(self, node_id: str) -> list[Path]:
        """Python files that belong to this node and not to a deeper one."""
        node = self.get(node_id)
        own: list[Path] = []
        for path in sorted(node.path.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            owner = self.owner(_module_of(self.root, path))
            if owner is not None and owner.id == node_id:
                own.append(path)
        return own

    def imports(self, node_id: str) -> dict[str, set[str]]:
        """Modules of other nodes imported by this node, keyed by owning node."""
        found: dict[str, set[str]] = {}
        for path in self.files(node_id):
            for module in imports_of(path, self.root):
                owner = self.owner(module)
                if owner is None or node_id == owner.id or node_id.startswith(f"{owner.id}."):
                    continue  # its own code, or code its parent group shares
                found.setdefault(owner.id, set()).add(module)
        return found

    @property
    def edges(self) -> list[Edge]:
        edges: list[Edge] = []
        for node in self.capabilities():
            manifest = node.manifest
            if isinstance(manifest, CapabilityManifest):
                for target in manifest.depends_on:
                    edges.append(Edge(node.id, target))
        return edges


def imports_of(path: Path, root: Path = ROOT) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
        elif isinstance(node, ast.ImportFrom) and node.level:
            level = node.level - 1 if path.name == "__init__.py" else node.level
            base = _module_of(root, path)
            package = base.rsplit(".", level)[0] if level else base
            names.append(f"{package}.{node.module}" if node.module else package)
    return names


def _module_of(root: Path, path: Path) -> str:
    parts = path.relative_to(root.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _layer(node: Node) -> LayerManifest:
    if not isinstance(node.manifest, LayerManifest):
        raise RegistryError(f"{node.id} is not a layer")
    return node.manifest


def load_manifest(node_id: str, path: Path) -> Manifest:
    """Executes the manifest file afresh, so an edited manifest shows without a restart."""
    spec = importlib.util.spec_from_file_location(f"_manifest.{node_id}", path)
    if spec is None or spec.loader is None:
        raise RegistryError(f"cannot read {path}")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        raise RegistryError(f"{node_id}/manifest.py failed to load: {error}") from error
    manifest = getattr(module, "MANIFEST", None)
    if not isinstance(manifest, LayerManifest | GroupManifest | CapabilityManifest):
        raise RegistryError(f"{node_id}/manifest.py must define MANIFEST")
    return manifest
