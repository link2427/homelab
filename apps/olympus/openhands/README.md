# OpenHands Agent Canvas on Olympus

OpenHands Agent Canvas runs as its own deployment, separate from Coder, at
https://openhands.jacob-neel.dev.

## Access

- Cloudflare's `olympus-access` tunnel sends `openhands.jacob-neel.dev` to
  Authentik's embedded outpost. The outpost requires an Authentik session
  (Google sign-in, limited to `jacob.neel@gmail.com`) before it forwards any
  request. The provider, application and policy are in
  [`../authentik/openhands-blueprint.yaml`](../authentik/openhands-blueprint.yaml).
- Canvas has no user sign-in of its own, so it is never reachable without the
  proxy: the network policy admits only Authentik's server pods, and nothing
  else exposes the pod.
- Inside the pod, Canvas listens on loopback, where it enforces its own Host and
  Origin checks (`OH_ALLOWED_HOSTS`). A small forwarder
  ([`image/forwarder.mjs`](image/forwarder.mjs)) is the only listening port. It
  passes requests through unchanged except for setting `Host` to the public
  name, so cross-site POSTs and WebSocket upgrades are still refused with 403.

Cloudflare tunnel rule, placed before the `*.jacob-neel.dev` Coder rule:

```yaml
- hostname: openhands.jacob-neel.dev
  service: http://authentik-server.authentik.svc.cluster.local:80
  originRequest:
    httpHostHeader: openhands.jacob-neel.dev
```

## Image

[`image/Dockerfile`](image/Dockerfile) pins Agent Canvas, Codex, the Codex ACP
bridge, uv and Python. The build downloads the exact Python backend and
automation service Canvas starts, and the pod runs uv offline, so startup never
picks up a new upstream package. [`image/constraints.txt`](image/constraints.txt)
holds Python packages back when an upstream release is broken.

The `Build OpenHands Agent Canvas` workflow builds the image, runs it as uid
1000 with every capability dropped, checks the backend, automation service and
the Host/Origin guard, then on `main` pushes it and pins its digest in
[`resources.yaml`](resources.yaml).

To update Canvas, change `AGENT_CANVAS_VERSION` (and the other pins if needed)
in the Dockerfile and open a pull request. The workflow tests it before merge.

## State

`openhands-home` (20 GiB, `longhorn-resilient`, three replicas) is mounted at
`/home/coder`: conversations, LLM and agent profiles, settings, automations,
Codex and Claude sign-ins, and the agents' working folders. Longhorn backs it up
to R2 daily and keeps seven. The PVC is excluded from Flux pruning.

Provider API keys and sign-ins live only on this volume. They are not in Git,
the image or any Kubernetes Secret.

The configuration was copied from the former `openhands` Coder workspace on
December 4, 2026, preserving paths under `/home/coder`: 57,889 files, every
checksum matching. Only Codex's temporary folder was left out. That workspace's
Canvas autostart was moved to `~/.config/olympus/autostart.disabled/` so two
copies never share the same sign-ins; its data is untouched as a fallback.

The image has no Chromium, so Canvas's optional browser tool is unavailable
("Error preloading chromium" at startup). Everything else works without it.

## Operations

```powershell
kubectl -n openhands rollout status deployment/openhands
kubectl -n openhands logs deployment/openhands --tail=100
kubectl -n openhands rollout restart deployment/openhands
```

Roll back the image by reverting the commit that pinned it. The volume keeps its
data across image changes.
