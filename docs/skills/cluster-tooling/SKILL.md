---
name: cluster-tooling
description: >
  Gen-2 exo-prime platform, AMD Strix Halo GPU/NVMe, USB4 link, Zot v2.1.24,
  and os-update-cache non-obvious invariants.
---

# Cluster Tooling Invariants

Source of truth: [`clusters/exo-prime/butane/`](../../../clusters/exo-prime/butane/),
[`clusters/exo-prime/infra/`](../../../clusters/exo-prime/infra/), and
[`images/video-upscale/`](../../../images/video-upscale/).

## Platform (`exo-prime` / `exo-0` / `exo-1`)

- **Do not taint `exo-prime` with `control-plane:NoSchedule`:** platform pods
  lack tolerations. Compute placement is enforced by
  [`admission-policies.yaml`](../../../clusters/exo-prime/infra/admission-policies.yaml)
  (`lab.projectbluefin.io/role=compute`, `usb4-mesh=exo-pair`, `gpu-class=strix-halo`).
- **2-node hard `podAntiAffinity` requires `maxSurge: 0, maxUnavailable: 1`**
  on Deployments, or rollouts deadlock waiting for a third node.
- **Explicit KubeVirt subresource RBAC:** wildcards do not authorize
  `subresources.kubevirt.io` actions like `virtualmachines/start`; name each
  subresource explicitly.
- **KubeVirt `infra.nodePlacement` stays soft-pinned** (`preferredDuringScheduling`)
  to avoid `kured` drain deadlocks against `virt-api`/`virt-controller` PDBs.
- **`uinput` is `=m`** in Bluefin Server and not autoloaded; loaded via Butane
  `/etc/modules-load.d/uinput.conf` on compute nodes.
- **systemd cgroup v2 baseline:** ~12–20 MiB overhead before user code runs;
  keep container memory limits ≥ 32–64 MiB.
- **SELinux file labels:** use `restorecon -F` when resetting `container_file_t`
  (customizable type ignored without `-F`).
- **USB4 TSO must stay off:** forwarded pod traffic collapses ~1,550x with TSO
  on (`TCPSegmentationOffload=false` and `MTUBytes=9000` in Butane
  `10-thunderbolt.link`). Check `/proc/net/snmp` inside the *sending pod* and
  `ip route get` in the *host netns*.

## Strix Halo Hardware (`exo-0`, `exo-1`)

- **BIOS UMA carve-out must stay at `512 MiB` min.** Raising it steals system
  RAM and shrinks GTT. `strix-halo.conf` sets `amdgpu gttsize=49152` and
  `ttm pages_limit=12582912` (48 GiB GTT); leave `ttm.page_pool_size` unset.
- **GTT is non-reclaimable:** overcommitting deadlocks the node instead of
  OOM-killing. `kubectl top` misses GPU memory — read
  `/sys/class/drm/card*/device/mem_info_gtt_used`.
- **Vulkan/RADV inference & video:** ROCm container tags are absent on
  `llama.cpp`; MoE beats dense ~6–12x (memory-bandwidth bound); tensor
  parallelism over USB4 is slower than single-node; `vsncnn`/Vulkan upscalers
  must be CNNs (SPAN/Compact/ESRGAN), never transformers.
- **NVMe & XFS:** `nvme-no-apst.service` and `nvme_core default_ps_max_latency_us=0`
  prevent DRAM-less T-FORCE `QID 32` timeouts under heavy I/O. Always reference
  disks by `/dev/disk/by-id/...` (numbering shifts across boots).

## Zot v2.1.24 & `os-update-cache`

- **`content[]` filters on-demand pulls:** in
  [`zot-cache.yaml`](../../../clusters/exo-prime/infra/zot-cache.yaml), an
  omitted upstream prefix returns 404 immediately. `*` matches one path
  segment; `**` matches nested repos.
- **Never verify `zot-cache` with `skopeo inspect`:** a miss hangs pulling
  full blobs. Check `/metrics` `zot_repo_downloads_total` via `port-forward`.
- **Retention & streaming:** `@sha256:` pulls are stored untagged
  (`deleteUntagged: true` without `keepUntagged` evicts them after 24 h).
  `stream: true` is incompatible with `maxRetries`/`retryDelay`.
- **`os-update-cache` nginx:** `proxy_max_temp_file_size` must exceed the
  largest OS artifact (`8192m`, not `0`, which disables caching).
- **Reloader & Tailscale:** config reloads are automatic via Stakater Reloader
  (`reloader.stakater.com/auto: "true"`). Over Tailscale, LAN VIPs
  (`192.168.1.248/249:5000`) time out even when `kubectl` works — use
  `kubectl port-forward`.
