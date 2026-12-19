"""The scaffold: new layers, groups and capabilities are made by command.

`new` creates the folder, its `__init__.py` and `manifest.py` (a planned node,
red on the map), and any missing parent folders as groups. `implement` adds
`capability.py` with a `build` factory and a starter test, which turns the
node green once it does real work.

A feature is a step, so implementing one names its kind: `reasoning` (an LLM
answer), `media` (a model makes one file), `job` (a model runs a long job) or
`compute` (local code). The step's brief and result go in `schemas.py`, next
to any section types already designed there; a reasoning step's instructions
go in `prompts/system.md`. Platform nodes get a plain service, middleware a
`Middleware`.
"""

import keyword
import re
import textwrap
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from adrenaline.kernel.contract import Area, CapabilityManifest, CostClass, Kind
from adrenaline.kernel.registry import (
    OUTSIDE,
    PACKAGE,
    ROOT,
    TOOLS,
    Registry,
    RegistryError,
    load_manifest,
)
from adrenaline.kernel.step import step_class, step_types

_SEGMENT = re.compile(r"^[a-z][a-z0-9_]*$")


class ScaffoldError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Scaffold:
    root: Path = ROOT
    tests: Path = ROOT.parents[1] / "tests" / "unit"

    def new(
        self,
        node_id: str,
        *,
        kind: Kind | None = None,
        title: str | None = None,
        summary: str | None = None,
        cost: CostClass = CostClass.FREE,
        rank: int | None = None,
        area: Area = Area.FEATURE,
        order: int | None = None,
        settings: tuple[tuple[str, str], ...] = (),
    ) -> list[Path]:
        """Scaffold a node. `<feature>.tools.<name>` makes a tool of that feature."""
        parts = _parts(node_id)
        layer_id = node_id.split(".", 1)[0]
        kind = kind or self._kind(parts)
        if (kind is Kind.LAYER) != (len(parts) == 1):
            raise ScaffoldError("a layer is a top-level folder, and only a layer is")
        if (kind is Kind.TOOL) != (len(parts) >= 3 and parts[-2] == TOOLS):
            raise ScaffoldError(f"a tool is made as <feature>.{TOOLS}.<name>, and only a tool")
        if (self.root.joinpath(*parts) / "manifest.py").exists():
            raise ScaffoldError(f"{node_id} already exists")
        if kind is Kind.LAYER and rank is None:
            raise ScaffoldError("a new layer needs --rank (1 is the top)")
        if kind is Kind.MIDDLEWARE and order is None:
            raise ScaffoldError("middleware needs --order, its place in the chain")
        if kind is Kind.TOOL and not (self.root.joinpath(*parts[:-2]) / "manifest.py").exists():
            raise ScaffoldError(f"feature {'.'.join(parts[:-2])} does not exist; create it first")
        written: list[Path] = []
        for size in range(1, len(parts)):
            folder = self.root.joinpath(*parts[:size])
            if parts[size - 1] == TOOLS:
                if not (folder / "__init__.py").exists():
                    written.append(_write(folder / "__init__.py", '"""Tools of this feature."""\n'))
                continue
            if not (folder / "manifest.py").exists():
                if size == 1:
                    raise ScaffoldError(f"layer {layer_id} does not exist; create it first")
                written += self._write_node(parts[:size], Kind.GROUP, None, None, cost, None, ())
        written += self._write_node(
            parts, kind, title, summary, cost, rank, settings, area=area, order=order
        )
        return written

    def _kind(self, parts: tuple[str, ...]) -> Kind:
        layer_id = parts[0]
        if len(parts) == 1:
            return Kind.LAYER
        if len(parts) >= 3 and parts[-2] == TOOLS:
            return Kind.TOOL
        path = self.root / layer_id / "manifest.py"
        try:
            layer = load_manifest(layer_id, path) if path.exists() else None
        except RegistryError:
            layer = None
        if getattr(layer, "area", None) is Area.MIDDLEWARE:
            return Kind.MIDDLEWARE
        return Kind.CAPABILITY

    def implement(self, node_id: str, kind: StepKind | None = None) -> list[Path]:
        """Add behaviour to a planned node: a step of `kind` for a feature."""
        parts = _parts(node_id)
        folder = self.root.joinpath(*parts)
        manifest = (folder / "manifest.py").read_text(encoding="utf-8") if folder.exists() else ""
        if not any(f"{cls}(" in manifest for cls in _WORKING_KINDS):
            raise ScaffoldError(f"{node_id} is not a capability; scaffold it with new first")
        if (folder / "capability.py").exists():
            raise ScaffoldError(f"{node_id} is already implemented")
        area = self._area(parts[0])
        middleware = "MiddlewareManifest(" in manifest
        if area is Area.FEATURE and kind is None:
            raise ScaffoldError(
                f"{node_id} is a feature, so it is a step: pass --kind "
                f"({', '.join(str(k) for k in StepKind)})"
            )
        if area is not Area.FEATURE and kind is not None:
            raise ScaffoldError("only a feature is a step; leave out --kind")
        name = _pascal(parts[-1])
        names = {"name": name, "module": ".".join((PACKAGE, *parts)), "node_id": node_id}
        written: list[Path] = []
        if kind is None:
            template = _MIDDLEWARE if middleware else _SERVICE
            written.append(_write(folder / "capability.py", template.format(**names)))
            test = _TEST_BUILT.format(cls=name, leaf=parts[-1], **names)
        else:
            schemas = folder / "schemas.py"
            text = schemas.read_text(encoding="utf-8") if schemas.exists() else _SCHEMAS_HEAD
            result = "Rendered" if kind in (StepKind.MEDIA, StepKind.JOB) else name
            wanted = [(f"{name}Brief", "FrozenSchema", "What the step is given.")]
            if kind in (StepKind.MEDIA, StepKind.JOB):
                wanted.append((f"{name}Request", "FrozenRequest", "What the model receives."))
            else:
                wanted.append((name, "FrozenSchema", "What the step returns: its section."))
            added = _add_classes(text, wanted)
            if added != text or not schemas.exists():
                written.append(_write(schemas, added))
            template = _STEPS[kind]
            written.append(_write(folder / "capability.py", template.format(**names)))
            if kind is StepKind.REASONING:
                prompt = folder / "prompts" / "system.md"
                written.append(_write(prompt, _SYSTEM.format(title=parts[-1].replace("_", " "))))
                test = _TEST_REASONING.format(result=result, leaf=parts[-1], **names)
            else:
                test = _TEST_STEP.format(result=result, leaf=parts[-1], **names)
        for size in range(len(parts)):
            init = self.tests.joinpath(*parts[:size]) / "__init__.py"
            if not init.exists():
                written.append(_write(init, ""))
        written.append(_write(self.tests.joinpath(*parts[:-1]) / f"test_{parts[-1]}.py", test))
        # The new code imports what it is built on: record it in the manifest at once.
        written += [
            path for path in sync_dependencies(Registry.discover(self.root)) if path not in written
        ]
        return written

    def _area(self, layer_id: str) -> Area:
        path = self.root / layer_id / "manifest.py"
        try:
            layer = load_manifest(layer_id, path) if path.exists() else None
        except RegistryError:
            layer = None
        return getattr(layer, "area", Area.FEATURE)

    def _write_node(
        self,
        parts: tuple[str, ...],
        kind: Kind,
        title: str | None,
        summary: str | None,
        cost: CostClass,
        rank: int | None,
        settings: tuple[tuple[str, str], ...],
        *,
        area: Area = Area.FEATURE,
        order: int | None = None,
    ) -> list[Path]:
        folder = self.root.joinpath(*parts)
        title = title or parts[-1].replace("_", " ").capitalize()
        summary = summary or f"TODO: what {title.lower()} decides or makes."
        written: list[Path] = []
        if not (folder / "__init__.py").exists():
            docstring = "\n".join(textwrap.wrap(summary, 88))
            written.append(_write(folder / "__init__.py", f'"""{title}.\n\n{docstring}\n"""\n'))
        lines = textwrap.wrap(summary, 84, drop_whitespace=False)
        pieces = "\n".join(f"        {_str(piece)}" for piece in lines)
        shown = f"(\n{pieces}\n    )" if len(lines) > 1 else _str(summary)
        fields = [f"    title={_str(title)},", f"    summary={shown},"]
        match kind:
            case Kind.LAYER:
                head = _HEAD.format(names="Area, LayerManifest", cls="LayerManifest")
                fields.append(f"    area=Area.{area.name},")
                fields.append(f"    rank={rank},")
            case Kind.GROUP:
                head = _HEAD.format(names="GroupManifest", cls="GroupManifest")
            case _:
                cls = {
                    Kind.TOOL: "ToolManifest",
                    Kind.MIDDLEWARE: "MiddlewareManifest",
                }.get(kind, "CapabilityManifest")
                names = f"{cls}, CostClass" + (", Setting" if settings else "")
                head = _HEAD.format(names=", ".join(sorted(names.split(", "))), cls=cls)
                fields.append(f"    cost=CostClass.{cost.name},")
                if kind is Kind.MIDDLEWARE:
                    fields.append(f"    order={order},")
                if settings:
                    fields.append("    settings=(")
                    for name, text in settings:
                        wrapped = textwrap.wrap(text, 72, drop_whitespace=False)
                        lines = "\n".join(f"                {_str(piece)}" for piece in wrapped)
                        fields.append(f"        Setting(\n            name={_str(name)},")
                        fields.append(f"            summary=(\n{lines}\n            ),\n        ),")
                    fields.append("    ),")
        body = "\n".join([head, *fields, ")", ""])
        written.append(_write(folder / "manifest.py", body))
        return written


