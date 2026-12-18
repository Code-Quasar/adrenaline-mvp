"""Lab commands.

    uv run python -m adrenaline.lab image "PROMPT" [--image product.jpg]    # a keyframe
    uv run python -m adrenaline.lab omni "PROMPT" [--first-frame keyframe.png] [options]
    uv run python -m adrenaline.lab resume ATTEMPT_ID   # keep waiting, or settle an unknown outcome

Every paid call is estimated first, needs your confirmation (or --yes within
--max-usd), and is recorded in `generation_attempts` in a "Lab" workspace.
"""

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from adrenaline.bootstrap import EngineRoom, build_engine_room
from adrenaline.core import trace
from adrenaline.core.actor import Actor
from adrenaline.core.settings import Settings
from adrenaline.foundation.google.nano_banana import NanoBananaAdapter
from adrenaline.foundation.google.omni import OmniAdapter
from adrenaline.foundation.google.provider import GoogleProvider
from adrenaline.generation.inputs import BriefRejectedError
from adrenaline.generation.nano_banana.compiler import KeyframeBrief
from adrenaline.generation.omni.compiler import ClipBrief
from adrenaline.production.attempts import AttemptView
from adrenaline.production.clips import ClipService
from adrenaline.production.keyframes import KeyframeService
from adrenaline.production.models import AttemptStatus
from adrenaline.production.trace_store import EventWriter
from adrenaline.tenancy.lab import lab_actor as tenancy_lab_actor

# The lab acts as one fixed local user, separate from any real account.


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m adrenaline.lab")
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
    return parser.parse_args(argv)


def _prompt_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("prompt", nargs="?", help="prompt text (or use --prompt-file)")
    command.add_argument("--prompt-file", type=Path, help="UTF-8 file with the prompt")
    command.add_argument(
        "--image", type=Path, action="append", default=[], help="reference image (repeatable)"
    )
    command.add_argument("--yes", action="store_true", help="skip the confirmation prompt")


async def lab_actor(room: EngineRoom) -> Actor:
    return await tenancy_lab_actor(room.tenancy)


def google(room: EngineRoom) -> GoogleProvider:
    if room.google is None:
        raise SystemExit(
            "Set ADRENALINE_GCP_PROJECT and ADRENALINE_GCP_BUCKET (and GCP credentials) first."
        )
    return room.google


def clip_service(room: EngineRoom) -> ClipService:
    adapter = OmniAdapter(google(room))
    return ClipService(room.sessions, room.models, room.pricing, adapter, room.media)


def keyframe_service(room: EngineRoom) -> KeyframeService:
    adapter = NanoBananaAdapter(google(room))
    return KeyframeService(room.sessions, room.models, room.pricing, adapter, room.media)


def read_prompt(args: argparse.Namespace) -> str:
    prompt = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else args.prompt
    if not prompt:
        raise SystemExit("Give a prompt or --prompt-file.")
    return prompt


async def confirm(usd: Decimal, args: argparse.Namespace) -> bool:
    if usd > args.max_usd:
        raise SystemExit(f"Estimate exceeds --max-usd {args.max_usd}; nothing was sent.")
    answer = "y" if args.yes else await asyncio.to_thread(input, "Spend this? [y/N] ")
    if answer.strip().lower() != "y":
        print("Nothing was sent.")
        return False
    return True


def report(room: EngineRoom, view: AttemptView) -> int:
    print(f"\nattempt   {view.id}")
    print(f"status    {view.status}")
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
        print(f"file      {(room.settings.media_root / view.output_key).resolve()}")
    for issue in view.validation_issues or []:
        print(f"check     {issue}")
    if view.error:
        print(f"error     {view.error}")
    if view.status is AttemptStatus.RUNNING:
        print(f"\nStill running. Continue with: python -m adrenaline.lab resume {view.id}")
    if view.status is AttemptStatus.OUTCOME_UNKNOWN:
        print(
            "\nThe request may have been accepted and billed. It was NOT resent. If Google "
            "ran it, the video lands in the bucket within minutes; collect it with: "
            f"python -m adrenaline.lab resume {view.id}"
        )
    return 0 if view.status is AttemptStatus.SUCCEEDED else 1


