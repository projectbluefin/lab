# Contributing

`lab` is the owner's internal Gen-2 cluster (`exo-prime`, `exo-0`, `exo-1` —
Bluefin Server + kubeadm + Cilium + USB4) for BuildStream builds, local LLM
inference, and distributed ffmpeg encoding.

## Prerequisites
- `kubectl`, `argo`, `argocd`, `just`
- Familiarity with [`AGENTS.md`](AGENTS.md)

## Workflow
- Edit manifests under `clusters/exo-prime/{apps,butane,infra,workflow-templates}/`
- Validate locally:
```bash
just lint
pytest tests/unit/
actionlint .github/workflows/*.yml .github/workflows/*.yaml
```
- Commit straight to `main`; Argo CD reconciles `clusters/exo-prime/` (`timeout.reconciliation: 3600s` — use `just argocd-sync` when you need it immediately).