def sync_dependencies(registry: Registry) -> list[Path]:
    """Rewrite each capability's depends_on from what its code imports.

    A planned node keeps the dependencies it was designed with, and gains the
    ones its schemas already import.
    """
    changed: list[Path] = []
    for node in registry.capabilities():
        manifest = node.manifest
        if not isinstance(manifest, CapabilityManifest):
            continue
        real = set(registry.imports(node.id))
        if not node.implemented:
            real |= set(manifest.depends_on)
        depends = tuple(sorted(real))
        path = node.path / "manifest.py"
        text = path.read_text(encoding="utf-8")
        if depends == manifest.depends_on and "upward=" not in text:
            continue
        text = _FIELD.sub("", text)
        fields = _tuple("depends_on", depends)
        anchor = re.search(r"\n    cost=[^\n]*\n", text)
        if anchor is None:
            raise ScaffoldError(f"{path}: no cost= line to place depends_on after")
        path.write_text(text[: anchor.end()] + fields + text[anchor.end() :], encoding="utf-8")
        changed.append(path)
    return changed


def sync_step_types(registry: Registry) -> list[Path]:
    """Rewrite each step's consumes and produces from its brief and result types.

    Only nodes whose code defines a step are touched; a planned node keeps the
    types it was designed with.
    """
    changed: list[Path] = []
    if registry.root != ROOT:
        return changed  # only the installed package can be imported to read its types
    for node in registry.capabilities():
        manifest = node.manifest
        if not (node.implemented and isinstance(manifest, CapabilityManifest)):
            continue
        step = step_class(node.id)
        if step is None:
            continue
        consumes, produces = step_types(step)
        if (consumes, produces) == (manifest.consumes, manifest.produces):
            continue
        path = node.path / "manifest.py"
        text = _TYPES.sub("", path.read_text(encoding="utf-8"))
        anchor = _DEPENDS.search(text) or re.search(r"\n    cost=[^\n]*\n", text)
        if anchor is None:
            raise ScaffoldError(f"{path}: no cost= line to place consumes after")
        fields = _tuple("consumes", consumes) + _tuple("produces", produces)
        path.write_text(text[: anchor.end()] + fields + text[anchor.end() :], encoding="utf-8")
        changed.append(path)
    return changed


