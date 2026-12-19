"""The scaffold makes nodes the registry accepts, in a copy of the real package."""

import shutil
from pathlib import Path

import pytest

from adrenaline.kernel.checks import problems
from adrenaline.kernel.contract import Area, CostClass, Kind, Status
from adrenaline.kernel.registry import ROOT, Registry
from adrenaline.kernel.scaffold import Scaffold, ScaffoldError, StepKind


@pytest.fixture
def scaffold(tmp_path: Path) -> Scaffold:
    package = tmp_path / "adrenaline"
    shutil.copytree(ROOT, package, ignore=shutil.ignore_patterns("__pycache__"))
    return Scaffold(root=package, tests=tmp_path / "tests" / "unit")


def test_new_feature_shows_as_planned(scaffold: Scaffold) -> None:
    written = scaffold.new(
        "decide.environment.weather", title="Weather", summary="Rain, sun or snow in every scene."
    )
    assert [p.relative_to(scaffold.root).as_posix() for p in written] == [
        "decide/environment/weather/__init__.py",
        "decide/environment/weather/manifest.py",
    ]
    registry = Registry.discover(scaffold.root)
    assert registry.get("decide.environment.weather").kind is Kind.CAPABILITY
    assert registry.get("decide.environment.weather").parent == "decide.environment"
    assert registry.status("decide.environment.weather") is Status.PLANNED
    assert not problems(registry)


def test_a_tool_hangs_under_its_feature(scaffold: Scaffold) -> None:
    written = scaffold.new(
        "decide.voice.tools.from_sample",
        cost=CostClass.REASONING,
        summary="Reads a voice sample and writes it as a voice setting.",
    )
    assert [p.relative_to(scaffold.root).as_posix() for p in written] == [
        "decide/voice/tools/__init__.py",
        "decide/voice/tools/from_sample/__init__.py",
        "decide/voice/tools/from_sample/manifest.py",
    ]
    registry = Registry.discover(scaffold.root)
    tool = registry.get("decide.voice.tools.from_sample")
    assert tool.kind is Kind.TOOL
    assert tool.parent == "decide.voice"
    assert not problems(registry)


def test_new_middleware_takes_its_place_in_the_chain(scaffold: Scaffold) -> None:
    scaffold.new("middleware.audit", order=75, summary="Keeps an audit trail of approvals.")
    registry = Registry.discover(scaffold.root)
    assert registry.get("middleware.audit").kind is Kind.MIDDLEWARE
    chain = [node.id for node in registry.middleware()]
    assert chain.index("middleware.audit") == chain.index("middleware.ledger") + 1
    assert not problems(registry)


def test_implement_makes_a_feature_a_reasoning_step(scaffold: Scaffold) -> None:
    scaffold.new("decide.voice_casting", cost=CostClass.REASONING, summary="Picks a voice.")
    written = scaffold.implement("decide.voice_casting", StepKind.REASONING)
    assert sorted(p.name for p in written) == [
        "__init__.py",
        "__init__.py",
        "capability.py",
        "manifest.py",
        "schemas.py",
        "system.md",
        "test_voice_casting.py",
    ]
    folder = scaffold.root / "decide" / "voice_casting"
    code = (folder / "capability.py").read_text()
    assert "class VoiceCastingStep(ReasoningStep[VoiceCastingBrief, VoiceCasting]):" in code
    assert 'system = read_prompt(__file__, "system.md")' in code
    schemas = (folder / "schemas.py").read_text()
    assert "class VoiceCastingBrief(FrozenSchema):" in schemas
    assert "class VoiceCasting(FrozenSchema):" in schemas
    for path in written:
        if path.suffix == ".py":
            compile(path.read_text(), str(path), "exec")
    registry = Registry.discover(scaffold.root)
    assert registry.status("decide.voice_casting") is Status.WORKING
    assert not problems(registry)
    with pytest.raises(ScaffoldError, match="already implemented"):
        scaffold.implement("decide.voice_casting", StepKind.REASONING)


