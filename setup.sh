#!/usr/bin/env bash
# Bootstrap the dockit toolchain. No sudo, no system pip.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --extra dev
echo
echo "--- dockit doctor ---"
./bin/dockit doctor
