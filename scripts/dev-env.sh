# shellcheck shell=bash disable=SC2034
# Shared pins and helpers for setup-dev.sh and check-dev.sh.

PLAYWRIGHT_CLI_VERSION="0.1.26"
LIBRARY_SKILLS_VERSION="0.0.22"
CTX7_VERSION="0.13.5"
MIN_CLAUDE_VERSION="2.1.324"
MIN_NODE_MAJOR=20

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
SETTINGS="$ROOT/.claude/settings.json"
GEMINI_DOCS_URL="https://gemini-api-docs-mcp.dev"
REQUIRED_SKILLS=(fastapi library-skills playwright-cli find-docs uv ruff)
PINNED_LATEST_RE='(ctx7|@playwright/cli|library-skills|pyright)@latest'

FAILURES=0
MANUAL=()
if [ -t 1 ]; then G=$'\033[32m' Y=$'\033[33m' R=$'\033[31m' N=$'\033[0m'; else G='' Y='' R='' N=''; fi
ok()   { printf '  %sok%s    %s\n' "$G" "$N" "$*"; }
warn() { printf '  %swarn%s  %s\n' "$Y" "$N" "$*"; }
fail() { printf '  %sFAIL%s  %s\n' "$R" "$N" "$*"; FAILURES=$((FAILURES + 1)); }
step() { printf '\n== %s\n' "$*"; }
manual() { MANUAL+=("$*"); }
have() { command -v "$1" >/dev/null 2>&1; }

try() { # try DESCRIPTION CMD...
  local what="$1"; shift
  "$@" || { local rc=$?; fail "$what failed (exit $rc): $*"; echo "  Fix the error above and re-run scripts/setup-dev.sh." >&2; exit "$rc"; }
}

pyright_version() { have pyright && pyright --version 2>/dev/null | awk '/^pyright /{print $2; exit}'; }

version_ge() { # version_ge A B: A >= B
  local i x y a b
  IFS=. read -ra a <<<"$1"
  IFS=. read -ra b <<<"$2"
  for i in 0 1 2; do
    x=${a[i]:-0} y=${b[i]:-0}
    [ "${x%%[!0-9]*}" -gt "${y%%[!0-9]*}" ] && return 0
    [ "${x%%[!0-9]*}" -lt "${y%%[!0-9]*}" ] && return 1
  done
  return 0
}

playwright_cache() {
  if [ -n "${PLAYWRIGHT_BROWSERS_PATH:-}" ]; then echo "$PLAYWRIGHT_BROWSERS_PATH"
  elif [ "$(uname)" = Darwin ]; then echo "$HOME/Library/Caches/ms-playwright"
  else echo "${XDG_CACHE_HOME:-$HOME/.cache}/ms-playwright"; fi
}

declared_marketplaces() { # name repo ref
  node -e '
    const m = require(process.argv[1]).extraKnownMarketplaces || {};
    for (const [n, v] of Object.entries(m)) console.log(n, v.source.repo, v.source.ref || "");
  ' "$SETTINGS"
}

declared_plugins() {
  node -e '
    const p = require(process.argv[1]).enabledPlugins || {};
    for (const [id, on] of Object.entries(p)) if (on) console.log(id);
  ' "$SETTINGS"
}

project_plugins() {
  claude plugin list --json 2>/dev/null | node -e '
    let s = ""; process.stdin.on("data", d => s += d).on("end", () => {
      for (const p of JSON.parse(s))
        if (p.scope === "project" && p.projectPath === process.argv[1] && p.enabled) console.log(p.id);
    });' "$ROOT"
}

marketplace_head() { # commit of marketplace $1's local clone
  local loc
  loc="$(claude plugin marketplace list --json 2>/dev/null | node -e '
    let s = ""; process.stdin.on("data", d => s += d).on("end", () => {
      const m = JSON.parse(s).find(x => x.name === process.argv[1]);
      if (m) console.log(m.installLocation);
    });' "$1")"
  [ -n "$loc" ] && git -C "$loc" rev-parse HEAD 2>/dev/null || true
}

context7_authenticated() {
  [ -n "${CONTEXT7_API_KEY:-}" ] || npx -y "ctx7@$CTX7_VERSION" whoami 2>/dev/null | grep -qi '^logged in'
}

gemini_docs_declared() {
  node -e '
    const s = require(process.argv[1]).mcpServers || {};
    process.exit(Object.keys(s).join() === "geminiDocs" && s.geminiDocs.url === process.argv[2] ? 0 : 1);
  ' "$ROOT/.mcp.json" "$GEMINI_DOCS_URL"
}

locked_version() { # version of $1 in uv.lock
  awk -v n="$1" '$0 == "name = \"" n "\"" {f=1; next} f && /^version = / {gsub(/"/, "", $3); print $3; exit}' "$ROOT/uv.lock"
}

check_prereqs() {
  step "Prerequisites"
  local missing=0
  for c in git uv node npm npx claude; do
    if have "$c"; then ok "$c found"; else fail "$c not found on PATH"; missing=1; fi
  done
  [ "$missing" = 0 ] || return 1
  local node_major claude_v
  node_major="$(node -p 'process.versions.node.split(".")[0]')"
  if [ "$node_major" -ge "$MIN_NODE_MAJOR" ]; then ok "node $(node --version)"; else fail "node >= $MIN_NODE_MAJOR required (found $(node --version))"; fi
  claude_v="$(claude --version | awk '{print $1}')"
  if version_ge "$claude_v" "$MIN_CLAUDE_VERSION"; then ok "claude $claude_v"; else fail "claude >= $MIN_CLAUDE_VERSION required (found $claude_v); run: claude update"; fi
}
