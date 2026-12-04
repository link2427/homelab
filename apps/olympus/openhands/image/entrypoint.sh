#!/bin/bash
# Start the forwarder, then Agent Canvas on loopback. If either exits, the
# container exits and Kubernetes restarts it.
set -euo pipefail

mkdir -p "$HOME/openhands/workspace"
cd "$HOME/openhands/workspace"

node /opt/openhands/forwarder.mjs &
forwarder=$!

agent-canvas --port "${OH_CANVAS_PORT:-3000}" &
canvas=$!

wait -n "$forwarder" "$canvas"
status=$?
kill "$forwarder" "$canvas" 2>/dev/null || true
exit "$status"
