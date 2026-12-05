#!/usr/bin/env bash
# Module 0, step 1: can this machine do the job? Read-only.
set -u

ok()   { printf 'PASS  %s\n' "$*"; }
warn() { printf 'WARN  %s\n' "$*"; }
bad()  { printf 'FAIL  %s\n' "$*"; }

if [[ "$(uname)" == "Darwin" ]]; then
  free_gb=$(df -g "$HOME" | awk 'NR==2 {print $4}')
  mem_gb=$(( $(sysctl -n hw.memsize) / 1073741824 ))
else
  free_gb=$(df -BG --output=avail "$HOME" | tail -1 | tr -dc 0-9)
  mem_gb=$(( $(awk '/MemTotal/ {print $2}' /proc/meminfo) / 1048576 ))
fi
echo "RAM ${mem_gb} GB, free disk ${free_gb} GB on \$HOME"
if   (( free_gb >= 20 )); then ok "disk: enough for everything"
elif (( free_gb >= 12 )); then warn "disk: tight. Use the cloud model only, and clean the uv cache after install"
else bad "disk: under 12 GB free. Free space or put UV_CACHE_DIR and the repos on an external drive"; fi

command -v uv >/dev/null && ok "uv $(uv --version | cut -d' ' -f2)" || bad "uv missing (brew install uv)"
command -v git >/dev/null && ok "git" || bad "git missing"
if command -v container >/dev/null; then
  if container system status >/dev/null 2>&1; then ok "Apple container platform running (Davit uses it)"
  else warn "Apple container platform installed but not running (open Davit, or: container system start)"; fi
else warn "Apple container tool not found (needed for the Davit route; otherwise use Homebrew Postgres)"; fi
if command -v psql >/dev/null; then ok "psql $(psql --version | awk '{print $3}')"; else warn "psql missing (optional)"; fi
if command -v llama-server >/dev/null; then ok "llama-server on PATH"
elif [[ -x "${LLAMA_CPP:-$HOME/code/llama.cpp}/build/bin/llama-server" ]]; then ok "llama-server in ${LLAMA_CPP:-$HOME/code/llama.cpp}"
else warn "llama-server not found (needed only for step 7)"; fi
[[ -n "${OPENROUTER_API_KEY:-}" ]] && ok "OPENROUTER_API_KEY is set" || warn "OPENROUTER_API_KEY not set in this shell"
