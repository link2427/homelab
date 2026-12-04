# OpenHands Agent Canvas for Olympus.
# Every version is pinned here; a release changes only through a reviewed commit.
FROM ghcr.io/astral-sh/uv:0.13.6@sha256:af22a52f5eafef3d78e551599d405c02df61919d18028f0cea8eda93bc9986d0 AS uv

FROM node:24-bookworm@sha256:cc20f01f0ea153efb1ec65804424f45637920784bba93874171d228c386fcb5f

ARG AGENT_CANVAS_VERSION=1.48.0
ARG CODEX_VERSION=0.166.0
ARG CODEX_ACP_VERSION=1.10.0
ARG PYTHON_VERSION=3.13

# Tools the agents use when they work in the local runtime.
RUN apt-get update && apt-get install -y --no-install-recommends \
      tini ca-certificates curl git openssh-client jq ripgrep less procps unzip zstd \
      build-essential python3 python3-venv \
    && rm -rf /var/lib/apt/lists/* \
    && userdel -r node \
    && groupadd --gid 1000 coder \
    && useradd --uid 1000 --gid 1000 --home-dir /home/coder --shell /bin/bash coder

COPY --from=uv /uv /uvx /usr/local/bin/

ENV OPENHANDS_ROOT=/opt/openhands \
    UV_PYTHON_INSTALL_DIR=/opt/openhands/python \
    UV_CACHE_DIR=/opt/openhands/uv-cache \
    UV_CONSTRAINT=/opt/openhands/constraints.txt \
    UV_PYTHON=/opt/openhands/bin/python3 \
    NPM_CONFIG_UPDATE_NOTIFIER=false

COPY constraints.txt /opt/openhands/constraints.txt

RUN mkdir -p /opt/openhands/bin \
    && uv python install "${PYTHON_VERSION}" \
    && ln -s "$(uv python find "${PYTHON_VERSION}")" /opt/openhands/bin/python3 \
    && npm install -g --prefix /opt/openhands/npm \
         "@openhands/agent-canvas@${AGENT_CANVAS_VERSION}" \
         "@openai/codex@${CODEX_VERSION}" \
         "@agentclientprotocol/codex-acp@${CODEX_ACP_VERSION}" \
    && rm -rf /root/.npm

ENV PATH=/opt/openhands/npm/bin:/opt/openhands/bin:/usr/local/bin:/usr/bin:/bin

# Download the Python backend and automation service now, with the same
# constraints the running pod uses, so startup never resolves new releases.
COPY warm.mjs /opt/openhands/warm.mjs
RUN node /opt/openhands/warm.mjs \
    && chown -R 1000:1000 /opt/openhands/uv-cache \
    && rm -rf /root/.cache

COPY forwarder.mjs entrypoint.sh /opt/openhands/
RUN chmod 0755 /opt/openhands/entrypoint.sh

# Offline at runtime: uv may only use what was downloaded above.
ENV UV_OFFLINE=true \
    UV_PYTHON_DOWNLOADS=never \
    HOME=/home/coder \
    OH_PUBLIC_HOST=openhands.jacob-neel.dev \
    OH_ALLOWED_HOSTS=openhands.jacob-neel.dev

USER 1000:1000
WORKDIR /home/coder
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/opt/openhands/entrypoint.sh"]
