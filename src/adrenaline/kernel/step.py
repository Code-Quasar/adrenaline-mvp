"""The step: one unit of engine work, and the base of every engine feature.

A step takes a `Brief` and produces a `Result` (a handoff section). The kernel
runs it through the middleware chain as `Work`; the step itself only says
what it would send (`quote`) and does it (`perform`). Everything every step
shares lives here once: its types, simulation, resume, the output's storage
key, and checking that it returned the result it promised.

Kinds of step subclass this with how they work: `ComputeStep` here for local
work, `ReasoningStep` for an LLM answer, `MediaStep` and `JobStep` for a model
that makes media. Features subclass a kind.

What a step takes and gives is read from its types, so the manifest and the
map can show it without anyone writing it twice (`step_types`).
"""

import importlib
import importlib.util
import inspect
import types
from abc import ABC, abstractmethod
from typing import Any, ClassVar, TypeVar, Union, cast, get_args, get_origin

from pydantic import BaseModel

from adrenaline.core.errors import ConflictError
from adrenaline.kernel.chain import Call, Outcome, OutcomeStatus
from adrenaline.kernel.contract import FrozenSchema


class Step[B, R](ABC):
    """One feature's work: a `B` brief in, an `R` result out, in `Outcome.value`."""

    # The step and its instructions' version, recorded with every request it sends.
    version: ClassVar[str]
    # False when the step's provider is not configured: it can only be simulated.
    live: bool = True

    @abstractmethod
    def quote(self, brief: B) -> Any:
        """What would be sent for this brief, and its billable units, before pricing."""

    @abstractmethod
    async def perform(self, call: Call) -> Outcome:
        """Do the work for the request the ledger recorded. A success carries an `R` value."""

    def placeholder(self, call: Call) -> R | None:
        """A stand-in result in plan mode, so later steps can run for $0. None: no stand-in."""
        return None

    def expect(self, call: Call) -> Any:
        """What the quality check holds the output to; None when there is nothing to check."""
        return None

    async def send(self, call: Call) -> Outcome:
        outcome = await self.perform(call)
        self._check(outcome)
        return outcome

    async def simulate(self, call: Call) -> Outcome:
        """Plan mode: the request and its price are recorded; nothing is sent."""
        value = self.placeholder(call)
        message = None if value is not None else "simulated: nothing was sent"
        return Outcome(OutcomeStatus.SUCCEEDED, value=value, message=message)

    async def resume(self, call: Call) -> Outcome:
        name = type(self).__name__
        raise ConflictError(f"{name} finishes in one call; there is nothing to resume")

    @staticmethod
    def output_key(call: Call, extension: str) -> str:
        """Where an attempt's output is stored: one file per attempt, in its workspace."""
        return f"{call.actor.workspace_id}/attempts/{call.attempt_id}{extension}"

    @classmethod
    def brief_type(cls) -> Any:
        return _type_arguments(cls)[0]

    @classmethod
    def result_type(cls) -> Any:
        return _type_arguments(cls)[1]

    def _check(self, outcome: Outcome) -> None:
        expected = self.result_type()
        value = outcome.value
        if value is not None and isinstance(expected, type) and not isinstance(value, expected):
            got = type(value).__name__
            raise TypeError(f"{type(self).__name__} returned a {got}, not a {expected.__name__}")


def _type_arguments(cls: type) -> tuple[Any, Any]:
    """The concrete `B` and `R` a step class was declared with, through any kind in between.

    A kind may fix some of them and pass the rest on: `MediaStep[B, Q]` is a
    `Step[B, Rendered]`, so `ImageStep(MediaStep[KeyframeBrief, ImageRequest])`
    has brief `KeyframeBrief` and result `Rendered`.
    """
    return type_arguments(cls, Step)


def type_arguments(cls: type, root: type) -> tuple[Any, Any]:
    """The two concrete types `cls` gives the generic `root` it descends from (`In`, `Out`)."""
    found = _search(cls, root, {})
    if found is None:
        raise TypeError(f"{cls.__name__} does not say its {root.__name__} types")
    return found


