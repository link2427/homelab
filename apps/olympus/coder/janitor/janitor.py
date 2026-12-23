#!/usr/bin/env python3
"""Release disks that deleted Coder workspaces left behind.

Homes created before September 6, 2026 use Retain storage classes, so deleting
the workspace left a Released volume that kept reserving disk space. Backups of
deleted workspaces also never expire: Longhorn applies its retention count only
when a volume's backup job runs. Both are deleted here after a grace period.
"""
import datetime as dt
import json
import re
import ssl
import sys
import urllib.request

API = "https://kubernetes.default.svc"
ACCOUNT = "/var/run/secrets/kubernetes.io/serviceaccount"
LONGHORN = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
NAMESPACES = {"coder", "coder-forge"}
# Only homes that Coder created. Databases and hand-made claims never match.
HOME = re.compile(r"coder-[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}-home")
VOLUME_GRACE = dt.timedelta(days=7)
BACKUP_GRACE = dt.timedelta(days=30)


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


def when(value):
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def is_home(namespace, claim):
    return namespace in NAMESPACES and HOME.fullmatch(claim or "") is not None


def abandoned_volumes(volumes, now):
    """Retained volumes whose workspace claim was deleted more than a week ago."""
    found = []
    for volume in volumes:
        claim = volume["spec"].get("claimRef") or {}
        since = volume["status"].get("lastPhaseTransitionTime")
        if (volume["status"].get("phase") == "Released"
                and volume["spec"].get("persistentVolumeReclaimPolicy") == "Retain"
                and volume["spec"].get("csi", {}).get("driver") == "driver.longhorn.io"
                and is_home(claim.get("namespace"), claim.get("name"))
                and since and now - when(since) >= VOLUME_GRACE):
            found.append(volume)
    return found


def expired_backups(backups, live, now):
    """Backups of workspace homes that no longer exist, a month after the last one."""
    found = []
    for backup in backups:
        status = backup["status"]
        source = json.loads((status.get("labels") or {}).get("KubernetesStatus") or "{}")
        last = status.get("lastBackupAt")
        if (backup["spec"].get("volumeName") not in live
                and is_home(source.get("namespace"), source.get("pvcName"))
                and last and now - when(last) >= BACKUP_GRACE):
            found.append(backup)
    return found


def main():
    now = dt.datetime.now(dt.timezone.utc)
    failures = 0
    for volume in abandoned_volumes(api("/api/v1/persistentvolumes")["items"], now):
        name, claim = volume["metadata"]["name"], volume["spec"]["claimRef"]["name"]
        # The tests make this atomic: a volume that was bound again is left alone.
        patch = [{"op": "test", "path": "/metadata/uid", "value": volume["metadata"]["uid"]},
                 {"op": "test", "path": "/metadata/resourceVersion",
                  "value": volume["metadata"]["resourceVersion"]},
                 {"op": "replace", "path": "/spec/persistentVolumeReclaimPolicy", "value": "Delete"}]
        try:
            api("/api/v1/persistentvolumes/" + name, "PATCH", patch, "application/json-patch+json")
            print(f"{name}: released ({claim})", flush=True)
        except Exception as error:
            failures += 1
            print(f"{name}: could not release: {error}", file=sys.stderr, flush=True)

    live = {v["metadata"]["name"] for v in api(LONGHORN + "volumes")["items"]}
    for backup in expired_backups(api(LONGHORN + "backupvolumes")["items"], live, now):
        name = backup["metadata"]["name"]
        size = int(backup["status"].get("dataStored") or 0) / 2**30
        try:
            # Longhorn removes the data from R2 before it drops the object.
            api(LONGHORN + "backupvolumes/" + name, "DELETE")
            print(f"{name}: deleted the backups of a deleted workspace, {size:.1f} GiB, "
                  f"last {backup['status']['lastBackupAt']}", flush=True)
        except Exception as error:
            failures += 1
            print(f"{name}: could not delete: {error}", file=sys.stderr, flush=True)
    return int(failures > 0)


if __name__ == "__main__":
    sys.exit(main())
