"""The reasoning runtime: LLM calls as engine work, like the image and video models.

Each feature that thinks (a product profile, a hook, a script, a storyboard) is
its own `ReasoningStep`: its own prompt, schema and version. It is a kernel
`Step`, so the kernel runs it through the middleware chain like a clip: quoted from the
catalog price, simulated in plan mode, recorded in the ledger with its exact
request, its answer saved as a JSON file, its cost from the tokens billed.

`Reasoner` is the provider port. `GeminiReasoner` (gemini.py) runs on Gemini in our
GCP project; `ChatReasoner` runs on any OpenAI-compatible endpoint. The catalog
model's provider picks one.
"""

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar, cast

from pydantic import BaseModel, ValidationError

from adrenaline.core.errors import ConflictError
from adrenaline.kernel.chain import Call, Outcome, OutcomeStatus
from adrenaline.kernel.contract import FrozenRequest
from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import Step
from adrenaline.platform.assets.capability import LocalMediaStore, MediaStore
from adrenaline.platform.catalog.capability import (
    BillingUnit,
    Capability,
    JobUsage,
    ModelCatalog,
    ModelSpec,
    Quote,
)
from adrenaline.platform.providers.errors import (
    OutcomeUnknownError,
    ProviderError,
    ProviderUnavailableError,
    RateLimitedError,
    TransientProviderError,
)
from adrenaline.platform.providers.openai_compat.client import PROVIDER, ChatClient

# Local is re-exported: steps declare what they need of the ad's market with it.
from adrenaline.platform.reasoning.local import Local as Local
from adrenaline.platform.reasoning.local import local_skills
from adrenaline.platform.skills.capability import SkillLibrary

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
# A rough tokens-per-character for quoting a prompt before it is sent.
CHARS_PER_TOKEN = 3.5


class MalformedAnswerError(ProviderError):
    """The model answered twice with something that does not fit the schema."""


class ReasoningRequest(FrozenRequest):
    """One reasoning call, exactly as sent and recorded."""

    compiler_version: str  # the step and its prompt version, like 'understand.product/1'
    model: str  # catalog id
    system: str
    prompt: str
    schema_name: str
    json_schema: dict[str, Any]
    max_tokens: int


@dataclass(frozen=True, slots=True)
class Reasoned[T: BaseModel]:
    value: T
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal | None  # what the endpoint says it charged, when it says
    attempts: int


class Reasoner(ABC):
    @abstractmethod
    async def answer[T: BaseModel](
        self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
    ) -> Reasoned[T]: ...


# The model's own reasoning, when its endpoint returns it: for a person watching a
# run, never read by the engine.
thinking_log = logging.getLogger("adrenaline.reasoning")


class ChatReasoner(Reasoner):
    def __init__(self, client: ChatClient) -> None:
        self._client = client

    async def answer[T: BaseModel](
        self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
    ) -> Reasoned[T]:
        messages = [
            {"role": "system", "content": with_schema(request.system, request.json_schema)},
            {"role": "user", "content": request.prompt},
        ]
        input_tokens = output_tokens = 0
        cost: Decimal | None = None
        for attempt in (1, 2):
            reply = await self._client.complete(
                messages, model=model.endpoint_name, json=True, max_tokens=request.max_tokens
            )
            input_tokens += reply.usage.input_tokens
            output_tokens += reply.usage.output_tokens
            if reply.thinking:
                thinking_log.info(
                    "thought %s",
                    json.dumps({"answer": schema.__name__, "thinking": reply.thinking}),
                )
            if reply.usage.cost_usd is not None:
                cost = (cost or Decimal(0)) + reply.usage.cost_usd
            try:
                value = schema.model_validate_json(json_text(reply.content))
            except ValidationError as error:
                if attempt == 2:
                    raise MalformedAnswerError(
                        f"{schema.__name__} not filled after 2 answers: {error}", provider=PROVIDER
                    ) from error
                # Ask once more, showing the model what was wrong.
                messages += [
                    {"role": "assistant", "content": reply.content},
                    {
                        "role": "user",
                        "content": "That JSON does not fit the schema:\n"
                        f"{error}\nAnswer again with only the corrected JSON object.",
                    },
                ]
                continue
            return Reasoned(value, model.id, input_tokens, output_tokens, cost, attempt)
        raise AssertionError("unreachable")


