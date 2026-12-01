#!/usr/bin/env python3
"""Remove a forgotten out-of-service taint once its node is healthy again.

The taint is applied by hand to force volumes off a dead node. Nothing removes
it. A node that later returns stays Ready but runs no ordinary pods, so
Longhorn never starts there and every replica on it stays offline.
"""
import datetime as dt
import json
import ssl
import sys
import urllib.request

API = "https://kubernetes.default.svc"
ACCOUNT = "/var/run/secrets/kubernetes.io/serviceaccount"
TAINT = "node.kubernetes.io/out-of-service"
SETTLE = dt.timedelta(minutes=10)


def api(path, method="GET", body=None, content_type="application/json"):
    token = open(ACCOUNT + "/token").read().strip()
    request = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + token, "Content-Type": content_type,
                 "Accept": "application/json"})
    context = ssl.create_default_context(cafile=ACCOUNT + "/ca.crt")
    with urllib.request.urlopen(request, timeout=30, context=context) as response:
        return json.load(response)


def stale(node, now):
    """Return (taints to keep, reason), or (None, reason) when nothing changes."""
    taints = node["spec"].get("taints") or []
    if not any(t["key"] == TAINT for t in taints):
        return None, ""
    ready = next((c for c in node["status"].get("conditions", []) if c["type"] == "Ready"), None)
    if not ready or ready["status"] != "True":
        return None, "not Ready; taint kept"
    since = dt.datetime.fromisoformat(ready["lastTransitionTime"].replace("Z", "+00:00"))
    if now - since < SETTLE:
        return None, "Ready for less than ten minutes; taint kept"
    return [t for t in taints if t["key"] != TAINT], "Ready since " + ready["lastTransitionTime"]


def main():
    now = dt.datetime.now(dt.timezone.utc)
    failures = 0
    for node in api("/api/v1/nodes")["items"]:
        name = node["metadata"]["name"]
        keep, reason = stale(node, now)
        if keep is None:
            if reason:
                print(f"{name}: {reason}", flush=True)
            continue
        # The test operation makes the change atomic against concurrent edits.
        patch = [{"op": "test", "path": "/spec/taints", "value": node["spec"]["taints"]},
                 {"op": "replace", "path": "/spec/taints", "value": keep}]
        try:
            api("/api/v1/nodes/" + name, "PATCH", patch, "application/json-patch+json")
            print(f"{name}: removed {TAINT} ({reason})", flush=True)
        except Exception as error:
            failures += 1
            print(f"{name}: could not remove {TAINT}: {error}", file=sys.stderr, flush=True)
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
