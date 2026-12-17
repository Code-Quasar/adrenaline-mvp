# Adrenaline

Adrenaline is an intelligent advertising platform that takes a merchant from
having a product to advertising it profitably: creative studio, media buyer,
analyst and controlled automation in one product, powered by the shared
Adrenaline Engine.

## Product context

Read before product, architecture or Studio work:

- `docs/product.md`: what Adrenaline is, its capabilities, the Engine, product
  and experience principles.
- `docs/studio.md`: what Studio does and its creative principles.
- `docs/engineering-principles.md`: rules every implementation must follow.

`skills/` holds the application's professional creative intelligence (the
advertising expertise the product draws on). It is separate from the
development skills in `.claude/skills/`; see `skills/README.md`.

Implementation must respect these documents. When a task would conflict with
them, or would settle product scope or overall architecture, raise it rather
than deciding silently.

## Development environment

Shared Claude Code setup lives in this repo: run `scripts/setup-dev.sh` once,
then `scripts/check-dev.sh` to verify. See `docs/development-setup.md`.

## Engineering conventions

- Python is managed with uv. Use `uv add` / `uv sync --locked` / `uv run`; never pip.
- Lint and format with `uv run ruff check` and `uv run ruff format`.
- Type-check with `uv run pyright`; test with `uv run pytest`.
- Before writing Gemini API code, consult the `geminiDocs` MCP server.
- For other library, framework or CLI documentation, use the `find-docs` skill (Context7 CLI).

## Git conventions

- Commit messages follow Conventional Commits, `<type>(<optional scope>): <description>`, with a concise, lowercase, imperative description of the meaningful outcome, not incidental details.
- Every commit message is a single line: no body, bullet points, footers or commentary.
- Never add AI attribution, co-author trailers or AI-generated signatures.
- Make each commit a meaningful, cohesive unit of work: group related changes under their broader purpose and fold minor supporting changes (configuration, metadata, conventions) into the work they serve. Avoid granular, temporary or artificially split commits.
- Create branches only for a real development or collaboration need; avoid stacked branches.
- Keep history linear: prefer fast-forward merges and rebasing over merge commits.
