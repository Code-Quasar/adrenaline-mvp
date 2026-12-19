"""Rules every node must follow, checked against the source itself.

These replace a hand-kept table of which module may import which: the rules
derive from the manifests, so a new sub-layer is checked the moment its folder
exists.
"""

from adrenaline.kernel.contract import MAY_IMPORT, Area, CapabilityManifest, Kind
from adrenaline.kernel.registry import OUTSIDE, PACKAGE, ROOT, TOOLS, Registry, imports_of
from adrenaline.kernel.step import step_class, step_types

# Files at the package root that belong to no layer.
ROOT_FILES = frozenset({"__init__.py", "bootstrap.py"})
PROVIDER_SDKS = ("google",)
# The module in a branch folder that defines what the branch hands on.
HANDOFF = "handoff"


def problems(registry: Registry) -> list[str]:
    found: list[str] = []
    found += _shape(registry)
    found += _orphans(registry)
    for node in registry.capabilities():
        found += _dependencies(registry, node.id)
    found += _shared_code(registry)
    found += _cycles(registry)
    found += _provider_sdks(registry)
    found += _step_types(registry)
    return found


def _step_types(registry: Registry) -> list[str]:
    """A step's manifest says what it consumes and produces exactly as its types do."""
    found: list[str] = []
    if registry.root != ROOT:
        return found  # only the installed package can be imported to read its types
    for node in registry.capabilities():
        manifest = node.manifest
        if not (node.implemented and isinstance(manifest, CapabilityManifest)):
            continue
        try:
            step = step_class(node.id)
        except TypeError as error:
            found.append(f"{node.id}: {error}")
            continue
        if step is None:
            continue
        consumes, produces = step_types(step)
        if (consumes, produces) != (manifest.consumes, manifest.produces):
            found.append(
                f"{node.id}: {step.__name__} consumes {list(consumes)} and produces "
                f"{list(produces)}, but its manifest says {list(manifest.consumes)} and "
                f"{list(manifest.produces)}; run `python -m adrenaline.kernel sync`"
            )
    return found


def _shape(registry: Registry) -> list[str]:
    found: list[str] = []
    ranks: dict[int, str] = {}
    for node in registry.nodes.values():
        if node.parent is None and node.kind is not Kind.LAYER:
            found.append(f"{node.id}: a top-level folder must be a layer")
        if node.parent is not None and node.kind is Kind.LAYER:
            found.append(f"{node.id}: a layer must be a top-level folder")
        if node.parent is not None and node.parent not in registry.nodes:
            found.append(f"{node.id}: parent folder {node.parent} has no manifest.py")
        if node.kind in (Kind.LAYER, Kind.GROUP) and node.implemented:
            found.append(f"{node.id}: only a capability has a capability.py")
        if node.parent is None:
            continue
        area = registry.area(node.id)
        in_tools = node.id.rsplit(".", 2)[-2] == TOOLS if node.id.count(".") >= 2 else False
        if (node.kind is Kind.TOOL) != in_tools:
            found.append(f"{node.id}: a tool lives in <feature>/{TOOLS}/<tool>/, and only a tool")
        if node.kind is Kind.TOOL and area is not Area.FEATURE:
            found.append(f"{node.id}: tools belong to features")
        if node.kind is Kind.TOOL and registry.nodes.get(node.parent or "", node).kind in (
            Kind.LAYER,
            Kind.GROUP,
        ):
            found.append(f"{node.id}: a tool's parent must be a feature")
        if (node.kind is Kind.MIDDLEWARE) != (area is Area.MIDDLEWARE):
            found.append(f"{node.id}: the middleware area holds middleware, and only it does")
        if not (node.path / "__init__.py").is_file():
            found.append(f"{node.id}: missing __init__.py")
    for layer in registry.layers():
        hands_on = getattr(layer.manifest, "hands_on", None)
        handoff = layer.path / f"{HANDOFF}.py"
        if hands_on and not (
            handoff.is_file() and f"class {hands_on}(" in handoff.read_text(encoding="utf-8")
        ):
            found.append(f"{layer.id}: hands on {hands_on}, which {HANDOFF}.py does not define")
        rank = getattr(layer.manifest, "rank", 0)
        if rank in ranks:
            found.append(f"{layer.id}: rank {rank} is already used by {ranks[rank]}")
        ranks[rank] = layer.id
    return found