def test_a_designed_section_becomes_the_step_result(scaffold: Scaffold) -> None:
    schemas = scaffold.root / "decide" / "proof" / "schemas.py"
    designed = schemas.read_text()
    scaffold.implement("decide.proof", StepKind.REASONING)
    text = schemas.read_text()
    assert text.startswith(designed.rstrip("\n"))  # the Proof section is kept as designed
    assert text.count("class Proof(") == 1
    assert "class ProofBrief(FrozenSchema):" in text


@pytest.mark.parametrize(
    ("kind", "base", "extra"),
    [
        (
            StepKind.MEDIA,
            "MediaStep[StillBrief, StillRequest]",
            "class StillRequest(FrozenRequest):",
        ),
        (StepKind.JOB, "JobStep[StillBrief, StillRequest]", "class StillRequest(FrozenRequest):"),
        (StepKind.COMPUTE, "ComputeStep[StillBrief, Still]", "class Still(FrozenSchema):"),
    ],
)
def test_each_kind_of_step_has_its_template(
    scaffold: Scaffold, kind: StepKind, base: str, extra: str
) -> None:
    scaffold.new("make.still", cost=CostClass.PAID, summary="One still.")
    written = scaffold.implement("make.still", kind)
    folder = scaffold.root / "make" / "still"
    assert f"class StillStep({base}):" in (folder / "capability.py").read_text()
    assert extra in (folder / "schemas.py").read_text()
    assert not (folder / "prompts").exists()
    for path in written:
        compile(path.read_text(), str(path), "exec")
    assert not problems(Registry.discover(scaffold.root))


def test_a_feature_needs_its_kind_and_only_a_feature_has_one(scaffold: Scaffold) -> None:
    scaffold.new("decide.voice_casting", summary="Picks a voice.")
    with pytest.raises(ScaffoldError, match="pass --kind"):
        scaffold.implement("decide.voice_casting")
    scaffold.new("platform.mailer", summary="Sends mail.")
    with pytest.raises(ScaffoldError, match="only a feature is a step"):
        scaffold.implement("platform.mailer", StepKind.COMPUTE)


def test_platform_and_middleware_get_their_own_templates(scaffold: Scaffold) -> None:
    scaffold.new("platform.mailer", summary="Sends mail.")
    scaffold.implement("platform.mailer")
    service = (scaffold.root / "platform" / "mailer" / "capability.py").read_text()
    assert "class Mailer:" in service
    assert "def run(" not in service
    scaffold.new("middleware.audit", order=90, summary="Logs every call.")
    scaffold.implement("middleware.audit")
    audit = (scaffold.root / "middleware" / "audit" / "capability.py").read_text()
    assert "class Audit(Middleware):" in audit
    assert not problems(Registry.discover(scaffold.root))


def test_a_new_branch_takes_its_area_and_rank(scaffold: Scaffold) -> None:
    scaffold.new("review", rank=20, area=Area.FEATURE, title="Review", summary="Human review.")
    registry = Registry.discover(scaffold.root)
    assert [layer.id for layer in registry.layers()][-1] == "review"
    assert registry.area("review") is Area.FEATURE


@pytest.mark.parametrize(
    ("node_id", "message"),
    [
        ("decide", "already exists"),
        ("review", "needs --rank"),
        ("story.hook", "layer story does not exist"),
        ("decide.Hook", "not a valid folder name"),
        ("core.helpers", "shared code"),
        ("middleware.audit", "needs --order"),
        ("decide.nothing.tools.x", "feature decide.nothing does not exist"),
    ],
)
def test_refuses_what_would_break_the_layout(
    scaffold: Scaffold, node_id: str, message: str
) -> None:
    with pytest.raises(ScaffoldError, match=message):
        scaffold.new(node_id)


def test_missing_parents_become_groups(scaffold: Scaffold) -> None:
    written = scaffold.new("decide.story.beat", summary="One beat of the story.")
    assert [p.relative_to(scaffold.root).as_posix() for p in written] == [
        "decide/story/__init__.py",
        "decide/story/manifest.py",
        "decide/story/beat/__init__.py",
        "decide/story/beat/manifest.py",
    ]
    registry = Registry.discover(scaffold.root)
    assert registry.get("decide.story").kind is Kind.GROUP
    assert not problems(registry)
