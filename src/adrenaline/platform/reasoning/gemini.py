"""Reasoning on Gemini through the Interactions API, in our own GCP project.

The answer schema goes to the model as `response_format`, so the reply is JSON
shaped by the schema rather than asked for in words. Thought summaries come
back with the reply and are logged for a person watching the run, as with the
interim endpoint's thinking.
"""

import json
from typing import Any

from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from adrenaline.platform.catalog.capability import ModelSpec, ReasoningLimits
from adrenaline.platform.providers.errors import TransientProviderError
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


class GeminiReasoner(Reasoner):
    def __init__(
        self, provider: GoogleProvider, *, thinking_level: str, location: str | None = None
    ) -> None:
        self._client = provider.client_at(location)
        self._thinking_level = thinking_level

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
        response_format: dict[str, Any] = {
            "type": "text",
            "mime_type": "application/json",
            "schema": request.json_schema,
        }
        try:
            interaction = await self._client.interactions.create(
                model=model.endpoint_name,
                system_instruction=request.system,
                input=prompt,
                response_format=response_format,  # pyright: ignore[reportArgumentType]
                generation_config={
                    "thinking_level": self._thinking_level,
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
