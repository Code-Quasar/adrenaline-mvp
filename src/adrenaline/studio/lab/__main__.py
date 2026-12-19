"""Lab commands.

    uv run python -m adrenaline.studio.lab image "PROMPT" [--image product.jpg]    # a keyframe
    uv run python -m adrenaline.studio.lab omni "PROMPT" [--first-frame keyframe.png] [options]
    uv run python -m adrenaline.studio.lab resume ATTEMPT_ID  # wait, or settle an unknown outcome
    uv run python -m adrenaline.studio.lab product --file page.txt [--name NAME] [--url URL]

Every paid call goes through the engine's middleware: it is estimated first,
needs your confirmation (or --yes within --max-usd and the settings cap), and is
recorded in `generation_attempts` in a "Lab" workspace.
"""

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, ValidationError

from adrenaline.bootstrap import build_engine
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.settings import Settings
from adrenaline.kernel import modes
from adrenaline.kernel.contract import CostClass
from adrenaline.kernel.factory import CapabilityUnavailableError, Engine
from adrenaline.kernel.modes import Mode
from adrenaline.kernel.pipeline import Call, Work
from adrenaline.make.image.capability import ImageStep
from adrenaline.make.image.schemas import KeyframeBrief
from adrenaline.make.inputs import BriefRejectedError
from adrenaline.make.video.capability import VideoStep
from adrenaline.make.video.schemas import ClipBrief
from adrenaline.middleware.cost.capability import estimate_of
from adrenaline.middleware.ledger.capability import AttemptView, Ledger
from adrenaline.middleware.ledger.models import AttemptStatus
from adrenaline.middleware.ledger.trace_store import EventWriter
from adrenaline.platform.db.capability import Database
from adrenaline.platform.tenancy.lab import lab_actor as tenancy_lab_actor
from adrenaline.platform.tenancy.service import TenancyService
from adrenaline.understand.product.capability import ProductStep
from adrenaline.understand.product.schemas import ProductSource

# The lab acts as one fixed local user, separate from any real account.


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m adrenaline.studio.lab")
    commands = parser.add_subparsers(dest="command", required=True)

    image = commands.add_parser("image", help="generate one Nano Banana keyframe")
    _prompt_arguments(image)
    image.add_argument("--aspect", default="9:16", help="aspect ratio (default 9:16)")
    image.add_argument("--size", default="2K", help="1K, 2K or 4K (default 2K)")
    image.add_argument("--max-usd", type=Decimal, default=Decimal("0.50"))

    omni = commands.add_parser("omni", help="generate one Gemini Omni Flash clip")
    _prompt_arguments(omni)
    omni.add_argument("--duration", type=int, default=6, help="seconds, 3-15 (default 6)")
    omni.add_argument("--aspect", default="9:16", help="9:16 or 16:9 (default 9:16)")
    omni.add_argument("--resolution", default="720p", help="360p, 720p, 1080p or 4k")
    omni.add_argument("--first-frame", type=Path, help="image to start the clip from")
    omni.add_argument(
        "--foreground",
        action="store_true",
        help="wait on one long request instead of background mode + polling",
    )
    omni.add_argument("--max-usd", type=Decimal, default=Decimal("2.00"))

    resume = commands.add_parser(
        "resume",
        help="keep waiting on a running clip attempt, or settle one whose outcome is unknown",
    )
    resume.add_argument("attempt_id", type=UUID)

    product = commands.add_parser(
        "product", help="read a product page or description into a product profile (reasoning)"
    )
    product.add_argument("text", nargs="?", help="the product text (or use --file)")
    product.add_argument("--file", type=Path, help="UTF-8 file with the product page as text")
    product.add_argument("--name", help="the product's name, when known")
    product.add_argument("--url", help="the product page, for the record")
    product.add_argument(
        "--plan", action="store_true", help="record the request and its price, ask nothing ($0)"
    )
    return parser.parse_args(argv)


def _prompt_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("prompt", nargs="?", help="prompt text (or use --prompt-file)")
    command.add_argument("--prompt-file", type=Path, help="UTF-8 file with the prompt")
    command.add_argument(
        "--image", type=Path, action="append", default=[], help="reference image (repeatable)"
    )
    command.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    command.add_argument(
        "--plan",
        action="store_true",
        help="record the exact request and price, send nothing ($0, no credentials needed)",
    )


