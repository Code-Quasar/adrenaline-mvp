import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from adrenaline.kernel.testing import offline_kernel
from adrenaline.platform.assets.capability import LocalMediaStore
from adrenaline.platform.catalog.capability import BillingUnit, ModelCatalog
from adrenaline.platform.providers.openai_compat.client import ChatClient
from adrenaline.platform.reasoning.capability import (
    ChatReasoner,
    MalformedAnswerError,
    ReasoningRequest,
    ReasoningRuntime,
    ReasoningStep,
)

MODEL_ID = "featherless/deepseek-v4-pro"


class Verdict(BaseModel):
    good: bool
    why: str


class JudgeStep(ReasoningStep[str, Verdict]):
    version = "test.judge/1"
    system = "Judge the line."
    expected_output_tokens = 1000

    def prompt(self, brief: str) -> str:
        return f"Line: {brief}"


def request() -> ReasoningRequest:
    runtime = ReasoningRuntime(ModelCatalog.load(), None, LocalMediaStore(Path("unused")), MODEL_ID)
    return JudgeStep(runtime).quote("buy now").request


def reasoner(*answers: str) -> tuple[ChatReasoner, list[dict[str, object]]]:
    bodies: list[dict[str, object]] = []
    queue = list(answers)

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        usage = {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.001}
        message = {"role": "assistant", "content": queue.pop(0)}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": usage})

    chat = ChatClient(
        base_url="https://llm.test/v1",
        api_key="k",
        timeout_s=5,
        transport=httpx.MockTransport(handle),
    )
    return ChatReasoner(chat), bodies


async def ask(runtime: ChatReasoner) -> object:
    model = ModelCatalog.load().get(MODEL_ID)
    return await runtime.answer(request(), model, Verdict)


def test_a_step_quotes_its_exact_request_from_the_catalog() -> None:
    runtime = ReasoningRuntime(ModelCatalog.load(), None, LocalMediaStore(Path("unused")), MODEL_ID)
    step = JudgeStep(runtime)
    quote = step.quote("buy now")
    assert not step.live
    assert quote.model.id == MODEL_ID
    assert quote.request.compiler_version == "test.judge/1"
    assert quote.request.prompt == "Line: buy now"
    assert quote.request.schema_name == "Verdict"
    assert quote.units[BillingUnit.OUTPUT_TOKENS] == 1000
    assert quote.units[BillingUnit.INPUT_TOKENS] > 0
    assert quote.request.fingerprint() == step.quote("buy now").request.fingerprint()
    assert quote.request.fingerprint() != step.quote("buy later").request.fingerprint()


async def test_sends_the_endpoint_name_and_the_schema() -> None:
    runtime, bodies = reasoner('```json\n{"good": true, "why": "clear"}\n```')
    answer = await ask(runtime)
    assert answer == answer
    body = bodies[0]
    assert body["model"] == "deepseek-ai/DeepSeek-V4-Pro"
    messages = body["messages"]
    assert isinstance(messages, list)
    assert '"why"' in messages[0]["content"]  # pyright: ignore[reportUnknownArgumentType]


async def test_fills_the_schema_and_reports_what_it_cost() -> None:
    runtime, _ = reasoner('<think>maybe</think>Here: {"good": true, "why": "x"} done')
    model = ModelCatalog.load().get(MODEL_ID)
    answer = await runtime.answer(request(), model, Verdict)
    assert answer.value == Verdict(good=True, why="x")
    assert (answer.attempts, answer.model, answer.cost_usd) == (1, MODEL_ID, Decimal("0.001"))


async def test_asks_once_more_when_the_answer_does_not_fit() -> None:
    runtime, bodies = reasoner('{"good": "maybe"}', '{"good": true, "why": "fixed"}')
    model = ModelCatalog.load().get(MODEL_ID)
    answer = await runtime.answer(request(), model, Verdict)
    assert answer.value.why == "fixed"
    assert (answer.attempts, answer.input_tokens, answer.cost_usd) == (2, 20, Decimal("0.002"))
    retry = bodies[1]["messages"]
    assert isinstance(retry, list)
    assert len(retry) == 4  # pyright: ignore[reportUnknownArgumentType]


async def test_gives_up_after_two_bad_answers() -> None:
    runtime, _ = reasoner("{}", "not json")
    with pytest.raises(MalformedAnswerError):
        await ask(runtime)


def test_runs_offline_without_an_endpoint() -> None:
    runtime = offline_kernel(llm_model=MODEL_ID).get("platform.reasoning", ReasoningRuntime)
    assert runtime.reasoner is None
    assert runtime.model_id == MODEL_ID


def test_gemini_is_the_default_and_offline_without_a_project() -> None:
    runtime = offline_kernel().get("platform.reasoning", ReasoningRuntime)
    assert runtime.model_id == "google/gemini-4-hydrogen"
    assert runtime.reasoner is None


def test_live_with_an_endpoint() -> None:
    kernel = offline_kernel(llm_model=MODEL_ID, llm_base_url="https://llm.test/v1", llm_api_key="k")
    assert isinstance(kernel.get("platform.reasoning", ReasoningRuntime).reasoner, ChatReasoner)


def test_refuses_a_model_that_cannot_reason() -> None:
    with pytest.raises(ValueError, match="not a reasoning model"):
        offline_kernel(llm_model="google/gemini-nano-banana-2.1").get(
            "platform.reasoning", ReasoningRuntime
        )
