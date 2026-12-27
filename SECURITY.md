# Security Posture (Homelab)

Single-tenant internal LAN lab. Controls below are enforced in code; accepted
trade-offs are listed so agents distinguish deliberate choices from bugs.

## Enforced Controls

- **Admission guardrails** ([`clusters/exo-prime/infra/admission-policies.yaml`](clusters/exo-prime/infra/admission-policies.yaml)):
  denies `hostPID`, `hostIPC`, hostname pinning, unauthorized `hostPath` (only
  `/dev/fuse`, `/dev/kvm`, `/run/udev`), missing `ephemeral-storage` req/limits
  on build/storage pods, and compute/GPU workloads on `exo-prime`.
- **Scoped RBAC**: [`argo-rbac.yaml`](clusters/exo-prime/infra/argo-rbac.yaml),
  [`mcp-lab-rbac.yaml`](clusters/exo-prime/infra/mcp-lab-rbac.yaml) (no Secret reads).
- **Registry auth**: Zot writable (`192.168.1.248:5000`) uses htpasswd
  (`local-registry/zot-auth`) with anonymous reads ([`zot-local.yaml`](clusters/exo-prime/infra/zot-local.yaml)).
- **Image hygiene**: CI ([`.github/workflows/lint.yaml`](.github/workflows/lint.yaml))
  and [`tests/unit/test_exo_prime_invariants.py`](tests/unit/test_exo_prime_invariants.py)
  ban external floating `:latest` / `:latest-dev` tags and uncached registries.
- **Ingress TLS**: Envoy Gateway (`192.168.1.246`) terminates HTTPS for
  `argo.home.arpa`, `kubestellar.home.arpa`, and `mcp.home.arpa`.

## Accepted Homelab Trade-offs

| Trade-off | Reason / Mitigation |
|---|---|
| Privileged pods (`buildgrid-worker`, `dakota-vm-boot-test`, `run-container-tests`, `bootc-migrate-e2e`) | Required for bubblewrap, nested Podman/systemd, and KVM; bounded by `admission-policies.yaml` and `role=compute` |
| No default-deny `NetworkPolicy` in `argo` | Single-tenant lab; `buildgrid` Postgres is restricted by `database-controller-only` |
| `mcp-lan-http` NodePort `32767` | LAN-only access for `kubernetes-mcp-server` |
| `StrictHostKeyChecking=no` in ephemeral test VM SSH | Isolated test VMs destroyed after each run |
