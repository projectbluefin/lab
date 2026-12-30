# Agent Cheatsheet

CLI hierarchy: `just` → `argo` / `kubectl`. MCP is optional. **No workstation
SSH** to `exo-prime`, `exo-0`, or `exo-1`.

## Command Selector

| Task | Command |
|---|---|
| Dakota BST build | `just run-bst-build [ref=testing] [repo=…] [variants=all\|default] [commit_sha=…]` |
| Bluefin Server BST build | `just run-bluefin-server-build [ref=main]` |
| Force Dakota commit poll | `just force-dakota-poll` |
| Dakota QA (container-only) | `just run-dakota-qa [branch=main] [variant=dakota]` |
| Dakota bash smoke check | `just run-dakota-container-qa [image-tag=testing] [variant=dakota]` |
| Dakota plain-root VM boot | `just run-dakota-vm-boot [image="192.168.1.248:5000/dakota:testing"]` |
| Promote Zot candidate | `just run-zot-promotion <lane> <repository> candidate-<sha> sha256:<digest>` |
| List / tail workflows | `just list-workflows` · `just logs` |
| List VMs / CronWorkflows | `just list-vms` · `argo cron list -n argo` |
| Argo CD status / sync | `just argocd-status` · `just argocd-sync` |
| Validate repo | `just lint` · `just check-python` |

## Argo CD Immediate Sync

`timeout.reconciliation` is `21600s` with a `24h` repo cache, so pushes do not
sync within minutes. After pushing to `main`:

```bash
just argocd-sync
# or without argocd CLI:
kubectl -n argocd annotate application lab-workflows argocd.argoproj.io/refresh=hard --overwrite
kubectl -n argo get workflowtemplate <name>   # confirm live before submitting
```

Workflows snapshot templates at submit time — submit a new run after sync.

## Quick Triage

- **BST/RE failure:** never fall back to local/Ethernet/cache-only; check [`buildstream.md`](../skills/cluster-tooling/buildstream.md).
- **Workflow `Pending`:** `kubectl top nodes && kubectl get pods -A --field-selector=status.phase=Pending`.
- **Stuck `Terminating` VM:** `kubectl delete pod -n argo -l kubevirt.io/vm=<name>`.
- **OOM / wedged kubelet / orphan local-path PV:** [`RUNBOOK.md`](../ops/RUNBOOK.md).
- **Template parameters & CronWorkflows:** [`workflow-reference.md`](workflow-reference.md).

## Steady-State Self-Check

```bash
kubectl get nodes
kubectl get applications -n argocd
argo cron list -n argo
just list-vms          # empty when no VM workflow runs
just list-workflows
```
