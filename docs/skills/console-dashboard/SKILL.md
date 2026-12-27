---
name: console-dashboard
description: >
  KubeStellar Console auth/exposure policy, GitOps vs imperative boundary, and
  runtime quirks on exo-prime.
---

# KubeStellar Console Invariants

`exo-prime.bu` sets `HOMELAB_KUBESTELLAR_FULL=no`: KubeFlex/WDS/ITS are
unused and scaled to 0. Only **KubeStellar Console** runs (`kubestellar-console`
ns, exposed via Envoy Gateway at `https://kubestellar.home.arpa`). Lab RBAC
lives in [`clusters/exo-prime/infra/argo-rbac.yaml`](../../../clusters/exo-prime/infra/argo-rbac.yaml)
(`kubestellar-console-lab-surfaces`).

- **No external dev-mode exposure:** dev mode grants anonymous cluster-admin.
  Port-forward only unless GitHub OAuth (`allowedGitHubLogins` /
  `adminGitHubLogins`) is configured.
- **GitOps vs imperative boundary:** declarative config stays in Git; only
  runtime operations (start/stop VMs, submit workflows, logs/exec) are
  imperative through the Console SA.
- **Native in-cluster SA:** leave `kubeconfig.content` and `existingSecret`
  unset so `/health` reports `in_cluster=true`.
- **Storage & self-update:** keep `persistence.accessModes: [ReadWriteOnce]`
  with `Recreate` strategy, `backup.enabled: false` (chart hardcodes RWX), and
  `selfUpgrade.enabled: false`.
- **JWT `/login` loop:** after JWT secret regeneration, clear `localStorage`
  keys and `kc_auth`/`kc_ux_ctx` cookies manually (logout fails before clearing
  stale CSRF cookies).
- **Dependencies:** CPU/memory views require `metrics-server`; hardware
  inventory requires NFD `feature.node.kubernetes.io/*` labels.