@dataclass(frozen=True, slots=True)
class ReasoningRuntime:
    """What every reasoning step runs on, built once by the engine."""

    models: ModelCatalog
    reasoner: Reasoner | None  # None: steps are quoted and simulated, never sent
    media: MediaStore
    model_id: str
    skills: SkillLibrary | None = None  # the creative library steps draw expertise from
    # Answered on, in order, when the model before has no capacity (429).
    fallbacks: tuple[str, ...] = ()
    # How long a model that refused for capacity is skipped, so each later step
    # does not lose its retries on it.
    skip_refused_s: float = 600.0
    _refused: dict[str, float] = field(default_factory=dict[str, float])

    def models_to_try(self, first: str) -> list[str]:
        """The model asked for, then the fallbacks; refused ones last, still tried."""
        now = time.monotonic()
        order = list(dict.fromkeys([first, *self.fallbacks]))
        fresh = [m for m in order if self._refused.get(m, 0.0) <= now]
        return fresh + [m for m in order if m not in fresh]

    def refused(self, model_id: str) -> None:
        self._refused[model_id] = time.monotonic() + self.skip_refused_s

    def expertise(self, entry: str) -> str:
        """A skill's `SKILL.md` ("copywriting") or one of its references ("copywriting/x.md")."""
        if self.skills is None:
            raise ConflictError(f"no skill library is loaded for {entry}")
        name, _, path = entry.partition("/")
        text = self.skills.reference(name, path) if path else self.skills.instructions(name)
        return f"# Expertise: {entry}\n\n{text.strip()}"


def read_prompt(module_file: str, name: str) -> str:
    """A step's prompt, kept as a file in the `prompts/` folder beside its code."""
    return (Path(module_file).parent / "prompts" / name).read_text(encoding="utf-8").strip()


class ReasoningStep[B, T: BaseModel](Step[B, T]):
    """A step whose work is one LLM answer: instructions and a brief in, a checked `T` out.

    A feature names its version and instructions and turns its brief into a
    prompt; its answer schema is its result type. Pricing, simulation,
    recording and saving the answer are the same for every reasoning step.
    """

    system: ClassVar[str]
    # Expertise from the creative library, added after the instructions, in this order:
    # a skill name for its `SKILL.md`, or "skill/references/file.md" for one reference.
    skills: ClassVar[tuple[str, ...]] = ()
    # What the step needs of the ad's market: its expertise is added after `skills`.
    local: ClassVar[frozenset[Local]] = frozenset()
    # What a typical answer costs in output tokens, thinking included, for the quote.
    expected_output_tokens: ClassVar[int] = 4000
    max_tokens: ClassVar[int] = 16384

    def __init__(self, runtime: ReasoningRuntime) -> None:
        self._runtime = runtime
        self.live = runtime.reasoner is not None

    @abstractmethod
    def prompt(self, brief: B) -> str: ...

    def example(self, brief: B) -> T | None:
        """The answer plan mode hands on in place of the model's, so later steps can run.

        It must say plainly that it was simulated. None: plan mode stops here.
        """
        return None

    def review(self, brief: B, answer: T) -> tuple[str, ...]:
        """What is wrong with an answer that fits the schema, found by plain code.

        Each problem is one sentence the model can act on. When there are any,
        the model answers once more with them listed; what is still wrong then
        is recorded as the attempt's issues, not fatal.
        """
        return ()

    def placeholder(self, call: Call) -> T | None:
        return self.example(cast(B, call.brief))

    def instructions(self, brief: B | None = None) -> str:
        """The step's own instructions, then the expertise it draws on: its own, then
        the market's, when the brief's market has any for what the step needs."""
        parts = [self.system.strip()]
        entries = (*self.skills, *(local_skills(brief, self.local) if brief is not None else ()))
        parts += [self._runtime.expertise(entry) for entry in dict.fromkeys(entries)]
        return "\n\n".join(parts)

    @classmethod
    def answer_schema(cls) -> type[T]:
        return cls.result_type()

    def quote(self, brief: B) -> Quote[ReasoningRequest]:
        model = self._runtime.models.get(self._runtime.model_id)
        answer = self.answer_schema()
        schema = answer.model_json_schema()
        request = ReasoningRequest(
            compiler_version=self.version,
            model=model.id,
            system=self.instructions(brief),
            prompt=self.prompt(brief).strip(),
            schema_name=answer.__name__,
            json_schema=schema,
            max_tokens=self.max_tokens,
        )
        sent = len(with_schema(request.system, schema)) + len(request.prompt)
        units = {
            BillingUnit.INPUT_TOKENS: round(sent / CHARS_PER_TOKEN),
            BillingUnit.OUTPUT_TOKENS: self.expected_output_tokens,
        }
        return Quote(model, request, units)

    async def perform(self, call: Call) -> Outcome:
        reasoner = self._runtime.reasoner
        if reasoner is None:
            raise ConflictError("no reasoning model is configured; run it in plan mode")
        request = ReasoningRequest.model_validate(call.request)
        brief = cast(B, call.brief)
        answer, model = await self._answer(reasoner, request)
        # The cost middleware prices the call by the model that answered.
        call.model_id = model.id
        problems = self.review(brief, answer.value)
        if problems:
            again = request.model_copy(update={"prompt": with_problems(request.prompt, problems)})
            second = await reasoner.answer(again, model, self.answer_schema())
            answer = combined(answer, second)
            problems = self.review(brief, answer.value)
        stored = await self._runtime.media.put_bytes(
            self.output_key(call, ".json"), answer.value.model_dump_json(indent=2).encode()
        )
        usage = JobUsage(
            input_tokens=answer.input_tokens,
            output_tokens_by_modality={"text": answer.output_tokens},
            total_output_tokens=answer.output_tokens,
        )
        facts = {
            "schema": request.schema_name,
            "answered_by": model.id,
            "answers": answer.attempts,
            "reviewed": list(problems),
            "reported_cost_usd": str(answer.cost_usd) if answer.cost_usd is not None else None,
        }
        return Outcome(
            OutcomeStatus.SUCCEEDED,
            stored=stored,
            probe=facts,
            usage=usage,
            value=answer.value,
            issues=list(problems),
        )

    async def _answer(
        self, reasoner: Reasoner, request: ReasoningRequest
    ) -> tuple[Reasoned[T], ModelSpec]:
        """An answer from the first model with capacity: the one quoted, then the fallbacks."""
        runtime = self._runtime
        tried = runtime.models_to_try(request.model)
        for n, model_id in enumerate(tried):
            model = runtime.models.get(model_id)
            try:
                return await reasoner.answer(request, model, self.answer_schema()), model
            except RateLimitedError:
                runtime.refused(model_id)
                if n == len(tried) - 1:
                    raise
                thinking_log.warning("%s has no capacity; answering on %s", model_id, tried[n + 1])
            except (TransientProviderError, ProviderUnavailableError, OutcomeUnknownError) as error:
                # No answer came back; asking another model costs a few tokens at most.
                if n == len(tried) - 1:
                    raise
                thinking_log.warning(
                    "%s did not answer (%s); answering on %s", model_id, error, tried[n + 1]
                )
        raise AssertionError("unreachable")


