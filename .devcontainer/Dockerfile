FROM ubuntu:24.04

# git, curl, Python and the GitHub CLI
RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl ca-certificates python3 \
 && curl -fsSL -o /usr/share/keyrings/gh.gpg \
      https://cli.github.com/packages/githubcli-archive-keyring.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/gh.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/gh.list \
 && apt-get update \
 && apt-get install -y gh \
 && rm -rf /var/lib/apt/lists/*

# uv, for virtualenvs (harmless if the project isn't Python)
RUN curl -LsSf https://astral.sh/uv/install.sh \
      | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh

# No "Co-Authored-By: Claude" trailer on commits. Managed settings, not
# ~/.claude/settings.json: that lives in the persisted claude-home volume, which
# wouldn't pick up changes from the image, and the agent could edit it.
RUN mkdir -p /etc/claude-code \
 && printf '%s\n' '{"attribution": {"commit": ""}, "includeCoAuthoredBy": false}' \
      > /etc/claude-code/managed-settings.json

# Non-root user "dev" with the host's UID/GID so it can write to the
# bind-mounted repo. Remove whatever user/group the base image already
# has with those ids (e.g. "ubuntu" or "pwuser").
ARG UID=1000
ARG GID=1000
RUN old=$(getent passwd $UID | cut -d: -f1); [ -z "$old" ] || userdel -r "$old" 2>/dev/null || true; \
    old=$(getent group $GID | cut -d: -f1); [ -z "$old" ] || groupdel "$old" 2>/dev/null || true; \
    groupadd -g $GID dev && useradd -m -s /bin/bash -u $UID -g $GID dev
USER dev
ENV PATH="/home/dev/.local/bin:${PATH}"
RUN curl -fsSL https://claude.ai/install.sh | bash
# Pre-create the volume mount points so the volumes end up owned by dev
RUN mkdir -p /home/dev/.claude /home/dev/.cache/uv
# Keep all of Claude's state (incl. ~/.claude.json) in the persisted volume
ENV CLAUDE_CONFIG_DIR=/home/dev/.claude
