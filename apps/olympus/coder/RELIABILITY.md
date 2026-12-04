# Reliable Coder workspaces

Olympus Agent and Container Forge share an image with Codex, Claude Code,
OpenCode, Pi, Prime Agent, Reasonix, official DeepSeek Harness, OpenHands Agent
Canvas, and Grok Build. Linux, GPU, and Build keep their existing lean profiles.
All apps use native Coder cards, grouped into Development, Browser Agents,
Terminal Agents, Exports, and Maintenance. Browser apps remain owner-only.

## Startup and recovery

The image contains working tools and OpenHands' Python dependencies. Login,
editor startup, and service recovery do not require package registries. Named,
nonblocking Coder scripts start the services, configure local helpers, and check
releases independently. A registry failure is shown in Diagnostics without
preventing login.

The release check reuses an already validated image installation when its version
matches upstream, avoiding duplicate downloads and writes into the home volume.
Persistent homes skip recursive ownership changes when the root already has the
correct group. A first start on a node without the image allows up to 15 minutes
for its cold pull; later starts reuse the local image cache. The existing Spegel
image pre-puller now follows the verified workspace digest on all four amd64
compute nodes. It updates one node at a time. Before promotion, verify its
rollout completed and Longhorn recovered; cold unpacking during replica rebuilds
can otherwise exceed that allowance even when CPU and memory are available.

The Forge builder also skips recursive ownership changes on an existing home.
Startup and recovery restore owner-only permissions on DeepSeek's credentials;
older Kubernetes mounts may have added group access, which DeepSeek rejects.

Atlas's system disk stalls under large image unpacks; read the
[storage incident](../../../infrastructure/olympus/longhorn/IO-INCIDENT.md).
The workspace image is therefore rebuilt monthly and when `runtime/` or
`skills/` change, not daily and not for template-only changes, and the
pre-puller still updates one node at a time.

A failed script never marks the workspace unhealthy. Coder reports
"startup script exited with an error" for the whole workspace when any start
script returns non-zero, so every script here reports its problem and exits
zero: a registry outage, a slow OpenHands start or a bad upstream release
leaves a working workspace that says so in Diagnostics.

## Your own services

Every template runs **Keep user services running** at start and once a minute.
It starts each executable file in `~/.config/olympus/autostart.d` and starts it
again when it exits. A program must stay in the foreground. Output goes to
`~/.local/state/olympus/autostart/NAME.log`.

```sh
mkdir -p ~/.config/olympus/autostart.d
ln -s ~/openhands/start.sh ~/.config/olympus/autostart.d/openhands
```

This is what brings a self-installed service back after a pod restart or a node
reboot. Remove the file, or its execute bit, to stop it from returning.

To give such a service its own button and address, set the workspace's **Web
preview card name** (for example `OpenHands`) and point **Primary web preview**
at its port. The card then opens
`https://<name>--<workspace>--<owner>.jacob-neel.dev`, still owner-only behind
the Coder login. OpenHands Agent Canvas used to run this way; it is now its own
deployment at `https://openhands.jacob-neel.dev`
([OpenHands](../openhands/README.md)).

## Placement and resources

Automatic placement never uses `optiplex-hermes`, the only control-plane
machine. A workspace reserves a quarter of its memory limit (at least 1 GiB),
so the scheduler sees real demand and a busy node does not evict workspaces
first. In Linux, GPU and Build workspaces the editor is installed once under
`~/.local/share/olympus/code-server`; it used to be downloaded into `/tmp` on
every pod start.

Bulk storage keeps one copy on `precision-7810-01`. A workspace on it is
offline whenever that machine is. Use fast storage for anything that must stay
up.

The unprivileged supervisor restarts failed services, including cleaning up that
service's orphaned child processes after a launcher crash. A minute-by-minute
Coder recovery script also restarts a failed supervisor or a service that exhausted
its startup retries; deliberately stopped services stay stopped. It never resumes a
saved agent task. Terminal agents run in named Zellij sessions so a dropped
browser connection can reattach to the running session. Across a pod restart,
files, credentials, and saved histories persist; choose the task to resume.

DeepSeek currently requires a per-launch browser token. A loopback-only adapter
exchanges that token for DeepSeek's normal HttpOnly cookie after Coder has
authenticated the owner. It preserves the vendor's API/WebSocket authentication
and origin checks. Tokens are redacted from the adapter log. The DeepSeek card
uses its own subdomain; do not expose its port directly.

Grok Build is available as a terminal card and as the `Grok-Build` agent profile
in OpenHands. Use `grok login --device-auth` once if a Grok login is needed. Pick
that profile when starting a conversation. OpenHands' existing selected agent
and settings are preserved. No provider keys or paid requests are created by
setup or health tests.

## Updates

Coder checks all nine harnesses at startup and once an hour. Each release is
installed in a separate directory, checked with its CLI and, where applicable,
its web/backend readiness endpoints, then atomically selected for new sessions.
Running sessions retain their original executable and dependencies. Restart a
browser service when its current task is finished to adopt a new version.

