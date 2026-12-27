# Lab Runbook

Topology, endpoints, code-as-truth map, and durable operational procedures
for Gen-2 `exo-prime`. For commands see
[`agent-cheatsheet.md`](../reference/agent-cheatsheet.md).

## Topology & Endpoints

| Node | Role / Labels | LAN IP | USB4 | Pod CIDR |
|---|---|---|---|---|
| `exo-prime` | `role=control-plane` | `192.168.1.104` | `10.99.0.5/30` ↔ `exo-0` | `10.244.0.0/24` |
| `exo-0` | `role=compute`, `usb4-mesh=exo-pair`, `gpu-class=strix-halo` | `192.168.1.103` | `10.99.0.1/30` ↔ `exo-1`, `10.99.0.6/30` ↔ `exo-prime` | `10.244.1.0/24` |
| `exo-1` | `role=compute`, `usb4-mesh=exo-pair`, `gpu-class=strix-halo` | `192.168.1.102` | `10.99.0.2/30` ↔ `exo-0` (2-hop to `exo-prime`) | `10.244.2.0/24` |

| Service | Address | Notes |
|---|---|---|
| Envoy Gateway (`homelab`) | `192.168.1.246` (80/443) | `argo.home.arpa`, `kubestellar.home.arpa`, `mcp.home.arpa` |
| Zot writable (`local-registry/registry`) | `192.168.1.248:5000` (NP `30674`, USB4 `10.99.0.5:30674`) | htpasswd write (`zot-auth`), anonymous pull |
| Zot cache (`local-registry/zot-cache`) | `192.168.1.249:5000` (NP `30434`, USB4 `10.99.0.5:30434`) | Pull-through cache for 8 upstreams |
| `llm-d-exo-0` / `llm-d-exo-1` | NodePort `30800` / `30801` | OpenAI-compatible `/v1` (`ornith`) |
| `os-update-cache` | NodePort `30880` (USB4 `10.99.0.5:30880`) | `systemd-sysupdate` nginx cache |
| `mcp-lan-http` | NodePort `32767` | LAN HTTP for `kubernetes-mcp-server` |

USB4 links run MTU 9000 (`cilium-usb4-mtu.yaml` + `10-thunderbolt.link`), TSO
off, DNS pinned to table `main` pref `5208`, and USB4 routes in table `40`
pref `5209`. NodeLocal DNSCache intercepts `kube-dns:53` via
`CiliumLocalRedirectPolicy`. No node carries a `control-plane:NoSchedule` taint.

## Code Map

| Area | Path |
|---|---|
| Argo CD Applications | [`clusters/exo-prime/apps/`](../../clusters/exo-prime/apps/) |
| Node OS / storage / USB4 / containerd mirrors | [`clusters/exo-prime/butane/`](../../clusters/exo-prime/butane/) |
| Infra, RBAC, policies, CronWorkflows, semaphores | [`clusters/exo-prime/infra/`](../../clusters/exo-prime/infra/) |
| WorkflowTemplates (17) | [`clusters/exo-prime/workflow-templates/`](../../clusters/exo-prime/workflow-templates/) |
| Custom images (`bb-storage`, `video-upscale`) | [`images/`](../../images/) |
| Helper scripts (USB installer, backup, variant gate) | [`scripts/`](../../scripts/) |
| Operator recipes | [`Justfile`](../../Justfile) |

## Durable Procedures

### Orphaned `local-path` PV directories

Each node binds `/var/mnt/data/local-path` to `/var/lib/local-path-provisioner`.
A `pvc-<uid>_<ns>_<claim>` directory whose PV object is gone is never
reclaimed. Diff the base dir against live PV paths and confirm no mount or open
fd before deleting via a node debug pod:

```bash
kubectl get pv -o jsonpath='{range .items[*]}{.spec.local.path}{"\n"}{end}' | sort > pv-paths
# inside node debug pod (chroot /host):
ls -d /var/mnt/data/local-path/* | sort > dirs
comm -23 dirs pv-paths
grep -l <uid> /proc/[0-9]*/mountinfo; ls -l /proc/[0-9]*/fd | grep <uid>
```

### Wedged-kubelet API-only triage

1. Fresh `Lease` + stale `NodeCondition.lastHeartbeatTime` = kubelet sync loop wedged.
2. Check `kubectl get --raw /api/v1/nodes/<node>/proxy/pods` — returning 0 confirms pods are dead before using `--force --grace-period=0`.
3. Patch `Released` `local-path` PVs to `Retain` while the node is down so provisioner helper pods do not churn. Never delete the PV object while the node is down.

### Stuck `Terminating` KubeVirt VM

Delete its launcher pod and let reconciliation finish:

```bash
kubectl delete pod -n argo -l kubevirt.io/vm=<vm-name>
```

### OOM & cgroup page-cache diagnosis

- Short-lived OOM events expire quickly. Read `lastState.terminated`, then
  kernel records via a node debug pod:
  `chroot /host journalctl -k --since -12h | grep 'Memory cgroup out of memory'`.
  Size limits from cgroup `memory.peak`, not `kubectl top`.
- For Buildbarn/Zot serving slower than disk while pinned at the memory limit
  (no OOM): check cgroup `memory.events` for climbing `max` and `sock_throttled`
  with `file` near limit in `memory.stat`. Raise the memory limit.
- BuildGrid CAS front growing far past its LRU size: glibc raises its mmap
  threshold to 32 MiB after the first large free; keep `MALLOC_MMAP_THRESHOLD_`
  set so multi-MiB blobs return to the OS on `free()`.

### `systemd-pcrlock` PCR 1 drift after firmware changes

Firmware changes alter PCR 1 and can cause `bluefin-boot-deadline` → `kured`
reboot loops. On **unencrypted** nodes only, rebuild the pcrlock policy for
the new firmware state before clearing the reboot trigger.
