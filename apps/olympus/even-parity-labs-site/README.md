# Even Parity Labs site

The Even Parity Labs website at `evenparitylabs.com`. Initial release: site commit
`b98c3a7`, image
`sha256:41be390dd7017b3426bd15aad9f24bbc1b5e563a481108d146c79cd63ee40196`.
Source: private `Even-Parity-Labs/Website` (Next.js static export). Image:
`ghcr.io/even-parity-labs/website`, built and smoke-tested by that repo's `Image`
workflow on every push to `main`. The workflow prints the published digest; pin it
in `resources.yaml` through a PR here. There is no automatic pin update yet.

The image holds only the public site, so it is pulled without credentials: the GHCR
package must be **public** (GitHub → Even-Parity-Labs → Packages → website → Package
settings → Change visibility). While it is private, pods sit in `ImagePullBackOff` and
this Kustomization reports not Ready; nothing else is affected. The alternative is a
namespace-scoped SOPS `registry.secret.yaml` with its own `read:packages` token, as the
other apps use.

## Deployment shape

- Two interchangeable replicas of unprivileged nginx (UID 101) serving static files,
  spread across nodes. Restricted pod security, read-only root, writable `/tmp`
  `emptyDir` only, no service-account token, no service links.
- No state, no PVC, no Secret.
- `even-parity-labs-site` ClusterIP, port 80 → 8080. `/healthz` answers `ok` for probes.
- NetworkPolicy: ingress only from `authentik/cloudflared` on 8080; no egress at all.
- Independent Flux Kustomization `even-parity-labs-site`
  (`clusters/olympus/even-parity-labs-site.yaml`) owns this directory, so a failed
  rollout here cannot hold the aggregate `apps` Kustomization unhealthy. Do not also
  add it to `apps/olympus/kustomization.yaml`.

## Public access

Remotely managed tunnel `olympus-access` (`3fb7dbb0-08b5-4003-895c-1c2c0ea858ca`):
`evenparitylabs.com`, `www.evenparitylabs.com`, `evenparitylab.com` and
`www.evenparitylab.com` →
`http://even-parity-labs-site.even-parity-labs-site.svc.cluster.local:80`, placed
before the catch-all. Proxied CNAMEs for each apex and `www` point at
`3fb7dbb0-08b5-4003-895c-1c2c0ea858ca.cfargotunnel.com`. nginx redirects `www` and both
`evenparitylab.com` names to `https://evenparitylabs.com`. The site has no login and
serves only public pages, so it is not behind Authentik.

## Verification and rollback

```powershell
kubectl kustomize apps/olympus/even-parity-labs-site
git diff --check
flux reconcile kustomization even-parity-labs-site --with-source
kubectl -n even-parity-labs-site rollout status deployment/even-parity-labs-site --timeout=5m
kubectl -n even-parity-labs-site get pods,svc
curl -sI https://evenparitylabs.com/
```

Roll back by reverting the image pin in Git and reconciling Flux. Nothing here holds
data, so a rollback never needs a restore.
