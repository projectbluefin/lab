---
name: cluster-tooling
description: "Cluster management tools for the lab: kubectl, k3s, zot, and external-secrets. Use when managing cluster state, installing cluster add-ons, or configuring the OCI registry."
metadata:
  type: reference
  context7-sources:
    - /helm/helm
    - /k3s-io/k3s
    - /project-zot/zot
    - /external-secrets/external-secrets
    - /apache/buildstream
    - /kubernetes/website
---

# Cluster Tooling — lab

## When to Use

- Managing cluster state, infra add-ons, registry/cache services, or k8s ops runbooks.
- Debugging BuildStream cache behavior for Dakota/BST workflow lanes.

## When NOT to Use

- Argo WorkflowTemplate authoring details → [`argo-workflows/SKILL.md`](../argo-workflows/SKILL.md).
- KubeVirt VM provisioning → [`kubevirt-vms/SKILL.md`](../kubevirt-vms/SKILL.md).

## Core Process

1. Resolve tool/library docs in Context7 first (kubectl/k3s/BuildStream as needed).
2. Prefer `just` recipes, then `kubectl`/`argo` and other API-driven operations.
   Host-level work is private maintainer maintenance; never use workstation SSH
   to `ghost` or `exo-0` from the public agent path.
3. For BST lanes, the client config is `manifests/buildstream-remote-cache-config.yaml`
   (see [buildstream.md](buildstream.md) "BuildStream config"):
   - never configure external cache credentials/keys in cluster workflows
   - artifacts keep `override-project-caches: false` so the projects' own upstream caches (Freedesktop SDK, GNOME OS) stay read-only fallbacks and bootstrap toolchains are never rebuilt; lab writes go to the `bb-remote-asset` index (`grpc://bb-remote-asset.buildbarn.svc.cluster.local:8984`, `type: index`) plus the frontend CAS (`grpc://frontend.buildbarn.svc.cluster.local:8980`, `type: storage`), both `push: true`.
   - source caches use `override-project-caches: true`: the upstream caches read-only, then the same lab index and frontend storage, `push: true`, kept last (BuildStream's per-source pull lets a later index miss overwrite an earlier hit). bb-remote-asset must keep its `error` fetcher (NOT_FOUND on a miss); any other miss status fails BuildStream's source fetch.
   - build the pinned upstream sources unmodified; never patch elements, junctions, or patch queues to work around the execution sandbox. A sandbox-only failure is a BuildGrid runner bug to fix in the grid.
   - BuildStream concurrency targets the BuildGrid queue: `scheduler.builders: 12`
     element actions, each fanning out into recc compile actions, with
     `max-jobs: 32`. Keep `bst-build` lanes × `builders` below one node's
     `CONCURRENT_JOBS` (32) or element actions occupy every slot and starve
     their own compiles. Adding a node adds a worker with no config change. Do
     not serialize a healthy distributed build or call cache traffic
     distributed execution.
4. Validate workflow YAML with `just lint` before push.
5. Confirm live behavior from workflow logs/config output, not assumptions.
6. Never use a root filesystem for persistent workload data or a `hostPath` build
   cache. `manifests/local-path-config.yaml` is the GitOps source for explicit
   node-to-data-mount mappings. It intentionally has no default mapping, so
   PVC provisioning fails on an unconfigured node instead of falling back to
   that node's root disk.

## AMD GPU topology

Both lab nodes are 64 GB Framework Desktop (Strix Halo / Ryzen AI Max+ 395)
machines with an AMD Radeon 8060S iGPU (gfx1151, RDNA 3.5). Each advertises
`amd.com/gpu: 1`.

The `amdgpu-device-plugin` DaemonSet selects nodes via the Node Feature
Discovery label `feature.node.kubernetes.io/pci-0380_1002.present` (AMD display
controller). Do **not** reintroduce the old hand-applied
`lab.projectbluefin.io/amd-gpu` label — it was only ever set on `exo-0`, which
left ghost's GPU unusable for months.

### GPU memory: two ceilings, only one of which you should touch

| Control | Where | Correct value |
|---|---|---|
| BIOS UMA carve-out (`mem_info_vram_total`) | Framework firmware | **minimum (512 MiB)** |
| GTT (`mem_info_gtt_total`) | `ttm.pages_limit` karg | 48 GiB (`12582912` pages) |

`manifests/amdgpu-kargs.yaml` sets the kargs via `rpm-ostree` and annotates each
node `lab.projectbluefin.io/amdgpu-kargs=applied|pending-reboot`. Kargs take
effect only on reboot.

**Do not raise the BIOS carve-out.** It was measured on 2026-08-06 and is a hard
steal from system RAM, not a reallocation — and because GTT is sized from what
remains, raising it makes GPU memory *worse*:

| BIOS UMA | VRAM | MemTotal | GTT |
|---|---|---|---|
| 512 MiB (correct) | 512 MiB | 62.1 GiB | 31.0 GiB → **48 GiB with kargs** |
| 48 GiB (tested, reverted) | 48.0 GiB | **15.4 GiB** | **7.9 GiB** |

At 48 GiB carve-out, Kubernetes saw the node as a 15 GiB machine — too small for
the BuildGrid workers, KubeVirt VMs, and KubeStellar control-plane pods it
carries. Minimum carve-out plus a raised `ttm.pages_limit` yields 48 GiB of
GPU-addressable memory *and* keeps all 62 GiB of system RAM.

Note `ttm.page_pool_size` is deliberately unset: it pre-allocates and
permanently removes memory from the OS.

### Verify

```bash
kubectl get nodes -o custom-columns=NAME:.metadata.name,GPU:.status.allocatable.amd\\.com/gpu,KARGS:.metadata.annotations.lab\\.projectbluefin\\.io/amdgpu-kargs
```

## llm-d pause

The llm-d model Deployments stay at `replicas: 1` in git so each
`WaitForFirstConsumer` PVC binds on first sync; `testing-lab-infra` ignores
their `/spec/replicas`. Pause and resume them at runtime with
`just contribute-off` / `just contribute-on` (see
[hive-contribute](../hive-contribute/SKILL.md)); a scaled-to-zero Deployment
is the expected stopped state, not a failure.

## Zot notes

**Zot on-demand sync pulls blobs on tag reads.** Any `skopeo inspect` or pull
of a *tag* through the cache (`192.168.1.102:30501/...`) copies the manifest
AND all blobs from upstream when the digest changed — a digest poll through
zot costs a full multi-GB image, not kilobytes. Digest pollers/watchers must
inspect the upstream registry directly (`skopeo inspect docker://ghcr.io/...`
with `--creds "_token:${GITHUB_TOKEN}"` for ghcr); see
`argo/workflow-templates/image-poller.yaml`.

- Stage Zot authentication separately from activation when anonymous writers
  already exist: commit the htpasswd/Secret contract and auth-ready config,
  migrate every writer, then switch the mounted config and make Secrets required
  in one GitOps rollout. Bump
  each workload's `lab.projectbluefin.io/config-version` annotation when either
  ConfigMap changes because Zot reads the subPath-mounted config only at startup.

## Deep-dive topics

- [BuildStream distributed builds and Buildbarn](buildstream.md)
- [Node storage maintenance and migration](storage.md)
- [Node recovery without SSH](node-recovery.md)
- [Changing Zot sync prefixes safely](zot-sync.md)

## Mandatory first step

Before any kubectl or k3s operation, look up the current API via Context7:

```
resolve-library-id "/k3s-io/k3s" → get-library-docs
```

Do not guess flags or chart schema.

## Tool roles

| Tool | Role |
|------|------|
| `k3s` | Lightweight Kubernetes — cluster runtime |
| `kubectl` | Direct cluster inspection and apply |
| `zot` | OCI registry for test artifacts |
| `external-secrets` | Pulls secrets from vault into k8s Secrets |

## Common Rationalizations

- "Ghost has 64 GiB, so the build pod will fit."  
  Admission counts memory *requests*, not free memory. Orphaned test VMs and
  completed Jobs hold their requests until deleted and can leave no room for
  the coordinator or the BuildGrid workers.

- "I will just retry the workflow again."  
  Retries do not change the resource envelope. Fix the requests, limits, and
  concurrency budget, then retry; do not pin the pod to a preferred node.

- "Two variants should build in parallel to save time."  
  They already do: a Dakota pipeline runs its variants in parallel, one
  coordinator per node (required pod anti-affinity), so `variants=all` runs in
  two waves by design. The coordinators only orchestrate while BuildGrid
  executes; lane sizing assumes one coordinator per node per pipeline. Do not
  add more coordinators per node.

- "Raise the semaphore until the grid is busy."
  The `bst-build` semaphore (`"2"` in `manifests/workflow-semaphores.yaml`)
  is capped by grid and namespace capacity, not by idle CPU: each lane can run
  two coordinators at 20.5 CPU of limits against the 128-CPU `argo-quota`,
  each lane can hold ~1860 in-flight Execute RPCs against the controller's
  `maximum-concurrent-rpcs` (6000), and lanes × `builders` must stay below one
  node's 32 slots. Recheck all three before raising it.

- "It only touches cache config, no lint needed."  
  Run `just lint` for every workflow YAML change.

## Red Flags

- `argo get` shows `pod deleted` for a BST build step.
- `kubectl get events --field-selector reason=Preempted` shows BST pods
  displaced by VM pods on `ghost`.
- Builds repeatedly fail fast (seconds to a few minutes) without a build error
  in the container logs.
- A Zot sync-prefix change is called verified because `skopeo inspect` timed
  out, or because ArgoCD reports `Synced`, without any
  `zot_repo_downloads_total` evidence.
- A pull failure against the Zot NodePort is reported as a cluster outage
  without first checking whether the workstation is on Tailscale.
- A BuildStream config sets artifact `override-project-caches: true`, or
  marks an upstream cache (`gbm.gnome.org:11003`, `cache.freedesktop-sdk.io:11001`)
  `push: true`.

## Verification

- [ ] `just lint` passes after any WorkflowTemplate change.
- [ ] ArgoCD reports `Synced` for `testing-lab` after the push.
- [ ] The submitted build pod is scheduler-admitted without a node selector:
      `kubectl get pod -n argo <pod> -o jsonpath='{.spec.nodeName}'` returns
      a Ready node with adequate allocatable resources.
- [ ] `kubectl get configmap -n argo workflow-semaphores` shows
      `bst-build: "2"`.
- [ ] No `Preempted` events appear for the build pod after 10 minutes.
- [ ] The build progresses past source fetches into artifact pulls/builds.
- [ ] Workflow reaches `Succeeded`, or if it fails, the failure is a real build
      error (not `pod deleted`).
- [ ] Authenticated Zot rollouts preserve anonymous pulls, reject anonymous
      writes, and admit the configured writer.
- [ ] After a Zot sync-prefix change, the live DaemonSet shows the new
      `lab.projectbluefin.io/config-version`, and every repository in the
      pre-change `zot_repo_downloads_total` inventory still reports a non-zero
      counter with no error series present.

## GPU inference on Strix Halo (`exo-0`)

`exo-0` is a **64 GB** Framework Desktop (62.1 GiB allocatable), not the 128 GB
box every published Strix Halo guide assumes. Scale all community advice down.

- **Use Vulkan, not ROCm.** On `gfx1151` the Vulkan/RADV backend is the reliable
  llama.cpp path; ROCm is not required for inference. `ghcr.io/ggml-org/llama.cpp`
  publishes **no ROCm tags at all** — only `vulkan`, `cuda`, `musa`, `intel`.
- **Vision models on Vulkan must be CNNs.** The vs-mlrt `vsncnn` backend converts
  ONNX through ncnn, whose converter covers only a **subset** of operators.
  Swin-style attention is outside it: `SwinIR-M x2` fails with `Unsupported slice
  step`, `Cast not supported yet`, `Unknown data type 0`. That rules out the whole
  transformer family — SwinIR, SCUNet, DAT, HAT, RGT, DRCT, ATD, OmniSR, waifu2x
  `swin_unet_*`. Filter candidates to SPAN / Compact (SRVGGNet) / ESRGAN (RRDB)
  **before** downloading weights; the SwinIR archive alone is 1.1 GB. This is a
  backend property, not a per-model bug.
- **The 48 GiB GTT ceiling is not a budget.** GTT is system RAM shared with
  BuildBarn, KubeVirt and KubeStellar. amdgpu GTT pins pages the OOM-killer
  cannot reclaim, so overcommitting deadlocks the node rather than evicting a pod.
- **`kubectl top` cannot measure GPU memory here.** Measured: `top node` reported
  8% while 26.5 GiB was resident in GTT. Read
  `/sys/class/drm/card*/device/mem_info_gtt_used` instead.
- **MoE beats dense ~6-12x.** The node is bandwidth-bound (~85 GB/s
  host-to-device), so *active* parameters set decode speed. A 30B-A3B MoE
  measured 70-74 tok/s at Q6_K; a dense 32B manages ~11 tok/s.
- **Tensor parallelism over the USB4 link is dead.** ~128 collectives/token x
  70-100 us = 9-13 ms/token of stall. Independently measured elsewhere as ~15%
  *slower* than single-node. The link helps load time, not decode.
- **`-fa on` and no-mmap (`--load-mode none`) are mandatory** on Strix Halo.
- **`amdgpu.lockup_timeout=20000`** prevents a spurious "device lost" GPU reset
  that kills long generations; the ~10s default is a desktop tuning. Needs a
  reboot — check the `lab.projectbluefin.io/amdgpu-kargs` node annotation.
- Never raise the BIOS UMA carve-out above its 512 MiB minimum; it steals system
  RAM and *shrinks* GTT.

Cluster-specific traps that cost real time:

- **Digest-pinned images require `keepUntagged` on Zot retention.** Zot v2.1.24
  stores `@sha256:...` pulls untagged; `deleteUntagged: true` without
  `keepUntagged` evicts them after 24h and forces daily WAN re-downloads.
  `clusters/exo-prime/infra/zot-cache.yaml` configures `keepUntagged` alongside
  `keepTags`, streaming sync (`stream: true`, `maxConcurrentStreams: 32`,
  `http.writeTimeout: "30m"` — incompatible with `maxRetries`/`retryDelay`), and
  `manifestCheckInterval: "1h"` / `manifestCheckTimeout: "10s"` so only the
  requested `linux/amd64` layers are downloaded and cached tags are not
  re-checked on every pull. Keep `distSpecVersion: "1.1.1"` to match v2.1.24.
- **`os-update-cache` `proxy_max_temp_file_size` must exceed the largest OS artifact.**
  Set `8192m` (not `2048m`, which silently bypasses caching for >2 GiB images,
  and not `0`, which disables temp-file buffering and breaks caching).
- **Single Envoy layer:** `cilium-envoy` is disabled (`enable-l7-proxy: "false"`,
  `external-envoy-proxy: "false"` in `clusters/exo-prime/infra/cluster-tuning.yaml`);
  `envoy-gateway-system` is the sole Envoy proxy while `nodelocaldns` LRP remains active.
- **Automatic config reloads:** Lab ConfigMap-backed Deployments/StatefulSets
  carry `reloader.stakater.com/auto: "true"` so Reloader rolls them automatically
  on ConfigMap changes without manual `config-version` bumps.
- **Model Deployment replicas are runtime state.** Keep `replicas: 1` in git;
  `replicas: 0` with an unbound `WaitForFirstConsumer` PVC deadlocks ArgoCD's
  sync. Toggle with `just contribute-on/off` (see "llm-d pause").
- **TSO on `thunderbolt0` destroys cross-node pod traffic — turn it off.**
  Measured 2026-08-21: pod->pod `10.42.x` throughput was **244 KB/s** with TSO
  on and **379 MB/s** with it off, a ~1,550x collapse from a **15% TCP
  retransmit rate** (`RetransSegs 30525 / OutSegs 201734`). The link carried
  90.4 MB to deliver a 33.5 MB payload. **Only forwarded traffic is affected** —
  host-locally-generated traffic over the same link always did 1.10 GB/s, which
  is why raw link tests look healthy and hide the bug entirely. flannel runs
  `host-gw` here, so every cross-node pod flow is forwarded and hits this path.
  `gso` and `gro` were measured individually and are innocent; leave them on.
  Reconciled every 15 s by the `usb4-link-monitor` DaemonSet, because `ethtool`
  state is not persisted by NetworkManager and resets on reboot.
- **Read TCP stats in the *sending pod*, not on the host.** `/proc/net/snmp` is
  per-netns, so a host-side read shows a healthy stack while the pod is
  retransmitting 15% of its segments. Pair it with per-interface byte counters
  read on the **receiving** side to spot amplification.
- **`ip route get <peer-pod-ip>` must run in the host netns** (a
  `hostNetwork: true` pod). Inside a pod it always answers
  `via <cni0 gateway> dev eth0`, because interface selection happens on the
  host — so the in-pod check "confirms" USB4 while proving nothing.

## Gen-2 `exo-prime` (`projectbluefin/server` + kubeadm + Cilium) traps

- **Do not taint `exo-prime` with `node-role.kubernetes.io/control-plane:NoSchedule`.**
  Most platform pods (`argocd`, `buildgrid`, `zot`, `cdi`, `cert-manager`, `envoy`,
  `flightctl`, `kubestellar-console`, `mcp`) lack control-plane tolerations. Pin
  compute/VM/QA templates with `nodeSelector: lab.projectbluefin.io/role: compute`
  and enforce placement with `ValidatingAdmissionPolicy`.
- **Two-node hard `podAntiAffinity` requires `maxSurge: 0, maxUnavailable: 1`.**
  With 2 replicas on 2 compute nodes (`buildbarn/frontend`, `buildgrid/cas`),
  Kubernetes' default `RollingUpdate` (`maxSurge: 1`) deadlocks trying to schedule
  a 3rd surge pod.
- **Explicit `subresources.kubevirt.io` names in RBAC.** Wildcard
  `"virtualmachines/*"` does not authorize `virtualmachines/start`; list
  `virtualmachines/start`, `stop`, `restart`, `virtualmachineinstances/console`,
  and `portforward` explicitly.
- **Load `uinput` on compute nodes for nested Wayland QA.** `projectbluefin/server`
  builds `CONFIG_INPUT_UINPUT=m` without autoloading it, so `dogtail`/uinput key
  combos fail with `Errno 19: No such device` until `/etc/modules-load.d/uinput.conf`
  loads `uinput`.
- **MetalLB VIPs:** use `metadata.annotations["metallb.io/loadBalancerIPs"]` instead
  of deprecated `spec.loadBalancerIP`.
- **`systemd-pcrlock` PCR 1 drift triggers `kured` reboot loops.** If firmware
  config changes after install, `systemd-pcrlock-make-policy.service` fails
  `systemd-boot-check-no-failures.service`, so `bluefin-boot-deadline` touches
  `/run/reboot-required` 15m after boot and flags `kured`. On unencrypted nodes
  (confirm no `/etc/crypttab` / LUKS binding first), rebuild with
  `/usr/lib/systemd/systemd-pcrlock remove-policy && /usr/lib/systemd/systemd-pcrlock make-policy --location=770`,
  restart `systemd-pcrlock-make-policy.service` and
  `systemd-boot-check-no-failures.service`, start `boot-complete.target`, and
  remove `/run/reboot-required`.
- **Soft-pin KubeVirt `infra.nodePlacement` and bound `kured` drains.** On a
  single control-plane cluster, hard `infra.nodePlacement.nodeSelector` deadlocks
  `kured` drains against `virt-api-pdb` / `virt-controller-pdb` (`minAvailable: 1`).
  Use `preferredDuringSchedulingIgnoredDuringExecution` for `infra.nodePlacement`
  (leaving `workloads` pinned to `compute`) and set `--drain-timeout` +
  `--lock-ttl` on `kube-system/ds/kured`.

## Key references

- Cluster topology: `/AGENTS.md`
- Bootstrap procedure: `/docs/ops/bootstrap.md`
- Recovery: [node-recovery.md](node-recovery.md)
