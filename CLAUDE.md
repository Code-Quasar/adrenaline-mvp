# Adrenaline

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