A release that fails validation is deleted at once and held: one hour, then
doubling up to a day, before it is tried again. A newer release is tried
immediately. Before this, a rejected release was reinstalled every 15 minutes
without end; Reasonix 2 did that for eight weeks. `tools.json` can hold a tool
on one major line with `"major"`. Reasonix is held on 1.x because 2.x ships no
web UI in its package.

Major releases are staged for `olympus-adopt TOOL`. The image itself is rebuilt
monthly and on runtime changes, tested offline, then published with immutable
image digests. Existing workspaces adopt template/image changes only when the
owner chooses to update/restart; the catalog publisher never creates workspace
builds or stops a workspace.

CLI releases live in `~/.local/share/olympus/tools`. A process lock serializes
updates; inherited shared leases protect files used by running sessions.
Cleanup preserves the selected version, previous version, pending major update,
recent releases, and active leases. Each check also removes half-installed
releases and lease files of releases that no longer exist. With less than
3 GiB free, superseded releases are removed once; if that is not enough,
updates pause, every working version stays selected, and Diagnostics and the
**Agent tools** line on the workspace page say the disk is nearly full.
Configuration snapshots before first launch of a new version retain the five
most recent per tool in `~/.local/state/olympus/recovery`, with mode 0600.

Useful commands:

```sh
olympus-doctor                    # selected/running/latest versions and errors
olympus-agent-update [tool]       # check releases now
olympus-services status
olympus-services restart reasonix # also: editor, exports, deepseek, openhands
olympus-rollback reasonix         # choose the previous validated installation
olympus-adopt reasonix            # adopt a staged major release
```

Rollback changes the executable used by new sessions. It does not overwrite
current configuration/history. Review the saved configuration archive before
restoring it, and stop the affected service first if a schema migration needs
undoing. Never replace a live database with an older copy.

## Repository catalog

The `coder-catalog` CronJob checks GitHub every 15 minutes. Its GitHub App can
read repository metadata only, including current and future personal
repositories. Its separate Coder account has the template-admin role. Keys are
SOPS encrypted in `publisher-credentials.secret.yaml`; the job has no Kubernetes
API token, runs as UID 1000, drops capabilities, and has a read-only root
filesystem. Rotate the Coder publisher token before its one-year expiry.

The Python publisher is shared with `template/Publish-CoderTemplates.ps1`.
It filters archived repositories, sorts deterministically, and suggests up to
60 repositories with an explicit URL option for any other repository. Catalog
values go directly to Coder, never into the public Git repository. Content and
configuration fingerprints avoid no-op template versions; commit activity alone
does not change the catalog. Failed imports preserve the active template.
Repository checkout contents are never pulled, reset, or overwritten by this job.

Check last successful refresh and errors with:

```sh
kubectl -n coder get cronjob coder-catalog
kubectl -n coder get jobs -l batch.kubernetes.io/job-name
kubectl -n coder logs job/JOB_NAME
```

## Rollout and validation

`publisher/images.json` is the source of image pins. Every template follows
the repository: the publisher activates each new version on all five
templates. A new version changes no running workspace; the owner adopts it by
updating or restarting.

There is no promotion gate. From September 9 to December 1, 2026 a gate kept
`olympus-agent` and `container-forge` on their September 6 versions and left
the `-canary` twins unpublished, so no fix reached the workspace in daily use
for twelve weeks. Do not reintroduce a standing gate; test a risky change in a
throwaway template (`coder templates push`) and a throwaway workspace instead.

A private twin (`olympus-agent-canary`, `container-forge-canary`) that already
exists is refreshed in the same run. The publisher reads the twin's
administrator-set `recovery_home_pvc` from its active version and carries it
over. If that value cannot be read, the twin is not published: a version with
the default would start its workspace on a new, empty home.

Create a twin with `publish.py --canary`. For an Agent recovery test,
`--canary-home-pvc` accepts an already cloned same-namespace home PVC. The source
workspace must never be passed as the recovery PVC: use a distinct Longhorn
CSI clone, owned by the same user. This administrator-only option is empty in
normal templates. Recovery canaries use only that cloned claim, avoiding an
unused second home and its replica reservations. A Terraform `moved` block
preserves existing normal home claims when adopting this conditional resource.

Acceptance covers fresh and restored homes, offline web/backend startup,
supervised launcher crashes, dropped terminal connections, Grok ACP initialize,
update failures/locks/low disk/checksums/major migrations/rollback, deterministic
catalog imports, and no workspace changes during publication. A canary passing
startup alone is insufficient: inspect all app health, startup script errors,
restart counts, volume health, and the existing production workspace throughout
the soak. Production promotion only changes the active template version.

## Upstream references

- [Coder scripts and startup behavior](https://coder.com/docs/admin/templates/extending-templates)
- [Coder template APIs](https://coder.com/docs/reference/api/templates)
- [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness)
- [OpenHands ACP agents](https://github.com/OpenHands/OpenHands/blob/main/docs/ACP_AGENTS.md)
- [Grok CLI](https://docs.x.ai/build/cli/reference)
- [Longhorn PVC cloning](https://longhorn.io/docs/1.11.1/snapshots-and-backups/csi-volume-clone/)
