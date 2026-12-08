#!/usr/bin/env bash
# Build (cached, so quick after the first time) and start the dev container,
# with git and gh authenticated by this project's read-only token. Usage:
#   ./run_docker.sh                                        # shell in the container
#   ./run_docker.sh claude --dangerously-skip-permissions  # straight into Claude
set -euo pipefail

REPO="$(cd "$(dirname "$0")" && pwd)"
NAME="$(basename "$REPO" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9\n' '-')"
ENV_FILE="$HOME/.config/claude-docker/$NAME.env"

if [ ! -f "$ENV_FILE" ]; then
  echo "Missing $ENV_FILE (should contain GH_TOKEN=...)" >&2
  exit 1
fi

# The read-only .git mount needs a real .git, or Docker creates a root-owned one.
if [ ! -d "$REPO/.git" ]; then
  echo "No $REPO/.git: run 'git init' on the host first" >&2
  exit 1
fi

docker build -q \
  --build-arg UID="$(id -u)" --build-arg GID="$(id -g)" \
  -t "$NAME-claude" -f "$REPO/.devcontainer/Dockerfile" "$REPO/.devcontainer" \
  >/dev/null

# Quoted heredoc: nothing inside is expanded on the host, and apostrophes are safe.
SETUP="$(cat <<'EOF'
set -e
gh auth setup-git
git config --global url."https://github.com/".insteadOf git@github.com:
git config --global --add safe.directory "$PWD"
# Venv in /tmp, not the repo's .venv, which belongs to the host.
uv venv -q --python python3 /tmp/venv
. /tmp/venv/bin/activate
uv pip install -q -e ".[test]" ruff mypy
exec "${@:-bash}"
EOF
)"

# The repo is mounted at the same path as on the host, so Claude's per-project
# memory and history (keyed on the working directory) don't collide between
# projects sharing the claude-home volume.
# .git, this script and .devcontainer are mounted read-only on top: they run on
# the host later (git hooks, `docker build`, this script), so the agent mustn't
# be able to change them. This means commits are made from the host, not here.
docker run -it --rm \
  --env-file "$ENV_FILE" \
  -v "$REPO:$REPO" -w "$REPO" \
  -v "$REPO/.git:$REPO/.git:ro" \
  -v "$REPO/run_docker.sh:$REPO/run_docker.sh:ro" \
  -v "$REPO/.devcontainer:$REPO/.devcontainer:ro" \
  -v claude-home:/home/dev/.claude \
  -v uv-cache:/home/dev/.cache/uv \
  "$NAME-claude" bash -c "$SETUP" setup "$@"