def with_problems(prompt: str, problems: tuple[str, ...]) -> str:
    listed = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"{prompt}\n\nAn earlier answer to this had these problems. Answer again, in full, "
        f"with every one of them fixed and nothing else made worse:\n{listed}"
    )


def combined[T: BaseModel](first: Reasoned[T], second: Reasoned[T]) -> Reasoned[T]:
    """The second answer, billed for both."""
    cost = None
    if first.cost_usd is not None or second.cost_usd is not None:
        cost = (first.cost_usd or Decimal(0)) + (second.cost_usd or Decimal(0))
    return Reasoned(
        second.value,
        second.model,
        first.input_tokens + second.input_tokens,
        first.output_tokens + second.output_tokens,
        cost,
        first.attempts + second.attempts,
    )


def with_schema(system: str, schema: dict[str, Any]) -> str:
    return (
        f"{system.strip()}\n\nAnswer with one JSON object, and nothing else, that matches this "
        f"JSON schema:\n{json.dumps(schema, indent=1)}"
    )


def json_text(content: str) -> str:
    """The JSON object in an answer, without thinking tags or code fences around it."""
    text = _FENCE.sub("", _THINK.sub("", content).strip()).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start : end + 1] if start != -1 and end > start else text


def build(kernel: Kernel) -> ReasoningRuntime:
    """Always built: without a provider for the model, steps can still be quoted and simulated."""
    models = kernel.get("platform.catalog", ModelCatalog)
    model = models.get(kernel.settings.llm_model)
    if Capability.REASONING not in model.capabilities:
        raise ValueError(f"llm_model {model.id} is not a reasoning model")
    return ReasoningRuntime(
        models=models,
        reasoner=_reasoner(kernel, model),
        media=kernel.get("platform.assets", LocalMediaStore),
        model_id=kernel.settings.llm_model,
        skills=kernel.get("platform.skills", SkillLibrary),
        # A fallback runs on the same reasoner, so only the main model's provider's.
        fallbacks=tuple(
            m
            for m in kernel.settings.llm_fallback_models
            if models.get(m).provider == model.provider and m != model.id
        ),
    )


def _reasoner(kernel: Kernel, model: ModelSpec) -> Reasoner | None:
    if model.provider == "google":
        from adrenaline.platform.providers.google.provider import GoogleProvider
        from adrenaline.platform.reasoning.gemini import (
            CAPACITY_WAITS_S,
            FALLBACK_WAITS_S,
            GeminiReasoner,
        )

        google = kernel.optional("platform.providers.google", GoogleProvider)
        if google is None:
            return None
        settings = kernel.settings
        # With a fallback to answer, a refused model is left after one short wait.
        waits = FALLBACK_WAITS_S if settings.llm_fallback_models else CAPACITY_WAITS_S
        return GeminiReasoner(
            google,
            thinking_level=settings.llm_thinking_level,
            location=settings.llm_location,
            waits_s=waits,
        )
    client = kernel.optional("platform.providers.openai_compat", ChatClient)
    return ChatReasoner(client) if client is not None else None