def _orphans(registry: Registry) -> list[str]:
    """Every module lives in a node, so nothing escapes the graph."""
    found: list[str] = []
    for path in sorted(registry.root.rglob("*.py")):
        relative = path.relative_to(registry.root)
        if "__pycache__" in relative.parts or relative.parts[0] in OUTSIDE:
            continue
        if len(relative.parts) == 1:
            if relative.name not in ROOT_FILES:
                found.append(f"{relative}: a module at the package root belongs in a layer")
        elif registry.owner(".".join((PACKAGE, *relative.with_suffix("").parts))) is None:
            found.append(f"{relative}: no manifest.py in or above its folder")
    return found


def _dependencies(registry: Registry, node_id: str) -> list[str]:
    node = registry.get(node_id)
    manifest = node.manifest
    if not isinstance(manifest, CapabilityManifest):
        return []
    found: list[str] = []
    imported = registry.imports(node_id)
    for target in manifest.depends_on:
        if target not in registry.nodes:
            found.append(f"{node_id}: depends on unknown node {target}")
    declared, real = set(manifest.depends_on), set(imported)
    for missing in sorted(real - declared):
        found.append(f"{node_id}: imports {missing} but does not list it in depends_on")
    for stale in sorted(declared - real):
        if node.implemented:
            found.append(f"{node_id}: lists {stale} in depends_on but never imports it")
    source_area = registry.area(node_id)
    for target, modules in sorted(imported.items()):
        if target.startswith(f"{node_id}.") or node_id.startswith(f"{target}."):
            continue
        target_area = registry.area(target)
        if target_area not in MAY_IMPORT[source_area]:
            found.append(
                f"{node_id}: a {source_area} may not import {target} ({target_area}); "
                + (
                    "the kernel applies middleware around features"
                    if target_area is Area.MIDDLEWARE
                    else "imports go from app to features and middleware, then platform"
                )
            )
        for module in sorted(modules):
            found += _public(registry, node_id, target, module)
    return found


def _shared_code(registry: Registry) -> list[str]:
    """Code in a layer or group folder (a branch's handoff, shared helpers) obeys the same rules.

    It may use its own sub-nodes' public modules, and other nodes only as its
    area may import them.
    """
    found: list[str] = []
    for node in registry.nodes.values():
        if node.kind not in (Kind.LAYER, Kind.GROUP):
            continue
        source_area = registry.area(node.id)
        for target, modules in sorted(registry.imports(node.id).items()):
            inside = target.startswith(f"{node.id}.")
            if not inside and registry.area(target) not in MAY_IMPORT[source_area]:
                found.append(
                    f"{node.id}: shared code in a {source_area} may not import {target} "
                    f"({registry.area(target)})"
                )
            for module in sorted(modules):
                found += _public(registry, node.id, target, module)
    return found


def _public(registry: Registry, source: str, target: str, module: str) -> list[str]:
    node = registry.get(target)
    if registry.get(source).parent == target or source.startswith(f"{target}."):
        return []  # a group's shared code is open to its own sub-layers
    if not isinstance(node.manifest, CapabilityManifest):
        return []  # code a group shares is public by definition
    name = module.removeprefix(f"{node.module}.").split(".")[0]
    if module == node.module or name in node.manifest.public:
        return []
    return [f"{source}: imports {module}, which {target} does not make public"]


def _cycles(registry: Registry) -> list[str]:
    """Calls go one way: no node depends on itself through others."""
    graph: dict[str, list[str]] = {}
    for edge in registry.edges:
        graph.setdefault(edge.source, []).append(edge.target)
    found: list[str] = []
    state: dict[str, int] = {}

    def visit(node: str, trail: list[str]) -> None:
        state[node] = 1
        for target in graph.get(node, []):
            if state.get(target) == 1:
                found.append("cycle: " + " -> ".join([*trail, node, target]))
            elif target not in state:
                visit(target, [*trail, node])
        state[node] = 2

    for node in sorted(graph):
        if node not in state:
            visit(node, [])
    return found


def _provider_sdks(registry: Registry) -> list[str]:
    """Provider SDKs are imported only in the platform."""
    found: list[str] = []
    for path in sorted(registry.root.rglob("*.py")):
        relative = path.relative_to(registry.root)
        if relative.parts[0] == "platform" or "__pycache__" in relative.parts:
            continue
        for name in imports_of(path, registry.root):
            if name.split(".")[0] in PROVIDER_SDKS:
                found.append(f"{relative}: imports {name}; provider SDKs stay in the platform")
    return found
