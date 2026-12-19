"""The Gemini reasoner against a local stub of the Interactions API. No real calls."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import BaseModel

from adrenaline.core.actor import Actor, Role
from adrenaline.core.ids import UserId, WorkspaceId
from adrenaline.kernel.chain import Call
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.testing import offline_kernel
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import ModelCatalog, ModelSpec
from adrenaline.platform.providers.errors import RateLimitedError, TransientProviderError
from adrenaline.platform.reasoning.capability import (
    MalformedAnswerError,
    Reasoned,
    Reasoner,
    ReasoningRequest,
    ReasoningRuntime,
    ReasoningStep,
)
from adrenaline.platform.reasoning.gemini import GeminiReasoner, level_for
from tests.google_stub import GoogleStub, Reply, Seen, google_stub, stub_provider

MODEL_ID = "google/gemini-4-hydrogen"


class Verdict(BaseModel):
    good: bool
    why: str


class JudgeStep(ReasoningStep[str, Verdict]):
    version = "test.judge/1"
    system = "Judge the line."

    def prompt(self, brief: str) -> str:
        return f"Line: {brief}"


def interaction(text: str, *, usage: dict[str, int] | None = None) -> dict[str, Any]:
    return {
        "id": "v1_reason",
        "status": "completed",
        "model": "gemini-4-hydrogen",
        "steps": [
            {"type": "thought", "summary": [{"type": "text", "text": "Weighing the line."}]},
            {"type": "model_output", "content": [{"type": "text", "text": text}]},
        ],
        "usage": usage
        or {
            "total_input_tokens": 100,
            "total_output_tokens": 20,
            "total_thought_tokens": 300,
            "total_tokens": 420,
        },
    }


@pytest.fixture
def stub(monkeypatch: pytest.MonkeyPatch) -> Iterator[GoogleStub]:
    with google_stub(monkeypatch) as stub:
        yield stub


def answers(stub: GoogleStub, *texts: str) -> None:
    queue = list(texts)

    def route(_seen: Seen, _base: str) -> Reply:
        return Reply(200, interaction(queue.pop(0)))

    stub.on("POST", "interactions", route)


async def ask(level: str = "high") -> Any:
    runtime = ReasoningRuntime(ModelCatalog.load(), None, LocalMediaStore(Path("unused")), MODEL_ID)
    request = JudgeStep(runtime).quote("buy now").request
    model = ModelCatalog.load().get(MODEL_ID)
    return await GeminiReasoner(stub_provider(), thinking_level=level).answer(
        request, model, Verdict
    )


async def test_sends_the_schema_as_the_response_format(stub: GoogleStub) -> None:
    answers(stub, '{"good": true, "why": "clear"}')
    answer = await ask("medium")
    assert answer.value == Verdict(good=True, why="clear")
    body = stub.requests("POST", "interactions")[0].json()
    assert body["model"] == "gemini-4-hydrogen"
    assert body["system_instruction"].startswith("Judge the line.")
    assert body["input"] == "Line: buy now"
    assert body["response_format"]["mime_type"] == "application/json"
    assert set(body["response_format"]["schema"]["properties"]) == {"good", "why"}
    config = body["generation_config"]
    assert config["thinking_level"] == "medium"
    assert config["thinking_summaries"] == "auto"
    assert config["max_output_tokens"] >= 65536


async def test_bills_thinking_as_output_once(stub: GoogleStub) -> None:
    answers(stub, '{"good": true, "why": "x"}')
    answer = await ask()
    # The grand total holds thinking beside the output, so it is added.
    assert (answer.input_tokens, answer.output_tokens) == (100, 320)


async def test_does_not_count_thinking_twice(stub: GoogleStub) -> None:
    usage = {
        "total_input_tokens": 100,
        "total_output_tokens": 320,
        "total_thought_tokens": 300,
        "total_tokens": 420,
    }
    stub.answer(
        "POST", "interactions", Reply(200, interaction('{"good": true, "why": "x"}', usage=usage))
    )
    answer = await ask()
    assert answer.output_tokens == 320


async def test_logs_the_thought_summaries(
    stub: GoogleStub, caplog: pytest.LogCaptureFixture
) -> None:
    answers(stub, '{"good": true, "why": "x"}')
    with caplog.at_level("INFO", logger="adrenaline.reasoning"):
        await ask()
    logged = json.loads(caplog.records[0].getMessage().removeprefix("thought "))
    assert logged == {"answer": "Verdict", "thinking": "Weighing the line."}


async def test_asks_once_more_when_the_answer_does_not_fit(stub: GoogleStub) -> None:
    answers(stub, '{"good": "maybe"}', '{"good": false, "why": "fixed"}')
    answer = await ask()
    assert (answer.value.why, answer.attempts, answer.input_tokens) == ("fixed", 2, 200)
    retry = stub.requests("POST", "interactions")[1].json()
    assert "did not fit the schema" in retry["input"]


async def test_gives_up_after_two_bad_answers(stub: GoogleStub) -> None:
    answers(stub, "{}", "not json")
    with pytest.raises(MalformedAnswerError):
        await ask()


async def test_reasons_in_its_own_location(stub: GoogleStub) -> None:
    answers(stub, '{"good": true, "why": "x"}')
    runtime = ReasoningRuntime(ModelCatalog.load(), None, LocalMediaStore(Path("unused")), MODEL_ID)
    request = JudgeStep(runtime).quote("buy now").request
    model = ModelCatalog.load().get(MODEL_ID)
    reasoner = GeminiReasoner(stub_provider(), thinking_level="high", location="us")
    await reasoner.answer(request, model, Verdict)
    assert "/locations/us/" in stub.requests("POST", "interactions")[0].path


async def test_waits_out_full_capacity_across_locations(stub: GoogleStub) -> None:
    def route(seen: Seen, _base: str) -> Reply:
        # One location is full however often it is asked; the other answers.
        if "/locations/us/" in seen.path:
            return Reply(429, {"error": {"code": 429, "message": "Resource exhausted."}})
        return Reply(200, interaction('{"good": true, "why": "x"}'))

    stub.on("POST", "interactions", route)
    waited: list[float] = []

    async def wait(seconds: float) -> None:
        waited.append(seconds)

    runtime = ReasoningRuntime(ModelCatalog.load(), None, LocalMediaStore(Path("unused")), MODEL_ID)
    request = JudgeStep(runtime).quote("buy now").request
    model = ModelCatalog.load().get(MODEL_ID)
    provider = stub_provider()
    reasoner = GeminiReasoner(
        provider, thinking_level="high", location="us", waits_s=(1.0, 2.0), wait=wait
    )
    answer = await reasoner.answer(request, model, Verdict)
    assert answer.value.why == "x"
    assert waited == [1.0]
    paths = [seen.path for seen in stub.requests("POST", "interactions")]
    assert "/locations/us/" in paths[0]
    assert "/locations/global/" in paths[-1]


def test_a_model_gets_the_thinking_level_it_has() -> None:

    catalog = ModelCatalog.load()
    assert level_for(catalog.get(MODEL_ID), "xhigh") == "xhigh"
    assert level_for(catalog.get("google/gemini-3.8-flash"), "xhigh") == "high"
    assert level_for(catalog.get("google/gemini-3.8-flash"), "medium") == "medium"


async def test_falls_back_when_the_model_has_no_capacity(tmp_path: Path) -> None:

    asked: list[str] = []

    class Busy(Reasoner):
        async def answer[T: BaseModel](
            self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
        ) -> Reasoned[T]:
            asked.append(model.id)
            if model.id == MODEL_ID:
                raise RateLimitedError("Resource exhausted.", provider="google")
            return Reasoned(
                schema.model_validate({"good": True, "why": "x"}), model.id, 10, 5, None, 1
            )

    runtime = ReasoningRuntime(
        ModelCatalog.load(), Busy(), LocalMediaStore(tmp_path), MODEL_ID,
        fallbacks=("google/gemini-3.8-flash",),
    )  # fmt: skip
    step = JudgeStep(runtime)
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)

    async def run() -> object:
        call = Call("test.judge", step, actor, CostClass.REASONING, brief="buy now")
        call.request = step.quote("buy now").request
        call.attempt_id = uuid4()
        outcome = await step.perform(call)
        assert call.model_id == "google/gemini-3.8-flash"  # priced as the model that answered
        return outcome.probe["answered_by"]

    assert await run() == "google/gemini-3.8-flash"
    assert asked == [MODEL_ID, "google/gemini-3.8-flash"]
    # Refused once, the model is skipped for a while rather than waited on again.
    assert await run() == "google/gemini-3.8-flash"
    assert asked[2:] == ["google/gemini-3.8-flash"]


async def test_falls_back_when_the_model_does_not_answer(tmp_path: Path) -> None:

    class Lost(Reasoner):
        async def answer[T: BaseModel](
            self, request: ReasoningRequest, model: ModelSpec, schema: type[T]
        ) -> Reasoned[T]:
            if model.id == MODEL_ID:
                raise TransientProviderError(
                    "no response from provider: APIConnectionError", provider="google"
                )
            return Reasoned(
                schema.model_validate({"good": True, "why": "x"}), model.id, 10, 5, None, 1
            )

    runtime = ReasoningRuntime(
        ModelCatalog.load(), Lost(), LocalMediaStore(tmp_path), MODEL_ID,
        fallbacks=("google/gemini-3.8-flash",),
    )  # fmt: skip
    step = JudgeStep(runtime)
    actor = Actor(UserId(uuid4()), WorkspaceId(uuid4()), Role.OWNER)
    call = Call("test.judge", step, actor, CostClass.REASONING, brief="buy now")
    call.request = step.quote("buy now").request
    call.attempt_id = uuid4()
    outcome = await step.perform(call)
    assert outcome.probe["answered_by"] == "google/gemini-3.8-flash"


def test_fallbacks_stay_with_the_main_models_provider() -> None:

    gemini = offline_kernel().get("platform.reasoning", ReasoningRuntime)
    assert gemini.fallbacks == ("google/gemini-3.8-flash",)
    deepseek = offline_kernel(llm_model="featherless/deepseek-v4-pro").get(
        "platform.reasoning", ReasoningRuntime
    )
    assert deepseek.fallbacks == ()
