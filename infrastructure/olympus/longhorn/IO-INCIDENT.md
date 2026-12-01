# Atlas storage contention — September 9, 2026

Large workspace image unpacks repeatedly caused Longhorn replica I/O timeouts
on Atlas. CPU, memory, free space, and node readiness were adequate. A single
unpack reproduced the problem with the recovery clone detached. Concurrent
image pulls are therefore not the only trigger.

The initial sample showed sdb at 100% busy, about 75 MB/s writes, 2.6 seconds
mean write latency, and roughly 70% full I/O pressure. Replica operations
exceeded their eight-second timeout. Healthy remote replicas continued serving
affected volumes; no entire volume became faulted during these observations.
The original Coder workspace remained on its existing build and pod with zero
restarts. Healthy snapshots after recovery do not establish safe behavior under
the same load.

At 05:01:49 UTC, the required recovery-clone replica rebuild also triggered an
Atlas replica failure for the Coder PostgreSQL volume. Its remaining replicas
kept the database available. Image unpack is therefore not the only workload
that exposes the storage limitation.

## Retained mitigation and rollout hold

`rebuild-settings.yaml` limits simultaneous replica rebuilds to one per node,
reducing competing recovery work. Replica counts and storage layout are
unchanged. The existing Coder cache has the verified image on all four compute
nodes, so current canary restarts do not require a cold pull.

The recovery template also allocated an unused 60 GiB ordinary home alongside
its external cloned home. That empty claim reserved another 120 GiB across two
replicas and prevented the clone's second replica from scheduling at the
configured 110% overprovisioning limit. The template now omits the unused claim;
its deletion was verified against zero actual data and no pod references. The
real clone, original home, replica counts, and storage reservation policy were
preserved. The second clone replica could then rebuild normally.

Avoid further large unpack benchmarks while the underlying issue is unresolved.

### December 1, 2026

The Coder promotion gate that this incident introduced is removed. It did not
protect the disk and it froze every Agent and Forge fix for twelve weeks; see
[Coder reliability](../../../apps/olympus/coder/RELIABILITY.md). Mitigations
that replace it:

- `engine-replica-timeout` is 30 s instead of 8 s (`failover-settings.yaml`),
  so a stall of a few seconds no longer fails a replica and forces a rebuild
  on the same disk.
- The workspace image is rebuilt monthly and when its own inputs change,
  not daily and not for template-only changes.
- Harness release checks run hourly instead of every 15 minutes, and a release
  that fails validation is no longer reinstalled on every run.

Observed the same day: the 04:00 UTC workspace backup and one `du` over a
56 GiB home each failed every Atlas replica within minutes at the old 8 s
timeout. The disk itself is unchanged and still the limit.

The 30 s timeout reaches a volume only when its engine next starts (attach or
pod restart). Rolling out the new workspace image at 05:51 UTC the same day
again failed every Atlas replica of the volumes that were still attached with
the old 8 s value. They rebuilt from their other replicas; no workload stopped.

## Rejected trials and restored configuration

A bounded BFQ scheduler trial reproduced replica failures after about 48
seconds. A separate containerd write limit of 16 MiB/s and 512 write IOPS reduced
observed traffic to about 5.5 MiB/s and 461 IOPS but still reproduced failures
after 101 seconds. The latter reused partial image cache and was not a completed
cold-pull benchmark. Both clients were canceled when failures appeared; delayed
failures and replica recovery continued afterward. Neither trial is a fix.

Both changes were rolled back without a reboot. The live Talos `machine.sysfs`
configuration explicitly restores:

```yaml
machine:
  sysfs:
    block/sdb/queue/scheduler: mq-deadline
    fs/cgroup/podruntime/runtime/io.max: "8:16 rbps=max wbps=max riops=max wiops=max"
```

Verify the actual scheduler and cgroup file after a Talos configuration change;
application is asynchronous. The kernel may display the unlimited `io.max` as
empty. Deleting the scheduler key restored the wrong selection in an earlier
trial, so use the explicit original value. No temporary Talos try remains active.

The CRI daemon uses `/podruntime/runtime`; Longhorn and workspace processes use
separate `/kubepods` cgroups. The trial did not impose a workload I/O limit.
See [Linux I/O controls](https://cdn.kernel.org/doc/html/latest/admin-guide/cgroup-v2.html)
and [Talos machine configuration](https://docs.siderolabs.com/talos/v1.12/reference/configuration/v1alpha1/config)
for the control semantics.

## Unresolved diagnosis

Atlas sdb reports a 500 GB, nonrotational, RAID0 logical device in write-through
mode, WWID `naa.600508b1001ccc3727510b6fbcfa400f`. The inspected kernel log did
not show a matching medium error or controller reset. These observations do
not establish physical drive or RAID controller health. Physical drive,
controller, and cache-protection diagnostics remain outstanding. Do not enable
volatile write cache, repurpose another disk, or reduce replicas as a shortcut.

Recover all replicas and resolve the storage limitation before validating
future image rotation under load and allowing Coder production promotion.
