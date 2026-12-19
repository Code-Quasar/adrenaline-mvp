"""What a node of the engine declares about itself.

A manifest is data only: it imports nothing but this module, so the whole
graph can be read without loading a provider SDK, a database driver or a web
framework.
"""

import hashlib
import json
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class FrozenSchema(BaseModel):
    """The base for every capability's `schemas.py` types."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class FrozenRequest(FrozenSchema):
    """A compiled request to a model, as the ledger records it. Provider-neutral."""

    def fingerprint(self) -> str:
        """Identity of the work: same fingerprint, same request, same model."""
        identity = self.model_dump(mode="json")
        for image in identity.get("images", []):
            del image["path"]  # where a file sits does not change the work
        canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode()).hexdigest()


# A file in the media store, by its key (as `platform.assets` stores it).
MediaKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Area(StrEnum):
    """What a top-level folder is. Only features are drawn as the engine tree.

    app         entry points that drive the engine (API, lab, UI)
    feature     what shapes the ad: understand, decide, plan, make, evaluate
    middleware  what wraps every feature call: scope, mode, cost, approval, ledger...
    platform    the plumbing features and middleware stand on
    """

    APP = "app"
    FEATURE = "feature"
    MIDDLEWARE = "middleware"
    PLATFORM = "platform"


# Which areas each area may import. Features never import middleware: the
# kernel wraps them in it. Platform imports nothing above itself.
MAY_IMPORT: dict[Area, frozenset[Area]] = {
    Area.APP: frozenset(Area),
    Area.FEATURE: frozenset({Area.FEATURE, Area.PLATFORM}),
    Area.MIDDLEWARE: frozenset({Area.MIDDLEWARE, Area.PLATFORM}),
    Area.PLATFORM: frozenset({Area.PLATFORM}),
}


class Kind(StrEnum):
    LAYER = "layer"
    GROUP = "group"
    CAPABILITY = "capability"
    TOOL = "tool"
    MIDDLEWARE = "middleware"


class CostClass(StrEnum):
    """What running a capability costs, which decides what each mode may run."""

    FREE = "free"  # deterministic code, local IO, our own database
    REASONING = "reasoning"  # a model call that costs cents
    PAID = "paid"  # media generation billed per second or per image


class Status(StrEnum):
    WORKING = "working"  # implemented and wired
    PARTIAL = "partial"  # implemented, but not everything the design asks for
    PLANNED = "planned"  # designed only: a manifest without `capability.py`


class Control(StrEnum):
    """Who decides a setting: the engine, the engine with the merchant's say, or the merchant."""

    AUTO = "auto"
    SUGGEST = "suggest"
    LOCK = "lock"


class Setting(FrozenSchema):
    """A knob a merchant can see and, depending on `control`, change."""

    name: str
    summary: str
    control: Control = Control.AUTO


class _Manifest(FrozenSchema):
    title: str = Field(min_length=1, max_length=80)
    summary: str = Field(min_length=1, max_length=400)


class LayerManifest(_Manifest):
    """A top-level folder. `rank` orders layers on the map, top (1) to bottom."""

    kind: Kind = Kind.LAYER
    area: Area = Area.FEATURE
    rank: int = Field(ge=1)
    # The type this branch hands to the next, defined in its `handoff.py`.
    hands_on: str | None = None


class GroupManifest(_Manifest):
    """A folder that only gathers sub-layers. It may hold code they share."""

    kind: Kind = Kind.GROUP


class CapabilityManifest(_Manifest):
    """One unit of engine work: a feature, or a part of the platform.

    `depends_on` names the other nodes this one imports and must match its real
    imports. Other nodes may import only this node's `public` modules.
    """

    kind: Kind = Kind.CAPABILITY
    cost: CostClass = CostClass.FREE
    depends_on: tuple[str, ...] = ()
    public: tuple[str, ...] = ("capability", "schemas")
    consumes: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    settings: tuple[Setting, ...] = ()
    partial: str | None = None  # what is still missing, when it is partial


class ToolManifest(CapabilityManifest):
    """A tool of a feature, in `<feature>/tools/<tool>/`: it turns a source into a setting.

    `sources` are what it reads (an image, a reference ad, a library query);
    `fills` names the feature setting whose value it produces.
    """

    kind: Kind = Kind.TOOL
    sources: tuple[str, ...] = ()
    fills: str | None = None


class MiddlewareManifest(CapabilityManifest):
    """One step of the chain the kernel runs around every feature call.

    `order` places it in the chain (lowest first); `applies` lists the cost
    classes of the calls it wraps.
    """

    kind: Kind = Kind.MIDDLEWARE
    order: int = Field(ge=1)
    applies: tuple[CostClass, ...] = tuple(CostClass)


type Manifest = LayerManifest | GroupManifest | CapabilityManifest
