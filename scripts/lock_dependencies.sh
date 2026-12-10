#!/usr/bin/env bash
# Regenerate the pinned lock files from requirements.in and requirements-dev.in.
#
#   scripts/lock_dependencies.sh            keep current versions, add/remove what changed
#   scripts/lock_dependencies.sh --upgrade  move everything to the newest allowed versions
#
# Needs uv (https://docs.astral.sh/uv/). The lock files are "universal": one file
# works on every supported Python version (3.10+) and operating system.
set -euo pipefail
cd "$(dirname "$0")/.."

common=(--universal --python-version 3.10 --quiet "$@")
uv pip compile requirements.in -o requirements.txt "${common[@]}"
uv pip compile requirements-dev.in -o requirements-dev.txt "${common[@]}"
echo "Updated requirements.txt and requirements-dev.txt."
