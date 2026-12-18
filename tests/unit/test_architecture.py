"""Dependency rules between modules, enforced by reading imports.

A new top-level module must be added to ALLOWED before it can import or be
imported, which forces a conscious decision about where it sits.
"""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[2] / "src" / "adrenaline"

ALLOWED: dict[str, set[str]] = {
    "core": set(),
    "db": {"core"},
    "foundation": {"core"},
    "assets": {"core", "db"},
    "tenancy": {"core", "db"},
    "media": {"core"},
    "generation": {"core", "foundation"},
    "production": {"core", "db", "foundation", "generation", "media", "assets"},
    "intelligence": {"core", "db", "foundation", "assets"},
    "bootstrap": {"core", "db", "foundation", "assets", "tenancy", "intelligence"},
    # Developer tools sit at the edge, like an HTTP router: wiring only.
    "lab": {"core", "db", "foundation", "generation", "production", "tenancy", "bootstrap"},
    "api": {
        "core",
        "db",
        "foundation",
        "generation",
        "production",
        "tenancy",
        "bootstrap",
        "assets",
    },
}
# The table registry and migrations exist to see every module's tables.
REGISTRY_MODULES = ("adrenaline.db.models", "adrenaline.db.migrations")


def module_name(path: Path) -> str:
    parts = path.relative_to(PACKAGE.parent).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imports_of(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def area(module: str) -> str:
    return module.split(".")[1] if "." in module else ""


def sources() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


def test_every_module_has_a_rule() -> None:
    areas = {area(module_name(p)) for p in sources()} - {""}
    assert areas <= set(ALLOWED), f"add rules for {areas - set(ALLOWED)}"


def test_modules_depend_only_on_what_they_may() -> None:
    violations: list[str] = []
    for path in sources():
        module = module_name(path)
        if module.startswith(REGISTRY_MODULES) or area(module) == "":
            continue
        own = area(module)
        for imported in imports_of(path):
            if not imported.startswith("adrenaline."):
                continue
            target = area(imported)
            if target != own and target not in ALLOWED[own]:
                violations.append(f"{module} imports {imported}")
    assert not violations, "\n".join(violations)


def test_provider_sdks_stay_in_foundation() -> None:
    violations = [
        f"{module_name(p)} imports {name}"
        for p in sources()
        if area(module_name(p)) != "foundation"
        for name in imports_of(p)
        if name == "google" or name.startswith("google.")
    ]
    assert not violations, "\n".join(violations)