async def lab_actor(engine: Engine) -> Actor:
    return await tenancy_lab_actor(engine.get("platform.tenancy", TenancyService))


async def quoted(engine: Engine, step: Work, brief: object) -> Call:
    """A call priced by the cost middleware, in the current mode."""
    runner = engine.runner
    try:
        return await runner.quote(step, await lab_actor(engine), brief)
    except CapabilityUnavailableError:
        cost = runner.cost_of(runner.node_of(step))
        hint = (
            "Set ADRENALINE_LLM_BASE_URL and ADRENALINE_LLM_API_KEY"
            if cost is CostClass.REASONING
            else "Set ADRENALINE_GCP_PROJECT and ADRENALINE_GCP_BUCKET (and GCP credentials)"
        )
        raise SystemExit(f"{hint} first, or add --plan.") from None


async def run_call(engine: Engine, call: Call) -> AttemptView:
    """Approve and record the attempt, then run it, all through the middleware."""
    attempt_id = await engine.runner.start(call)
    print(f"attempt   {attempt_id} {'simulating' if call.simulated else 'sending'}...")
    await engine.runner.run(call)
    ledger = engine.get("middleware.ledger", Ledger)
    return await ledger.recorder.view(call.actor, attempt_id)


def read_prompt(args: argparse.Namespace) -> str:
    prompt = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else args.prompt
    if not prompt:
        raise SystemExit("Give a prompt or --prompt-file.")
    return prompt


async def confirm(usd: Decimal, args: argparse.Namespace) -> bool:
    if args.plan:
        print("plan      nothing will be sent or billed")
        return True
    if usd > args.max_usd:
        raise SystemExit(f"Estimate exceeds --max-usd {args.max_usd}; nothing was sent.")
    answer = "y" if args.yes else await asyncio.to_thread(input, "Spend this? [y/N] ")
    if answer.strip().lower() != "y":
        print("Nothing was sent.")
        return False
    return True


def report(engine: Engine, view: AttemptView) -> int:
    print(f"\nattempt   {view.id}")
    print(f"status    {view.status}{' (simulated: nothing was sent)' if view.simulated else ''}")
    if view.provider_job_id:
        print(f"job       {view.provider_job_id}")
    print(f"estimate  ${view.estimated_usd}")
    if view.actual_usd is not None:
        print(f"actual    ${view.actual_usd}")
    if view.seconds_to_accept is not None:
        print(f"accepted  after {view.seconds_to_accept:.1f}s")
    if view.seconds_total is not None:
        print(f"finished  after {view.seconds_total:.1f}s")
    if view.output_key:
        print(f"file      {(engine.settings.media_root / view.output_key).resolve()}")
    for issue in view.validation_issues or []:
        print(f"check     {issue}")
    if view.error:
        print(f"error     {view.error}")
    if view.status is AttemptStatus.RUNNING:
        print(f"\nStill running. Continue with: python -m adrenaline.studio.lab resume {view.id}")
    if view.status is AttemptStatus.OUTCOME_UNKNOWN:
        print(
            "\nThe request may have been accepted and billed. It was NOT resent. If Google "
            "ran it, the video lands in the bucket within minutes; collect it with: "
            f"python -m adrenaline.studio.lab resume {view.id}"
        )
    return 0 if view.status is AttemptStatus.SUCCEEDED else 1


async def run_image(args: argparse.Namespace, engine: Engine) -> int:
    keyframes = engine.get("make.image", ImageStep)
    try:
        brief = KeyframeBrief(
            prompt=read_prompt(args),
            aspect_ratio=args.aspect,
            image_size=args.size,
            references=tuple(args.image),
        )
        call = await quoted(engine, keyframes, brief)
    except (BriefRejectedError, ValidationError) as error:
        raise SystemExit(f"Brief rejected: {error}") from None

    estimate = estimate_of(call)
    request = estimate.request
    print(f"model     {estimate.model.display_name}")
    print(f"image     {request.aspect_ratio} {request.image_size}")
    print(f"images    {len(request.images)} reference(s)")
    print(f"prompt    {request.text}")
    print(f"estimate  ${estimate.usd} (image output; input and thinking tokens extra)")
    if not await confirm(estimate.usd, args):
        return 1
    call.confirmed = estimate.usd
    view = await run_call(engine, call)
    status = report(engine, view)
    if view.output_key and not view.simulated:
        path = (engine.settings.media_root / view.output_key).resolve()
        print(
            f"\nStart a clip from it: python -m adrenaline.studio.lab omni ... --first-frame {path}"
        )
    return status