_WORKING_KINDS = ("CapabilityManifest", "ToolManifest", "MiddlewareManifest")
_TYPES = re.compile(r"    (?:consumes|produces)=\((?:[^()]*)\),\n")
_DEPENDS = re.compile(r"\n    depends_on=\((?:[^()]*)\),\n")
_FIELD = re.compile(r"    (?:depends_on|upward)=\((?:[^()]*)\),\n")


def _tuple(name: str, values: tuple[str, ...]) -> str:
    if not values:
        return f"    {name}=(),\n"
    single = f'    {name}=("{values[0]}",),\n' if len(values) == 1 else ""
    if single and len(single) <= 101:
        return single
    return f"    {name}=(\n" + "".join(f'        "{v}",\n' for v in values) + "    ),\n"


def _parts(node_id: str) -> tuple[str, ...]:
    parts = tuple(node_id.split("."))
    for part in parts:
        if not _SEGMENT.match(part) or keyword.iskeyword(part):
            raise ScaffoldError(f"{part!r} is not a valid folder name (lowercase, underscores)")
    if parts[0] in OUTSIDE:
        raise ScaffoldError(f"{parts[0]} is shared code, not part of the graph")
    return parts


def _sorted_imports(text: str) -> str:
    """Sort each run of `from adrenaline...` lines: a template cannot know where its node sorts."""
    lines = text.split("\n")
    start = 0
    while start < len(lines):
        if not lines[start].startswith(f"from {PACKAGE}."):
            start += 1
            continue
        end = start
        while end < len(lines) and lines[end].startswith(f"from {PACKAGE}."):
            end += 1
        lines[start:end] = sorted(lines[start:end])
        start = end
    return "\n".join(lines)


