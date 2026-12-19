"""The engine's rules, derived from the manifests and checked against the source.

A new branch, group, feature, tool or middleware is checked as soon as its
folder exists.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from adrenaline.kernel.__main__ import SNAPSHOT, snapshot_text
from adrenaline.kernel.checks import problems
from adrenaline.kernel.contract import Area
from adrenaline.kernel.registry import ROOT, Registry
from adrenaline.kernel.scaffold import sync_dependencies


def test_every_rule_holds() -> None:
    found = problems(Registry.discover())
    assert not found, "\n".join(found)


def test_the_committed_graph_is_current() -> None:
    assert SNAPSHOT.read_text(encoding="utf-8") == snapshot_text(Registry.discover()), (
        "the engine graph changed: run `uv run python -m adrenaline.kernel snapshot`"
    )


def test_the_graph_lists_every_node_once() -> None:
    registry = Registry.discover()
    graph = json.loads(snapshot_text(registry))
    assert sorted(node["id"] for node in graph["nodes"]) == sorted(registry.nodes)
    assert graph["layers"][0] == "studio"
    assert graph["layers"][-1] == "platform"
    features = [layer for layer in graph["layers"] if registry.area(layer) is Area.FEATURE]
    assert features == ["understand", "decide", "plan", "make", "evaluate"]


def test_the_middleware_chain_is_in_order() -> None:
    graph = json.loads(snapshot_text(Registry.discover()))
    assert graph["middleware"] == [
        "middleware.scope",
        "middleware.settings",
        "middleware.mode",
        "middleware.cost",
        "middleware.approval",
        "middleware.policy",
        "middleware.ledger",
        "middleware.quality",
    ]


@pytest.fixture
def package(tmp_path: Path) -> Path:
    root = tmp_path / "adrenaline"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns("__pycache__"))
    return root


def test_a_feature_may_not_import_middleware(package: Path) -> None:
    code = package / "make" / "image" / "capability.py"
    code.write_text(
        code.read_text() + "\nfrom adrenaline.middleware.cost.capability import PricingCatalog\n"
    )
    sync_dependencies(Registry.discover(package))
    found = problems(Registry.discover(package))
    assert any("a feature may not import middleware.cost" in problem for problem in found)


def test_the_platform_may_not_import_a_feature(package: Path) -> None:
    code = package / "platform" / "media" / "capability.py"
    code.write_text(
        code.read_text() + "\nfrom adrenaline.make.image.schemas import KeyframeBrief\n"
    )
    sync_dependencies(Registry.discover(package))
    found = problems(Registry.discover(package))
    assert any("a platform may not import make.image" in problem for problem in found)


def test_a_branch_handoff_may_not_import_middleware(package: Path) -> None:
    code = package / "decide" / "handoff.py"
    code.write_text(
        code.read_text() + "\nfrom adrenaline.middleware.cost.capability import PricingCatalog\n"
    )
    found = problems(Registry.discover(package))
    assert any(
        "decide: shared code in a feature may not import middleware.cost" in p for p in found
    )


def test_a_branch_hands_on_what_its_handoff_defines(package: Path) -> None:
    code = package / "plan" / "handoff.py"
    code.write_text(code.read_text().replace("class ProductionPlan(", "class Plan("))
    found = problems(Registry.discover(package))
    assert "plan: hands on ProductionPlan, which handoff.py does not define" in found


def test_a_planned_node_keeps_its_design_and_gains_its_schema_imports(package: Path) -> None:
    sync_dependencies(Registry.discover(package))
    manifest = (package / "decide" / "strategy" / "manifest.py").read_text()
    assert '"understand.audience"' in manifest


def test_reading_the_graph_loads_no_heavy_dependency() -> None:
    """Manifests are data: the map is drawn without SDKs, drivers or web frameworks."""
    script = (
        "import sys\n"
        "from adrenaline.kernel.graph import GraphBuilder\n"
        "from adrenaline.kernel.registry import Registry\n"
        "GraphBuilder(Registry.discover()).build()\n"
        "heavy = {'google', 'sqlalchemy', 'fastapi', 'psycopg', 'httpx'}\n"
        "print(sorted({m.split('.')[0] for m in sys.modules} & heavy))\n"
    )
    loaded = subprocess.run(
        [sys.executable, "-c", script], check=True, capture_output=True, text=True
    ).stdout.strip()
    assert loaded == "[]"
