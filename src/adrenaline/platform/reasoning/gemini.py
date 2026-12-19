"""Reasoning on Gemini through the Interactions API, in our own GCP project.

The answer schema goes to the model as `response_format`, so the reply is JSON
shaped by the schema rather than asked for in words. Thought summaries come
back with the reply and are logged for a person watching the run, as with the
interim endpoint's thinking.
"""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from google.genai.client import AsyncClient
from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from adrenaline.platform.catalog.capability import ModelSpec, ReasoningLimits
from adrenaline.platform.providers.errors import RateLimitedError, TransientProviderError
from adrenaline.platform.providers.google.interactions import translate
from adrenaline.platform.providers.google.provider import GoogleProvider
from adrenaline.platform.reasoning.capability import (
    MalformedAnswerError,
    Reasoned,
    Reasoner,
    ReasoningRequest,
    json_text,
    thinking_log,
)

PROVIDER = "google"
_log = logging.getLogger(__name__)

# Pauses between tries when Google's shared capacity is full (429), on top of the
# SDK's own quick retries. Capacity frees up in minutes, not seconds.
CAPACITY_WAITS_S = (15.0, 30.0, 60.0, 90.0, 120.0)
# When another model can answer instead: one try at each location.
FALLBACK_WAITS_S = (5.0,)

type Wait = Callable[[float], Awaitable[None]]


class GeminiReasoner(Reasoner):
    def __init__(
        self,
        provider: GoogleProvider,
        *,
        thinking_level: str,
        location: str | None = None,
        waits_s: tuple[float, ...] = CAPACITY_WAITS_S,
        wait: Wait = asyncio.sleep,
    ) -> None:
        # The location asked for first, then the provider's own: when one location's
        # capacity is full, the other's often is not.
        first, own = provider.reasoning_client(location), provider.reasoning_client()
        self._clients = [first] if first is own else [first, own]
        self._thinking_level = thinking_level
        self._waits_s = waits_s
        self._wait = wait

    async def answer[T: BaseModel](
        self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
    ) -> Reasoned[T]:
        # Thinking counts against the output cap, so allow the model's own default
        # when a step asks for less: only tokens actually produced are billed.
        cap = request.max_tokens
        if isinstance(model.limits, ReasoningLimits):
            cap = max(cap, model.limits.default_max_output_tokens)
        prompt = request.prompt
        input_tokens = output_tokens = 0
        for attempt in (1, 2):
            interaction = await self._create(request, model, prompt, cap)
            used_in, used_out = billed(interaction)
            input_tokens += used_in
            output_tokens += used_out
            thinking = thoughts(interaction)
            if thinking:
                thinking_log.info(
                    "thought %s", json.dumps({"answer": schema.__name__, "thinking": thinking})
                )
            text = interaction.output_text or ""
            try:
                value = schema.model_validate_json(json_text(text))
            except ValidationError as error:
                if attempt == 2:
                    raise MalformedAnswerError(
                        f"{schema.__name__} not filled after 2 answers: {error}", provider=PROVIDER
                    ) from error
                prompt = (
                    f"{request.prompt}\n\nAn earlier answer did not fit the schema:\n{error}\n"
                    "Answer again, fitting the schema exactly."
                )
                continue
            return Reasoned(value, model.id, input_tokens, output_tokens, None, attempt)
        raise AssertionError("unreachable")

    async def _create(
        self, request: ReasoningRequest, model: ModelSpec, prompt: str, cap: int
    ) -> Interaction:
        """One answer, waiting out full capacity in turn at each location."""
        for n, pause in enumerate((*self._waits_s, None)):
            client = self._clients[n % len(self._clients)]
            try:
                return await self._create_at(client, request, model, prompt, cap)
            except RateLimitedError:
                if pause is None:
                    raise
                _log.warning("gemini capacity full; trying again in %gs", pause)
                await self._wait(pause)
        raise AssertionError("unreachable")

    async def _create_at(
        self,
        client: AsyncClient,
        request: ReasoningRequest,
        model: ModelSpec,
        prompt: str,
        cap: int,
    ) -> Interaction:
        response_format: dict[str, Any] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": request.json_schema,
        }
        try:
            interaction = await client.interactions.create(
                model=model.endpoint_name,
                system_instruction=request.system,
                input=prompt,
                response_format=response_format,  # pyright: ignore[reportArgumentType]
                generation_config={
                    "thinking_level": level_for(model, self._thinking_level),
                    "thinking_summaries": "auto",
                    "max_output_tokens": cap,
                },
                store=False,
            )
        except Exception as error:
            raise translate(error, billable=False) from error
        if not isinstance(interaction, Interaction):
            raise TransientProviderError("unexpected stream from create", provider=PROVIDER)
        return interaction


def level_for(model: ModelSpec, wanted: str) -> str:
    """The thinking level asked for, or the model's highest when it has no such level."""
    levels = model.limits.thinking_levels if isinstance(model.limits, ReasoningLimits) else ()
    if not levels or wanted in levels:
        return wanted
    return levels[-1]


def billed(interaction: Interaction) -> tuple[int, int]:
    """Input and output tokens as billed: output includes thinking.

    Google reports thought tokens apart. Whether its output total already
    holds them is read from the grand total, so they are never counted twice.
    """
    usage = interaction.usage
    if usage is None:
        return 0, 0
    used_in = usage.total_input_tokens or 0
    out = usage.total_output_tokens or 0
    thought = usage.total_thought_tokens or 0
    if usage.total_tokens is not None and usage.total_tokens >= used_in + out + thought:
        out += thought
    return used_in, out


def thoughts(interaction: Interaction) -> str:
    """The thought summaries, in order, as one text."""
    parts: list[str] = []
    for step in interaction.steps or []:
        if getattr(step, "type", None) != "thought":
            continue
        summary: list[object] = getattr(step, "summary", None) or []
        for block in summary:
            text = getattr(block, "text", None)
            if isinstance(text, str) and text:
                parts.append(text)
    return "\n\n".join(parts)
