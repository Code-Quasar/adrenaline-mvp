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
