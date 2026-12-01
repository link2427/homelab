# Node guard

Every five minutes this CronJob removes `node.kubernetes.io/out-of-service`
from any node that has been Ready for at least ten minutes. It changes nothing
else and never adds a taint.

The taint is a manual tool for a dead node: it evicts every pod without a
matching toleration, including Longhorn's manager, CSI plugin and instance
manager. On November 11, 2026 it was applied to `precision-7810-01` during a
power-event recovery and not removed when the node came back. The node stayed
Ready with no Longhorn for 19 days. Single-replica volumes on it (the OpenHands
workspace home, DubQuick scratch) were faulted, Plex was down, and ten
three-replica volumes ran degraded.

Longhorn's `node-down-pod-deletion-policy` now moves workloads off a down node
by itself (see `../longhorn/failover-settings.yaml`), so the taint should not be
needed. If it is applied anyway, this job clears it.

```powershell
kubectl -n node-guard get cronjob,job
kubectl -n node-guard logs job/JOB_NAME
```
