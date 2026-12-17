#!/usr/bin/env bash
# Set up the Adrenaline developer environment. Safe to re-run.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/dev-env.sh"
cd "$ROOT" || exit 1
trap 'echo "setup-dev.sh: failed at line $LINENO (exit $?): $BASH_COMMAND" >&2' ERR

check_prereqs || { echo; echo "Install the missing prerequisites (see docs/development-setup.md) and re-run."; exit 1; }
[ "$FAILURES" = 0 ] || { echo; echo "Fix the prerequisites above and re-run."; exit 1; }

step "Python dependencies (uv.lock)"
try "uv sync" uv sync --locked
ok "uv environment matches uv.lock"

step "Plugin marketplaces (pinned)"
while read -r name repo ref; do
  if [ -n "$ref" ] && [ "$(marketplace_head "$name")" = "$ref" ]; then
    ok "$name @ ${ref:0:12}"
  else
    try "adding marketplace $name" claude plugin marketplace add "$repo${ref:+#$ref}" --scope project
    ok "$name added @ ${ref:0:12}"
  fi
done < <(declared_marketplaces)

step "Project plugins"
installed="$(project_plugins)"
while read -r id; do
  if grep -qxF "$id" <<<"$installed"; then
    ok "$id"
  else
    try "installing plugin $id" claude plugin install "$id" --scope project
    ok "$id installed"
  fi
done < <(declared_plugins)

step "Pyright (type checker and pyright-lsp language server)"
pyright_pin="$(locked_version pyright)"
if ! have pyright-langserver; then
  try "installing pyright $pyright_pin" uv tool install "pyright==$pyright_pin"
fi
if ! have pyright-langserver; then
  fail "pyright installed but not on PATH. Run 'uv tool update-shell', open a new shell, re-run."
  exit 1
fi
found="$(pyright_version)"
if [ "$found" = "$pyright_pin" ]; then ok "pyright $found"; else warn "pyright $found on PATH; uv.lock pins $pyright_pin (uv tool install --force pyright==$pyright_pin)"; fi

step "Playwright CLI and Chromium"
if ! have playwright-cli; then
  try "installing @playwright/cli $PLAYWRIGHT_CLI_VERSION" npm install -g "@playwright/cli@$PLAYWRIGHT_CLI_VERSION"
fi
pw_v="$(playwright-cli --version)"
if [ "$pw_v" != "$PLAYWRIGHT_CLI_VERSION" ]; then
  fail "playwright-cli $pw_v installed; Adrenaline pins $PLAYWRIGHT_CLI_VERSION. Not changing a global tool silently: run 'npm install -g @playwright/cli@$PLAYWRIGHT_CLI_VERSION' and re-run."
  exit 1
fi
ok "playwright-cli $pw_v"
try "installing Chromium for playwright-cli" playwright-cli install-browser chromium
if playwright-cli -s=adrenaline-setup open about:blank >/dev/null 2>&1; then
  playwright-cli -s=adrenaline-setup close >/dev/null 2>&1 || true
  ok "chromium launches"
else
  fail "chromium did not launch. On Linux install its system libraries: sudo npx playwright install-deps chromium"
fi

step "Skills"
try "linking library-provided skills" uvx "library-skills@$LIBRARY_SKILLS_VERSION" install --claude --yes --skill fastapi >/dev/null
for s in "${REQUIRED_SKILLS[@]}"; do
  [ -f ".claude/skills/$s/SKILL.md" ] && ok "skill $s" || fail "skill $s missing"
done

step "Context7 (CLI + skill; credentials stay personal)"
if context7_authenticated; then
  ok "Context7 authenticated"
else
  warn "Context7 works anonymously with low rate limits"
  manual "Optional: authenticate Context7 with 'npx ctx7@$CTX7_VERSION login' (or export CONTEXT7_API_KEY in your shell profile)"
fi

step "MCP servers (.mcp.json)"
if gemini_docs_declared; then
  ok "geminiDocs -> $GEMINI_DOCS_URL"
else
  fail ".mcp.json should declare only geminiDocs at $GEMINI_DOCS_URL"
fi
if claude mcp get geminiDocs 2>/dev/null | grep -q 'Connected'; then
  ok "geminiDocs approved and connected"
else
  manual "Start 'claude' in this repo, trust the folder and approve the geminiDocs MCP server"
fi

step "Summary"
if [ "$FAILURES" -gt 0 ]; then echo "  $FAILURES problem(s) above need attention."; fi
if [ "${#MANUAL[@]}" -gt 0 ]; then
  echo "  Remaining manual steps:"
  printf '    - %s\n' "${MANUAL[@]}"
fi
echo "  Restart Claude Code to load plugin and skill changes. Verify with scripts/check-dev.sh."
[ "$FAILURES" = 0 ]