async def run_omni(args: argparse.Namespace, engine: Engine) -> int:
    clips = engine.get("make.video", VideoStep)
    try:
        brief = ClipBrief(
            prompt=read_prompt(args),
            duration_s=args.duration,
            aspect_ratio=args.aspect,
            resolution=args.resolution,
            first_frame=args.first_frame,
            references=tuple(args.image),
        )
        call = await quoted(engine, clips, brief)
    except (BriefRejectedError, ValidationError) as error:
        raise SystemExit(f"Brief rejected: {error}") from None

    estimate = estimate_of(call)
    request = estimate.request
    mode = "foreground" if args.foreground else "background"
    print(f"model     {estimate.model.display_name} ({mode})")
    print(f"clip      {request.duration_s}s {request.aspect_ratio} {request.resolution}")
    print(f"images    {len(request.images)}")
    print(f"prompt    {request.text}")
    print(f"estimate  ${estimate.usd} (video output; input tokens extra, typically cents)")
    if not await confirm(estimate.usd, args):
        return 1
    call.confirmed = estimate.usd
    call.background = not args.foreground
    return report(engine, await run_call(engine, call))


async def run_resume(args: argparse.Namespace, engine: Engine) -> int:
    actor = await lab_actor(engine)
    call = engine.runner.resuming(engine.get("make.video", VideoStep), actor, args.attempt_id)
    recorder = engine.get("middleware.ledger", Ledger).recorder
    view = await recorder.view(actor, args.attempt_id)
    if view.status not in {AttemptStatus.RUNNING, AttemptStatus.OUTCOME_UNKNOWN}:
        return report(engine, view)
    try:
        await engine.runner.run(call)
    except CapabilityUnavailableError:
        raise SystemExit("Resuming needs the GCP project, bucket and credentials.") from None
    return report(
        engine, await engine.get("middleware.ledger", Ledger).recorder.view(actor, args.attempt_id)
    )


async def run_product(args: argparse.Namespace, engine: Engine) -> int:
    """One reasoning step, through the middleware like any model call."""
    step = engine.get("understand.product", ProductStep)
    text = args.file.read_text(encoding="utf-8") if args.file else args.text
    try:
        source = ProductSource(text=text or "", name=args.name, url=args.url)
    except ValidationError as error:
        raise SystemExit(f"Source rejected: {error}") from None
    call = await quoted(engine, step, source)
    estimate = estimate_of(call)
    print(f"model     {estimate.model.display_name}")
    print(f"estimate  ${estimate.usd} (typical answer; billed by the tokens used)")
    if args.plan:
        print("plan      nothing will be sent or billed")
    attempt_id = await engine.runner.start(call)
    print(f"attempt   {attempt_id} {'simulating' if call.simulated else 'thinking'}...")
    outcome = await engine.runner.run(call)
    if isinstance(outcome.value, BaseModel):
        print(outcome.value.model_dump_json(indent=2))
    if outcome.usage is not None:
        print(f"tokens    {outcome.usage.input_tokens} in, {outcome.usage.total_output_tokens} out")
    view = call.facts.get("attempt")
    if not isinstance(view, AttemptView):
        raise RuntimeError("the ledger did not record the attempt")
    return report(engine, view)


async def main(argv: list[str]) -> int:
    args = parse_args(argv)
    engine = build_engine(Settings())  # pyright: ignore[reportCallIssue]
    writer = EventWriter(
        engine.get("platform.db", Database).sessions
    )  # lab runs are traced and saved like console runs
    trace.add_sink(writer)
    mode = Mode.PLAN if getattr(args, "plan", False) else Mode.PRODUCE
    try:
        with modes.use(mode), trace.run():
            return await _dispatch(args, engine)
    finally:
        trace.remove_sink(writer)
        await writer.drain()
        await engine.aclose()


async def _dispatch(args: argparse.Namespace, engine: Engine) -> int:
    match args.command:
        case "image":
            return await run_image(args, engine)
        case "omni":
            return await run_omni(args, engine)
        case "product":
            return await run_product(args, engine)
        case _:
            trace.attach(args.attempt_id)
            return await run_resume(args, engine)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