def _pascal(name: str) -> str:
    return "".join(word.capitalize() for word in name.split("_"))


def _write(path: Path, text: str) -> Path:
    if path.suffix == ".py":
        text = _sorted_imports(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class StepKind(StrEnum):
    """How a feature's step does its work."""

    REASONING = "reasoning"
    MEDIA = "media"
    JOB = "job"
    COMPUTE = "compute"


def _add_classes(text: str, wanted: list[tuple[str, str, str]]) -> str:
    """Add the classes `schemas.py` lacks, keeping the section types already designed."""
    missing = [w for w in wanted if f"class {w[0]}(" not in text]
    if not missing:
        return text
    bases = {base for _, base, _ in missing}
    contract = re.search(r"^from adrenaline\.kernel\.contract import ([^\n(]+)$", text, re.M)
    if contract:
        names = {name.strip() for name in contract.group(1).split(",")} | bases
        line = f"from adrenaline.kernel.contract import {', '.join(sorted(names))}"
        text = text[: contract.start()] + line + text[contract.end() :]
    else:
        line = f"from adrenaline.kernel.contract import {', '.join(sorted(bases))}\n"
        head = re.match(r'""".*?"""\n', text, re.S)
        at = head.end() if head else 0
        text = text[:at] + ("\n" if head else "") + line + text[at:].lstrip("\n")
    blocks = "".join(f'\n\nclass {n}({b}):\n    """{d}"""\n' for n, b, d in missing)
    return text.rstrip("\n") + "\n" + blocks


def _str(value: str) -> str:
    """A string literal as the formatter writes it: double quotes."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


_SCHEMAS_HEAD = '''"""The types this step takes and gives, which other layers may use."""
'''

_HEAD = "from adrenaline.kernel.contract import {names}\n\nMANIFEST = {cls}("

_SYSTEM = """TODO: who the model is and what it decides for the {title}.

Rules:
- TODO: what it must never invent, and where gaps go instead.
- Write in the language of the source.
"""

_REASONING = '''"""TODO: what this step decides, from what, and why it is grounded."""

from adrenaline.kernel.factory import Engine
from adrenaline.platform.reasoning.capability import ReasoningRuntime, ReasoningStep, read_prompt
from {module}.schemas import {name}, {name}Brief


class {name}Step(ReasoningStep[{name}Brief, {name}]):
    version = "{node_id}/1"
    system = read_prompt(__file__, "system.md")

    def prompt(self, brief: {name}Brief) -> str:
        return brief.model_dump_json(indent=2)


def build(engine: Engine) -> {name}Step:
    return {name}Step(engine.get("platform.reasoning", ReasoningRuntime))
'''

_MEDIA = '''"""TODO: what this step makes, with which model."""

from collections.abc import Mapping

from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call, Outcome
from adrenaline.platform.assets.capability import LocalMediaStore, MediaStore
from adrenaline.platform.catalog.capability import BillingUnit, ModelCatalog, ModelSpec
from adrenaline.platform.generation.capability import MediaStep
from adrenaline.platform.media.capability import Expectation
from {module}.schemas import {name}Brief, {name}Request


class {name}Step(MediaStep[{name}Brief, {name}Request]):
    version = "{node_id}/1"
    model_id = "TODO: the model's catalog id"
    request_type = {name}Request

    def __init__(self, models: ModelCatalog, media: MediaStore) -> None:
        # TODO: take the provider port (None when it is not configured) and go live with it.
        super().__init__(models, media, live=False)

    def compile(self, brief: {name}Brief, model: ModelSpec) -> {name}Request:
        raise NotImplementedError

    def units(self, model: ModelSpec, request: {name}Request) -> Mapping[BillingUnit, int]:
        raise NotImplementedError

    def expectation(self, request: {name}Request) -> Expectation:
        raise NotImplementedError

    async def perform(self, call: Call) -> Outcome:
        raise NotImplementedError


def build(engine: Engine) -> {name}Step:
    return {name}Step(
        engine.get("platform.catalog", ModelCatalog), engine.get("platform.assets", LocalMediaStore)
    )
'''

_JOB = '''"""TODO: what this step makes, with which model, as a long job."""

from collections.abc import Mapping

from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Call
from adrenaline.platform.assets.capability import LocalMediaStore, MediaStore
from adrenaline.platform.catalog.capability import BillingUnit, ModelCatalog, ModelSpec
from adrenaline.platform.generation.capability import JobSnapshot, JobStep
from adrenaline.platform.media.capability import Expectation
from {module}.schemas import {name}Brief, {name}Request


class {name}Step(JobStep[{name}Brief, {name}Request]):
    version = "{node_id}/1"
    model_id = "TODO: the model's catalog id"
    request_type = {name}Request

    def __init__(self, models: ModelCatalog, media: MediaStore) -> None:
        # TODO: take the provider port (None when it is not configured) and go live with it.
        super().__init__(models, media, live=False)

    def compile(self, brief: {name}Brief, model: ModelSpec) -> {name}Request:
        raise NotImplementedError

    def units(self, model: ModelSpec, request: {name}Request) -> Mapping[BillingUnit, int]:
        raise NotImplementedError

    def expectation(self, request: {name}Request) -> Expectation:
        raise NotImplementedError

    async def submit(self, call: Call, request: {name}Request) -> JobSnapshot:
        raise NotImplementedError

    async def poll(self, job_id: str) -> JobSnapshot:
        raise NotImplementedError

    async def find_outputs(self, call: Call) -> list[str]:
        raise NotImplementedError

    async def download(self, uri: str) -> bytes:
        raise NotImplementedError


def build(engine: Engine) -> {name}Step:
    return {name}Step(
        engine.get("platform.catalog", ModelCatalog), engine.get("platform.assets", LocalMediaStore)
    )
'''

_COMPUTE = '''"""TODO: what this step works out, locally and for free."""

from adrenaline.kernel.factory import Engine
from adrenaline.kernel.step import ComputeStep
from {module}.schemas import {name}, {name}Brief


class {name}Step(ComputeStep[{name}Brief, {name}]):
    version = "{node_id}/1"

    def compute(self, brief: {name}Brief) -> {name}:
        raise NotImplementedError


def build(engine: Engine) -> {name}Step:
    return {name}Step()
'''

_STEPS = {
    StepKind.REASONING: _REASONING,
    StepKind.MEDIA: _MEDIA,
    StepKind.JOB: _JOB,
    StepKind.COMPUTE: _COMPUTE,
}

_SERVICE = '''"""TODO: what this part of the platform does for the engine."""

from adrenaline.kernel.factory import Engine


class {name}:
    """TODO: the service the engine builds once and hands to whoever asks."""


def build(engine: Engine) -> {name}:
    return {name}()
'''

_MIDDLEWARE = '''"""TODO: what this middleware does to every call it wraps."""

from adrenaline.kernel.factory import Engine
from adrenaline.kernel.pipeline import Middleware


class {name}(Middleware):
    """Override the passes it takes part in: quote, start, send, finish."""


def build(engine: Engine) -> {name}:
    return {name}()
'''

_TEST_BUILT = """from adrenaline.kernel.testing import offline_engine
from {module}.capability import {cls}


def test_{leaf}_is_built_by_the_engine() -> None:
    assert isinstance(offline_engine().get("{node_id}", {cls}), {cls})
"""

_TEST_STEP = """from adrenaline.kernel.testing import offline_engine
from {module}.capability import {name}Step
from {module}.schemas import {name}Brief


def test_{leaf}_is_a_step_from_its_brief_to_its_result() -> None:
    step = offline_engine().get("{node_id}", {name}Step)
    assert step.brief_type() is {name}Brief
    assert step.result_type().__name__ == "{result}"
"""

_TEST_REASONING = """from adrenaline.kernel.testing import offline_engine
from {module}.capability import {name}Step
from {module}.schemas import {name}, {name}Brief


def test_{leaf}_quotes_one_answer_in_its_schema() -> None:
    step = offline_engine().get("{node_id}", {name}Step)
    assert step.result_type() is {name}
    quote = step.quote({name}Brief())
    assert quote.request.schema_name == "{name}"
    assert quote.request.system
"""
