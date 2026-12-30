---
name: gitops-argocd
description: >
  Argo CD Application map, Server-Side Apply traps, and reconciliation timing
  on exo-prime.
---

# Argo CD & GitOps Invariants

Source of truth: [`clusters/exo-prime/apps/`](../../../clusters/exo-prime/apps/)
(`homelab-root` reconciles `kubevirt`, `node-feature-discovery`, `lab-infra`,
`lab-workflows`) and
[`cluster-tuning.yaml`](../../../clusters/exo-prime/infra/cluster-tuning.yaml).

- **Long reconcile interval:** `timeout.reconciliation` is `21600s` and
  `reposerver.*.cache.expiration` is `24h`. Pushes do not auto-sync quickly —
  run `just argocd-sync` or
  `kubectl -n argocd annotate application <app> argocd.argoproj.io/refresh=hard --overwrite`.
- **Redis TTL stickiness:** `git-refs|*` keys in `argocd-redis` keep the TTL
  active when written, even after lowering `timeout.reconciliation`.
- **SSA + dynamic ConfigMaps:** never put placeholder keys in `data:` for
  runtime-mutated ConfigMaps (`image-polling-digests`), or SSA resets them on
  sync. Omit keys or add scoped `ignoreDifferences: [/data]` with
  `RespectIgnoreDifferences=true`.
- **SSA + StatefulSet `volumeClaimTemplates`:** the API server injects
  `apiVersion`/`kind`/`status`, causing perpetual sync loops unless ignored
  via `jqPathExpressions` (already set in `lab-infra.yaml` — do not remove).
- **SSA `emptyDir` → RWO PVC rollout:** use `RollingUpdate` with
  `maxSurge: 0, maxUnavailable: 1`; switching to `Recreate` in one SSA apply
  fails validation because the old `rollingUpdate` block stays merged.
- **`automountServiceAccountToken: false`:** breaks init containers that call
  the Kubernetes API (e.g. `argocd-redis` `secret-init`).
- **Compare `REVISION` before force-syncing:** check all lab Applications
  tracking `projectbluefin/lab` to distinguish a single-app stall from a repo
  server outage.
- **Verify live templates before submitting workflows:**
  `kubectl -n argo get workflowtemplate <name>`.
