# Lab Copilot Instructions

See [`../AGENTS.md`](../AGENTS.md) for policy/architecture and
[`../docs/reference/agent-cheatsheet.md`](../docs/reference/agent-cheatsheet.md)
for commands.

- Use `just` recipes first; do not duplicate command tables here.
- No workstation SSH to `exo-prime`, `exo-0`, or `exo-1`.
- KubeStellar Console is the sole private cluster-admin UI (no Grafana or parallel dashboards).
- No `kubectl apply` on `clusters/exo-prime/` — push to `main` and let Argo CD reconcile.
- Verify the live synced `WorkflowTemplate` via `kubectl -n argo get workflowtemplate <name>` before submitting (`timeout.reconciliation` is `3600s`; templates snapshot at submit time).
- Never enable shell tracing (`set -x`) around authenticated API calls.