def _search(klass: type, root: type, bound: dict[Any, Any]) -> tuple[Any, Any] | None:
    for base in klass.__dict__.get("__orig_bases__", klass.__bases__):
        origin = get_origin(base) or base
        if not (isinstance(origin, type) and issubclass(origin, root)):
            continue
        kind = origin
        arguments = tuple(bound.get(a, a) for a in get_args(base))
        if kind is root:
            if len(arguments) == 2 and not any(isinstance(a, TypeVar) for a in arguments):
                return arguments[0], arguments[1]
            continue
        parameters: tuple[Any, ...] = getattr(kind, "__type_params__", ())
        found = _search(kind, root, dict(zip(parameters, arguments, strict=False)))
        if found is not None:
            return found
    return None


class ComputeStep[B, R](Step[B, R]):
    """A step whose work is local code: no model, nothing billed, the same in every mode."""

    live = True

    @abstractmethod
    def compute(self, brief: B) -> R:
        """The work itself, from the brief alone."""

    def quote(self, brief: B) -> B:
        return brief

    async def perform(self, call: Call) -> Outcome:
        return Outcome(OutcomeStatus.SUCCEEDED, value=self.compute(cast(B, call.brief)))

    async def simulate(self, call: Call) -> Outcome:
        """Free work runs for real in plan mode too: there is nothing to save by skipping it."""
        return await self.send(call)


class ProcessStep[B, R](Step[B, R]):
    """A step whose free work waits on something: a local process like ffmpeg, or a free
    library like Freesound. Nothing is billed, so it runs the same in every mode.

    Like a compute step, but it waits instead of blocking, and it sees the
    call, to know whose workspace its files are written to.
    """

    live = True

    @abstractmethod
    async def process(self, brief: B, call: Call) -> R:
        """The work itself."""

    def quote(self, brief: B) -> B:
        return brief

    async def perform(self, call: Call) -> Outcome:
        return Outcome(OutcomeStatus.SUCCEEDED, value=await self.process(cast(B, call.brief), call))

    async def simulate(self, call: Call) -> Outcome:
        """Free work runs for real in plan mode too: there is nothing to save by skipping it."""
        return await self.send(call)


def step_class(node_id: str) -> type[Step[Any, Any]] | None:
    """The one concrete step a node's `capability.py` defines, or None if it defines none."""
    name = f"adrenaline.{node_id}.capability"
    if importlib.util.find_spec(name) is None:
        return None
    module = importlib.import_module(name)
    found: list[type[Step[Any, Any]]] = []
    for value in vars(module).values():
        if not (isinstance(value, type) and issubclass(value, Step)):
            continue
        step = cast(type[Step[Any, Any]], value)
        if step.__module__ == module.__name__ and not inspect.isabstract(step):
            found.append(step)
    if len(found) > 1:
        names = ", ".join(sorted(step.__name__ for step in found))
        raise TypeError(f"{node_id} defines more than one step: {names}")
    return found[0] if found else None


def step_types(cls: type[Step[Any, Any]]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """What a step consumes and produces, by type name.

    It produces its result. It consumes the handoff sections its brief is
    made of (a hook's brief holds the `Understanding` and the `Strategy`), or
    the brief itself when the brief holds no sections (a keyframe's prompt).
    """
    brief, result = cls.brief_type(), cls.result_type()
    sections: list[str] = []
    if isinstance(brief, type) and issubclass(brief, BaseModel):
        for field in brief.model_fields.values():
            for kind in _unwrap(field.annotation):
                if issubclass(kind, FrozenSchema) and kind.__name__ not in sections:
                    sections.append(kind.__name__)
    return tuple(sections) or (_name(brief),), (_name(result),)


def _unwrap(annotation: Any) -> list[type]:
    """The classes in an annotation: `X`, `X | None` and `tuple[X, ...]` all give X."""
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType, tuple, list):
        return [kind for argument in get_args(annotation) for kind in _unwrap(argument)]
    return [annotation] if isinstance(annotation, type) and annotation is not type(None) else []


def _name(kind: Any) -> str:
    return kind.__name__ if isinstance(kind, type) else str(kind)
