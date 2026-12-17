#!/usr/bin/env bash
# Verify the Adrenaline developer environment. Read-only.
set -uo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/dev-env.sh"
cd "$ROOT" || exit 1

check_prereqs || { echo; echo "Missing prerequisites; see docs/development-setup.md"; exit 1; }

step "Python dependencies"
if uv sync --locked --check >/dev/null 2>&1; then ok ".venv matches uv.lock"; else fail ".venv out of sync with uv.lock (run scripts/setup-dev.sh)"; fi

step "Plugin marketplaces"
while read -r name _repo ref; do
  head="$(marketplace_head "$name")"
  if [ -z "$head" ]; then fail "$name not added"
  elif [ -n "$ref" ] && [ "$head" != "$ref" ]; then fail "$name at ${head:0:12}, expected ${ref:0:12}"
  else ok "$name @ ${head:0:12}"; fi
done < <(declared_marketplaces)

step "Project plugins"
installed="$(project_plugins)"
while read -r id; do
  if grep -qxF "$id" <<<"$installed"; then ok "$id"; else fail "$id not installed/enabled at project scope"; fi
done < <(declared_plugins)

step "Skills"
for s in "${REQUIRED_SKILLS[@]}"; do
  if [ -f ".claude/skills/$s/SKILL.md" ]; then ok "$s"; else fail "$s missing or broken link"; fi
done
if uvx "library-skills@$LIBRARY_SKILLS_VERSION" --check --claude >/dev/null 2>&1; then ok "library-skills: no drift"; else fail "library-skills reports drift (run scripts/setup-dev.sh)"; fi
[ -f .claude/rules/context7.md ] && ok "Context7 rule" || fail ".claude/rules/context7.md missing"

step "Tools"
if have playwright-cli && [ "$(playwright-cli --version)" = "$PLAYWRIGHT_CLI_VERSION" ]; then
  ok "playwright-cli $PLAYWRIGHT_CLI_VERSION"
else
  fail "playwright-cli $PLAYWRIGHT_CLI_VERSION not installed"
fi
if compgen -G "$(playwright_cache)/chromium-*" >/dev/null; then ok "chromium downloaded"; else fail "chromium not downloaded"; fi
pyright_pin="$(locked_version pyright)"
if ! have pyright-langserver; then fail "pyright-langserver not on PATH (pyright-lsp plugin will not start)"
elif [ "$(pyright_version)" = "$pyright_pin" ]; then ok "pyright $pyright_pin (matches uv.lock)"
else warn "pyright $(pyright_version) on PATH; uv.lock pins $pyright_pin"; fi
context7_authenticated && ok "Context7 authenticated" || warn "Context7 not authenticated (optional: npx ctx7@$CTX7_VERSION login)"

step "MCP"
gemini_docs_declared && ok ".mcp.json declares geminiDocs only" || fail ".mcp.json should declare only geminiDocs at $GEMINI_DOCS_URL"
if claude mcp get geminiDocs 2>/dev/null | grep -q 'Connected'; then ok "geminiDocs connected"; else warn "geminiDocs not approved/connected yet (approve it in Claude Code)"; fi

step "Shared files"
shared() { git ls-files -co --exclude-standard -- .claude .mcp.json .playwright CLAUDE.md scripts docs ':!scripts/dev-env.sh' ':!scripts/check-dev.sh'; }
latest="$(shared | xargs -r grep -nIE "$PINNED_LATEST_RE" 2>/dev/null || true)"
if [ -z "$latest" ]; then ok "pinned tools are never called as @latest"; else fail "@latest used for a pinned tool:"; echo "$latest" | sed 's/^/        /'; fi
hits="$(shared | xargs -r grep -nIE '(/home/|/Users/|sk-[A-Za-z0-9_-]{16,}|ctx7sk-|AIza[0-9A-Za-z_-]{30,}|"(api[_-]?key|token|secret)"[[:space:]]*:)' 2>/dev/null || true)"
if [ -z "$hits" ]; then ok "no credentials or machine paths"; else fail "possible secret or absolute path:"; echo "$hits" | sed 's/^/        /'; fi

echo
if [ "$FAILURES" = 0 ]; then echo "Environment OK."; else echo "$FAILURES check(s) failed."; fi
[ "$FAILURES" = 0 ]
