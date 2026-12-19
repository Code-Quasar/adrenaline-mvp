"""The engine command line.

uv run python -m adrenaline.kernel graph              # the engine as a tree
uv run python -m adrenaline.kernel graph --json       # the graph the engine map draws
uv run python -m adrenaline.kernel check              # every rule, against the source
uv run python -m adrenaline.kernel snapshot           # refresh docs/engine-graph.json
uv run python -m adrenaline.kernel new decide.environment.weather --title Weather
uv run python -m adrenaline.kernel new decide.style.tools.from_image --cost reasoning
uv run python -m adrenaline.kernel new middleware.audit --order 75 --title Audit
uv run python -m adrenaline.kernel new review --rank 6 --title Review   # a new feature branch
uv run python -m adrenaline.kernel implement decide.environment.weather --kind reasoning
"""

import argparse
import json
import sys
from pathlib import Path

from adrenaline.kernel.checks import problems
from adrenaline.kernel.contract import Area, CostClass, Kind
from adrenaline.kernel.graph import GraphBuilder
from adrenaline.kernel.registry import ROOT, Registry
from adrenaline.kernel.scaffold import (
    Scaffold,
    ScaffoldError,
    StepKind,
    sync_dependencies,
    sync_step_types,
)

SNAPSHOT = ROOT.parents[1] / "docs" / "engine-graph.json"


def snapshot_text(registry: Registry) -> str:
    return json.dumps(GraphBuilder(registry).build(), indent=2, ensure_ascii=False) + "\n"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m adrenaline.kernel")
    commands = parser.add_subparsers(dest="command", required=True)

    graph = commands.add_parser("graph", help="print the engine graph")
    graph.add_argument("--json", action="store_true", help="print the JSON the engine map draws")

    commands.add_parser("check", help="check every manifest against the source")
    commands.add_parser("snapshot", help=f"write {SNAPSHOT.name} for review and CI")
    commands.add_parser(
        "sync",
        help="rewrite every depends_on from the imports and each step's types, then snapshot",
    )

    new = commands.add_parser("new", help="scaffold a layer, group or capability")
    new.add_argument(
        "id", help="dotted path, e.g. decide.environment.weather or decide.style.tools.from_image"
    )
    new.add_argument("--kind", choices=[str(k) for k in Kind])
    new.add_argument("--title")
    new.add_argument("--summary")
    new.add_argument("--cost", choices=[str(c) for c in CostClass], default="free")
    new.add_argument("--rank", type=int, help="position of a new layer, 1 is the top")
    new.add_argument("--area", choices=[str(a) for a in Area], default="feature")
    new.add_argument("--order", type=int, help="place of new middleware in the chain")
    new.add_argument(
        "--setting",
        action="append",
        default=[],
        metavar="NAME=SUMMARY",
        help="a merchant-facing setting (repeatable)",
    )

    implement = commands.add_parser(
        "implement", help="add capability.py and a test to a planned node; a feature as a step"
    )
    implement.add_argument("id")
    implement.add_argument(
        "--kind",
        choices=[str(k) for k in StepKind],
        help="for a feature: how its step works (reasoning, media, job or compute)",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        match args.command:
            case "graph":
                registry = Registry.discover()
                graph = GraphBuilder(registry)
                print(snapshot_text(registry) if args.json else graph.text() + "\n", end="")
                return 0
            case "check":
                return _check(Registry.discover())
            case "snapshot":
                SNAPSHOT.write_text(snapshot_text(Registry.discover()), encoding="utf-8")
                print(f"wrote {SNAPSHOT}")
                return 0
            case "sync":
                changed = sync_dependencies(Registry.discover())
                changed += sync_step_types(Registry.discover())
                for path in sorted(set(changed)):
                    print(f"updated {_shown(path)}")
                SNAPSHOT.write_text(snapshot_text(Registry.discover()), encoding="utf-8")
                return _check(Registry.discover())
            case "new":
                kind = Kind(args.kind) if args.kind else None
                written = Scaffold().new(
                    args.id,
                    kind=kind,
                    title=args.title,
                    summary=args.summary,
                    cost=CostClass(args.cost),
                    rank=args.rank,
                    area=Area(args.area),
                    order=args.order,
                    settings=tuple(_setting(text) for text in args.setting),
                )
            case _:
                step = StepKind(args.kind) if args.kind else None
                written = Scaffold().implement(args.id, step)
    except ScaffoldError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for path in written:
        print(f"created {_shown(path)}")
    print("next: fill in the TODOs; `sync` keeps the manifest in step with the code")
    return 0


def _check(registry: Registry) -> int:
    found = problems(registry)
    for problem in found:
        print(problem)
    if not found:
        print(f"ok: {len(registry.nodes)} nodes")
    return 1 if found else 0


def _setting(text: str) -> tuple[str, str]:
    name, _, summary = text.partition("=")
    if not name.strip() or not summary.strip():
        raise ScaffoldError(f"--setting {text!r}: use NAME=SUMMARY")
    return name.strip(), summary.strip()


def _shown(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT.parents[1]))
    except ValueError:
        return str(path)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
