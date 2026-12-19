# Development setup

This repo is the source of truth for Adrenaline's Claude Code environment.
Nothing here depends on any founder's personal Claude configuration.

## Prerequisites

Install these yourself (once per machine):

| Tool | Version | Notes |
| --- | --- | --- |
| git | any recent | |
| [uv](https://docs.astral.sh/uv/) | ≥ 0.13.17 | installs Python 3.15 for you |
| Node.js + npm | ≥ 20 | for Playwright CLI and Context7 CLI |
| [Claude Code](https://code.claude.com) | ≥ 2.1.324 | `claude update` |

The scripts run on Linux, macOS and Windows through WSL; native Windows is
not supported.

Linux: if Chromium fails to launch, install its system libraries once with
`sudo npx playwright install-deps chromium`.

## Set up

```bash
git clone <repo-url> adrenaline && cd adrenaline
scripts/setup-dev.sh   # idempotent; re-run any time
scripts/check-dev.sh   # read-only verification
```

Then start `claude` in the repo and:

1. Trust the folder.
2. Approve the `geminiDocs` MCP server when prompted (or run `/mcp`).
3. Optional: `npx ctx7@0.13.5 login` for higher Context7 rate limits.

## What you get

| Layer | Where | What |
| --- | --- | --- |
| Plugins | `.claude/settings.json` | superpowers, gemini-skills, pyright-lsp, frontend-design, skill-creator, pr-review-toolkit (incl. code simplifier), security-guidance |
| Marketplaces | `.claude/settings.json` | `gemini-skills` pinned to a reviewed commit; the official marketplace is built in |
| Skills | `.claude/skills/` | `uv`, `ruff` (Astral), `find-docs` (Context7), `playwright-cli`, `library-skills`; `fastapi` is a symlink into `.venv` that setup recreates (not tracked) |
| Rules | `CLAUDE.md`, `.claude/rules/context7.md` | shared instructions |
| MCP | `.mcp.json` | `geminiDocs` → `https://gemini-api-docs-mcp.dev` (official Gemini docs server, no auth) |
| Tools | `scripts/dev-env.sh`, `uv.lock` | `@playwright/cli` 0.1.26 + Chromium, `ctx7` 0.13.5, `library-skills` 0.0.22, pyright from `uv.lock` (installed as a uv tool so the LSP is on PATH) |

Pyright is the only Python type checker and language server. Astral's plugin is
not used because it also starts the `ty` language server; only its `uv` and
`ruff` skills are vendored.

## Vendored skills

Copied unchanged except for version pins; each folder keeps its upstream license.

| Skill | Source | License |
| --- | --- | --- |
| `uv`, `ruff` | astral-sh/agent-plugins @ `5909ea5a` | MIT or Apache-2.0 |
| `find-docs`, `rules/context7.md` | `ctx7 setup` (upstash/context7), calls pinned to `ctx7@0.13.5` | MIT |
| `playwright-cli` | `playwright-cli install --skills` 0.1.26, install hint pinned | Apache-2.0 + NOTICE |
| `library-skills` | `library-skills --tool-skill` 0.0.22 | MIT |

## Known overlap (personal setups only)

Plugin skills can't be disabled individually, so a founder whose personal
setup includes `example-skills` (anthropics/skills) or the claude.ai-synced
`skill-creator` will see those alongside Adrenaline's `skill-creator` and
`frontend-design` plugins. The project plugins are canonical for Adrenaline.
Claude Code's built-in `/simplify` also overlaps with pr-review-toolkit's
code-simplifier agent.

## Running the application code

Configuration comes from environment variables or a local `.env`; copy
`.env.example` and fill in what you need. Only `ADRENALINE_DATABASE_URL` is
required; without a Gemini key the provider is simply not built.

For a local database without Docker or sudo, `scripts/dev-db.sh start` creates
and starts one in `var/postgres` that matches `.env.example`. Stop it with
`scripts/dev-db.sh stop`.

```bash
uv run alembic upgrade head   # migrate the database in ADRENALINE_DATABASE_URL
uv run ruff check && uv run ruff format --check && uv run pyright
uv run pytest                 # never calls paid APIs
```

Integration tests need PostgreSQL. They use `ADRENALINE_TEST_DATABASE_URL` when
set (the role must be allowed to create databases); otherwise they start a
throwaway server from local PostgreSQL binaries (`initdb`, `pg_ctl`, e.g.
`sudo apt install postgresql` or `brew install postgresql`), so no running
server or Docker is needed. Without either, they are skipped with a reason.

Tests marked `live` call real provider APIs and may cost money; they are
excluded by default and run only with `uv run pytest -m live`.

Google models run on the Gemini platform in our Google Cloud project, billed to
its Cloud Billing account (not AI Studio). To try generation by hand you need:

- `ADRENALINE_GCP_PROJECT`: the project ID, with the Vertex AI API enabled.
- `ADRENALINE_GCP_BUCKET`: a `gs://bucket/prefix` where input images and generated
  videos are exchanged with Google.
- Credentials with access to both: a service-account key file outside the repo in
  `ADRENALINE_GCP_CREDENTIALS_FILE`, or `gcloud auth application-default login`.
- A migrated database and ffmpeg.

Each run costs money:

```bash
uv run python -m adrenaline.studio.lab image "PROMPT" --size 1K                  # keyframe, ~$0.03
uv run python -m adrenaline.studio.lab omni "PROMPT" --first-frame KEYFRAME.png  # 6 s 720p, ~$0.42
```

Add `--plan` to either command to run it for $0: the exact request and price
are recorded as a simulated attempt and nothing is sent, so no credentials are
needed. A planned keyframe leaves a placeholder frame of the right shape that a
planned clip can use as its first frame.

Each command prints its estimate and asks before sending anything. `--image`
adds reference images, and `--help` lists the other options. Every attempt is
recorded in `generation_attempts`, and its output is saved under
`ADRENALINE_MEDIA_ROOT`. If a clip run is interrupted, continue it with
`python -m adrenaline.studio.lab resume ATTEMPT_ID`.

### Reasoning model

Understand, Decide, Plan and Evaluate think with an LLM, one call per feature:
each feature is a `ReasoningStep` (`platform/reasoning/`) with its own prompt
and version; its answer schema is its result type. Every engine feature is a
`Step[Brief, Result]` (`kernel/step.py`) of one kind: `ReasoningStep` for an
LLM answer, `MediaStep` and `JobStep` (`platform/generation/`) for a model
that makes an image or a clip and returns it as `Rendered`. Every caller runs
a step through `kernel.runner` (`kernel/runner.py`), which takes the step's
node from its folder and its cost class from that node's manifest. A step is
engine work like a clip: the kernel runs it
through the middleware, so it is quoted from the catalog price, simulated in
plan mode (run live in preview and produce), recorded in `generation_attempts`
with its exact request, and its answer is saved as JSON beside the media.

`ADRENALINE_LLM_MODEL` names the catalog model (default
`google/gemini-4-hydrogen`). A Google model runs on the Gemini platform with the
same project and credentials as the media models; the answer schema is sent as
the Interactions `response_format`, and thinking is billed as output.
`ADRENALINE_LLM_THINKING_LEVEL` (low, medium, high, xhigh; default high) sets
how hard it thinks, and `ADRENALINE_LLM_LOCATION` where it runs when not
`ADRENALINE_GCP_LOCATION`: a location's shared capacity can be full (429
"Resource exhausted") while another's is not, so `us` is a fallback for
`global`. Gemini 4 is often refused to new pay-as-you-go projects, even on the
priority tier, so a step refused for capacity answers on
`ADRENALINE_LLM_FALLBACK_MODELS` (default `["google/gemini-3.8-flash"]`), priced
as that model, and the refused model is skipped for ten minutes. The interim `featherless/deepseek-v4-pro` still runs on its
OpenAI-compatible endpoint when `ADRENALINE_LLM_BASE_URL` and
`ADRENALINE_LLM_API_KEY` are set. Without its provider, steps run only in plan
mode.

```bash
uv run python -m adrenaline.studio.lab product --file page.txt          # a product profile, ~$0.015
uv run python -m adrenaline.studio.lab product --file page.txt --plan   # the request and price, $0
```

### Engine Console

The internal Engine Console exposes the same keyframe and clip controls in a
local browser UI, with estimates, explicit spend confirmation, live traces,
results and run history. Start its two local-only servers in separate terminals:

```bash
uv run python -m adrenaline.studio.api       # http://127.0.0.1:8000
cd web && npm install && npm run dev  # http://127.0.0.1:5173
```

Run `uv run alembic upgrade head` first. Catalogs, history, estimates and
**Plan $0** runs work without Google credentials; Generate returns a clear
unavailable response until the GCP project and bucket are configured. The
**Engine map** tab draws the whole engine from its manifests. The backend recomputes every estimate
before submission, rejects stale confirmations, and enforces
`ADRENALINE_CONSOLE_MAX_USD` (default `$2.00`).

### Engine layers

`src/adrenaline/` has one folder per top-level area, each with a `manifest.py`
that says which area it belongs to:

- **Features** (`understand`, `decide`, `plan`, `make`, `evaluate`): what shapes
  the ad. Only these are drawn as the tree on the Engine map. A feature's tools
  live in `<feature>/tools/<tool>/` and turn a source (an image, a reference ad,
  a library query) into one of its settings.
- **Middleware** (`middleware/`): scope, settings, mode, cost, approval, policy,
  ledger and quality. The kernel runs them as a chain, by `order`, around every
  feature call whose cost class they apply to (`kernel/chain.py`). A feature
  never imports them: it only quotes, sends, simulates and resumes its work.
- **Platform** (`platform/`): database, media store, model catalog, provider
  clients, tenancy, skills. **App** (`studio/`): the console API, the lab and
  the workspace UI.

Each branch hands the next one a typed result, defined in its `handoff.py`
and named in its manifest's `hands_on`: Understand → `Understanding`, Decide →
`Decision` (one `CreativeBrief` per variant), Plan → `ProductionPlan`, Make →
`Production`, Evaluate → `Review`. Each section of those types belongs to the
feature that produces it, in that feature's `schemas.py`, even while the
feature is still planned. Every brief section is a `SettingValue`
(`kernel/choices.py`): its value, who chose it (engine, merchant, a reference
or a library) and whether it is locked; a locked value is never replaced.

Every folder below holds one node at any depth. A node with a `capability.py`
is working; one without it is planned. `core/` and `kernel/` are shared and sit
outside the graph. Create nodes with the scaffold, never by hand:

```bash
uv run python -m adrenaline.kernel new decide.environment.weather --title Weather --summary "..." --cost reasoning --setting "Weather=Clear, overcast, rain or snow."
uv run python -m adrenaline.kernel new decide.style.tools.from_moodboard --cost reasoning --summary "..."   # a tool of a feature
uv run python -m adrenaline.kernel new middleware.audit --order 75 --summary "..."   # a step of the chain
uv run python -m adrenaline.kernel new review --rank 6 --area feature --title Review --summary "..."   # a new branch
uv run python -m adrenaline.kernel implement decide.environment.weather --kind reasoning   # the step, its brief, prompts/system.md and a test
uv run python -m adrenaline.kernel sync    # depends_on from the imports, consumes/produces from each step's types, then refresh docs/engine-graph.json
uv run python -m adrenaline.kernel graph   # the engine as a tree; check runs every rule
```

A feature is a step, so `implement` asks for its kind: `reasoning` (an LLM
answer), `media` (a model makes one file), `job` (a model runs a long job) or
`compute` (local code). A `ProcessStep` is local work that waits on a
process, like ffmpeg in Composition. The step's brief and result go in `schemas.py`, beside
any section types already designed there. What a step consumes and produces is
read from those types: its result, and the sections its brief holds (or the
brief itself). The map shows it, and `check` fails when a manifest disagrees.

Steps make layers. Each branch that runs as a whole defines its layer in
`<branch>/layer.py` (`kernel/layer.py`: `Layer[In, Out]`), taking what the
branch before it handed on and building its own handoff; `kernel.engine` runs
the branches in order. Every step a layer runs goes through one `Run`: one
merchant, one mode and one budget. The run prices steps through the chain
and refuses any set that would go over the budget before one of them starts;
steps that do not depend on each other run together. In plan mode every paid
step and reasoning call is simulated (reasoning steps hand on their `example`,
clips a labelled placeholder of the right shape and length), so a whole layer
can be tried for $0. Today four branches have layers:

- **Understand**: Product → `Understanding`.
- **Decide**: strategy and output, then format and hook, then script, then
  the art direction (cast, location, style, product shots, voice, edit,
  captions), then light and set → `Decision` (which carries the
  `Understanding` it was decided from). Offer and proof are not decided yet.
- **Plan**: storyboard, then continuity and router → a `ProductionPlan`. The
  cast become identities with their looks; the style, place, light and voice
  become the `direction` every scene is asked for; frames, captions, music and
  end card become its `finish`. Each scene is priced by quoting the Make step
  that will render it.
- **Make**: each person's keyframe first; then every scene, given the
  keyframes of the people in it and the product photos when the product is in
  frame; a linked scene starts from the last frame of the one before. Then the
  music is picked and the scenes are cut into one file per delivered frame:
  trimmed, stills moved, on-screen text and captions burned in, music ducked
  under the voices, loudness at -14 LUFS, the brand's end card last →
  `Production` with its `cuts`. Composition runs in plan mode too, so the cut
  of a simulated run shows the ad's rhythm, words and music for $0.

Sound effects come from Freesound when `ADRENALINE_FREESOUND_API_KEY` is set
(apply at freesound.org/apiv2/apply). The storyboard puts the edit's sound
design into each scene as short English cues; Make finds the most relevant
sound for each, only Creative Commons 0 or Attribution (an ad is commercial
use, so non-commercial sounds are never used), stores its preview once, lays it
in from the start of its scene, and keeps its credit on the cut's audio
tracks. Attribution sounds must be credited where the ad is published.
Without a key, ads are cut without effects. Effects are free, so they are
found in plan mode too.

Spoken lines are voiced by the video model inside each clip, as Decide's
voice says; a line over a still is shown as a caption only. There is no
separate voice or music model yet.

Music comes only from a licensed library: a folder (`ADRENALINE_MUSIC_LIBRARY`,
default `var/library/music`) of audio files and a `library.yaml` listing each
with its moods, energy, length and licence. A listed file that is missing is
skipped; with no track sharing a mood word, the ad has no music.

```yaml
tracks:
  - file: sunny-acoustic.m4a
    title: Sunny acoustic
    moods: [warm, upbeat, acoustic]
    energy: medium
    seconds: 32
    licence: Licensed from <library>, perpetual, ads allowed
```

A reasoning step names the creative expertise it draws on in `skills`
(`skills/<skill>` or one of its references); it is added after the step's own
instructions:

```bash
uv run python -m adrenaline.studio.lab layer understand material.json --to make --plan
uv run python -m adrenaline.studio.lab layer make plan.json --max-usd 1.00
```

Imports go from app to features and middleware, and from both to platform.
Features never import middleware, and the platform imports neither.
`tests/unit/kernel/test_rules.py` checks every manifest against the source and
that `docs/engine-graph.json` is current.

## Personal, never committed

`.claude/settings.local.json`, `CLAUDE.local.md`, `.env` and `.env.*`
(`.env.example` is allowed), `.venv/`, `.agents/`, `.playwright-cli/`,
browser binaries, Context7 login, MCP approvals, claude.ai connectors and
your user-scope plugins.

## Changing the setup

- Add a plugin: `claude plugin install <id> --scope project`, commit `.claude/settings.json`.
- Bump a tool: edit the pin in `scripts/dev-env.sh` (or `uv.lock` for pyright), re-run setup.
  For Playwright CLI also run `playwright-cli install --skills`, re-pin the install hint in
  the skill, refresh `LICENSE`/`NOTICE`, and commit.
- Bump a marketplace: change its `ref` in `.claude/settings.json`, re-run setup.
- New Python dependency with bundled skills: `uv add <pkg>`, then
  `uvx library-skills@0.0.22 install --claude --skill <name>` and add it to `scripts/setup-dev.sh`.
