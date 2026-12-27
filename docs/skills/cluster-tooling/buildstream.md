---
name: buildstream
description: >
  Non-obvious BuildStream, BuildGrid, Buildbarn, bb-storage, and USB4
  remote-execution invariants.
---

# BuildStream / BuildGrid / Buildbarn Invariants

Source of truth:
[`buildgrid.yaml`](../../../clusters/exo-prime/infra/buildgrid.yaml),
[`buildbarn.yaml`](../../../clusters/exo-prime/infra/buildbarn.yaml),
[`buildstream-remote-cache-config.yaml`](../../../clusters/exo-prime/infra/buildstream-remote-cache-config.yaml),
[`workflow-semaphores.yaml`](../../../clusters/exo-prime/infra/workflow-semaphores.yaml),
[`usb4-link-monitor.yaml`](../../../clusters/exo-prime/infra/usb4-link-monitor.yaml),
[`images/bb-storage/`](../../../images/bb-storage/), and
[`bst-admission-gate.yaml`](../../../clusters/exo-prime/workflow-templates/bst-admission-gate.yaml).

Sizing math (`builders`, `max-jobs`, `maximum-concurrent-rpcs`, `bst-build`
lanes) is commented directly in `workflow-semaphores.yaml`.

## Hard Execution & Storage Invariants

- **Mandatory USB4 RE gate (`exo-0`<->`exo-1`):** `usb4-link-monitor` is
  unprivileged, patches `lab.projectbluefin.io/usb4-link=up|down` on
  transitions, and renews `Lease/usb4-link-<node>` in `kube-system` every 30 s.
  `bst-admission-gate` enforces ≤ 90 s freshness, `usb4-link=up`, Ready
  workers, and a Ready controller. No local, Ethernet, or cache-only fallback.
- **Why `controller` and `bots` are separate Deployments:** sharing one RPC
  pool lets `recc` fan-outs hit `maximum-concurrent-rpcs` (6000) and starve
  `UpdateBotSession`, crashing workers mid-action.
- **Why `buildgrid/cas` sits in front of Buildbarn:** `buildbox-run-bubblewrap`
  calls REAPI `GetTree` to resolve `recc` `chrootRootDigest`; Buildbarn's
  frontend does not implement `GetTree`.
- **Why Buildbarn AC uses `actionResultExpiring`:** BuildStream element
  actions use `DIRECTORY_ONLY` (no `tree_digest`), which `completenessChecking`
  rejects as malformed and forces every element to re-execute.
- **Why `bb-storage` runs [`pread-large-reads.patch`](../../../images/bb-storage/pread-large-reads.patch):**
  Linux's `mmap_miss` heuristic disables read-around on the 420 GiB `blocks`
  file (~68–100 MB/s cold reads). Routing multi-page `ReadAt()` calls through
  `unix.Pread()` avoids 4 KiB page-fault throttling (~3.3 GB/s).
- **Benign controller log noise:** `Unable to get action input size` /
  `RESOURCE_EXHAUSTED (>4MiB)` is a non-fatal post-queue metrics walk.
- **No `recc` on kernel builds:** no measured wall-time gain over one `-j32`
  action, and high risk of RPC / `pids.max` exhaustion.
- **Mirroring BuildGrid images to Zot:** use `skopeo copy --format oci` (Zot
  rejects docker v2s2 with `--preserve-digests`).
- **Shards are not replicas:** Buildbarn `storage-0` and `storage-1` each own
  half the keyspace. Recover cache loss with `bst-cache-warm`.
- **Deploy-window safety:** restarting BuildGrid/Buildbarn/Zot kills active
  builds and wipes worker casd caches. Check
  `kubectl -n argo get wf -l workflows.argoproj.io/phase=Running` (build
  pipelines do not carry `bluefin.io/bst-workload`; only pollers do).

## Proving Remote Execution & Debugging Failures

Unmodified commits can hit `cache.projectbluefin.io` with 0 remote actions —
prove real execution by checking `jobs` rows with `worker_name` set:

```bash
kubectl -n buildgrid exec deploy/controller -- psql "$DB_URL" -c \
  "SELECT name, stage, status_code, worker_name, queued_timestamp FROM jobs ORDER BY queued_timestamp DESC LIMIT 20;"
```

To inspect full stdout/stderr of a failed remote action, read `jobs.result`
(serialized REAPI `ExecuteResponse` proto) and fetch its
`stdout_digest`/`stderr_digest` blobs from `frontend.buildbarn:8980`.

Cached failed element builds exit `3` via `bst-build.sh` so Argo skips its
`retryStrategy` — fix the input/element rather than resubmitting blindly.