async def run_image(args: argparse.Namespace, room: EngineRoom) -> int:
    keyframes = keyframe_service(room)
    try:
        estimate = keyframes.estimate(
            KeyframeBrief(
                prompt=read_prompt(args),
                aspect_ratio=args.aspect,
                image_size=args.size,
                references=tuple(args.image),
            )
        )
    except (BriefRejectedError, ValidationError) as error:
        raise SystemExit(f"Brief rejected: {error}") from None

    request = estimate.request
    print(f"model     {estimate.model.display_name}")
    print(f"image     {request.aspect_ratio} {request.image_size}")
    print(f"images    {len(request.images)} reference(s)")
    print(f"prompt    {request.text}")
    print(f"estimate  ${estimate.usd} (image output; input and thinking tokens extra)")
    if not await confirm(estimate.usd, args):
        return 1

    actor = await lab_actor(room)
    attempt_id = await keyframes.start(actor, estimate)
    print(f"attempt   {attempt_id} generating...")
    view = await keyframes.run(actor, attempt_id)
    status = report(room, view)
    if view.output_key:
        path = (room.settings.media_root / view.output_key).resolve()
        print(f"\nStart a clip from it: python -m adrenaline.lab omni ... --first-frame {path}")
    return status


async def run_omni(args: argparse.Namespace, room: EngineRoom) -> int:
    clips = clip_service(room)
    try:
        estimate = clips.estimate(
            ClipBrief(
                prompt=read_prompt(args),
                duration_s=args.duration,
                aspect_ratio=args.aspect,
                resolution=args.resolution,
                first_frame=args.first_frame,
                references=tuple(args.image),
            )
        )
    except (BriefRejectedError, ValidationError) as error:
        raise SystemExit(f"Brief rejected: {error}") from None

    request = estimate.request
    mode = "foreground" if args.foreground else "background"
    print(f"model     {estimate.model.display_name} ({mode})")
    print(f"clip      {request.duration_s}s {request.aspect_ratio} {request.resolution}")
    print(f"images    {len(request.images)}")
    print(f"prompt    {request.text}")
    print(f"estimate  ${estimate.usd} (video output; input tokens extra, typically cents)")
    if not await confirm(estimate.usd, args):
        return 1

    actor = await lab_actor(room)
    attempt_id = await clips.start(actor, estimate, background=not args.foreground)
    print(f"attempt   {attempt_id} submitting...")
    snapshot = await clips.submit(actor, attempt_id)
    if snapshot is not None:
        print(f"job       {snapshot.job_id} ({snapshot.provider_status}); waiting...")
    return report(room, await clips.wait(actor, attempt_id, snapshot))


async def run_resume(args: argparse.Namespace, room: EngineRoom) -> int:
    actor = await lab_actor(room)
    clips = clip_service(room)
    view = await clips.get(actor, args.attempt_id)
    if view.status is AttemptStatus.OUTCOME_UNKNOWN:
        return report(room, await clips.reconcile(actor, args.attempt_id))
    return report(room, await clips.wait(actor, args.attempt_id))


async def main(argv: list[str]) -> int:
    args = parse_args(argv)
    room = build_engine_room(Settings())  # pyright: ignore[reportCallIssue]
    writer = EventWriter(room.sessions)  # lab runs are traced and saved like console runs
    trace.add_sink(writer)
    try:
        with trace.run():
            return await _dispatch(args, room)
    finally:
        trace.remove_sink(writer)
        await writer.drain()
        await room.aclose()


async def _dispatch(args: argparse.Namespace, room: EngineRoom) -> int:
    match args.command:
        case "image":
            return await run_image(args, room)
        case "omni":
            return await run_omni(args, room)
        case _:
            trace.attach(args.attempt_id)
            return await run_resume(args, room)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
