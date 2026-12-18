"""Lab commands.

    uv run python -m adrenaline.lab omni "PROMPT" [options]
    uv run python -m adrenaline.lab omni --prompt-file scene.txt --image presenter.png
    uv run python -m adrenaline.lab resume ATTEMPT_ID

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
from adrenaline.core.actor import Actor
from adrenaline.core.ids import UserId
from adrenaline.core.settings import Settings
from adrenaline.foundation.google.omni import OmniAdapter
from adrenaline.generation.omni.compiler import BriefRejectedError, ClipBrief
from adrenaline.production.clips import AttemptView, ClipService
from adrenaline.production.models import AttemptStatus

# The lab acts as one fixed local user, separate from any real account.
LAB_USER = UserId(UUID("00000000-0000-4000-8000-00000000a1ab"))


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m adrenaline.lab")
    commands = parser.add_subparsers(dest="command", required=True)

    omni = commands.add_parser("omni", help="generate one Gemini Omni Flash clip")
    omni.add_argument("prompt", nargs="?", help="prompt text (or use --prompt-file)")
    omni.add_argument("--prompt-file", type=Path, help="UTF-8 file with the prompt")
    omni.add_argument("--duration", type=int, default=6, help="seconds, 3-15 (default 6)")
    omni.add_argument("--aspect", default="9:16", help="9:16 or 16:9 (default 9:16)")
    omni.add_argument("--resolution", default="720p", help="360p, 720p, 1080p or 4k")
    omni.add_argument("--first-frame", type=Path, help="image to start the clip from")
    omni.add_argument(
        "--image", type=Path, action="append", default=[], help="reference image (repeatable)"
    )
    omni.add_argument(
        "--foreground",
        action="store_true",
        help="wait on one long request instead of background mode + polling",
    )
    omni.add_argument("--max-usd", type=Decimal, default=Decimal("2.00"))
    omni.add_argument("--yes", action="store_true", help="skip the confirmation prompt")

    resume = commands.add_parser("resume", help="keep waiting on a running attempt")
    resume.add_argument("attempt_id", type=UUID)
    return parser.parse_args(argv)


async def lab_actor(room: EngineRoom) -> Actor:
    actors = await room.tenancy.actors_for(LAB_USER)
    return actors[0] if actors else await room.tenancy.create_workspace(LAB_USER, "Lab")


def clip_service(room: EngineRoom) -> ClipService:
    if room.google is None:
        raise SystemExit("Set GEMINI_API_KEY (or ADRENALINE_GEMINI_API_KEY) first.")
    return ClipService(
        room.sessions, room.models, room.pricing, OmniAdapter(room.google), room.media
    )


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
            "\nThe request may have been accepted and billed. It was NOT resent. "
            "Check the Google AI Studio usage page before trying again."
        )
    return 0 if view.status is AttemptStatus.SUCCEEDED else 1


async def run_omni(args: argparse.Namespace, room: EngineRoom) -> int:
    prompt = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else args.prompt
    if not prompt:
        raise SystemExit("Give a prompt or --prompt-file.")
    clips = clip_service(room)
    try:
        estimate = clips.estimate(
            ClipBrief(
                prompt=prompt,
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
    if estimate.usd > args.max_usd:
        raise SystemExit(f"Estimate exceeds --max-usd {args.max_usd}; nothing was sent.")
    answer = "y" if args.yes else await asyncio.to_thread(input, "Spend this? [y/N] ")
    if answer.strip().lower() != "y":
        print("Nothing was sent.")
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
    return report(room, await clip_service(room).wait(actor, args.attempt_id))


async def main(argv: list[str]) -> int:
    args = parse_args(argv)
    room = build_engine_room(Settings())  # pyright: ignore[reportCallIssue]
    try:
        if args.command == "omni":
            return await run_omni(args, room)
        return await run_resume(args, room)
    finally:
        await room.aclose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
