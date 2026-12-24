---
name: argo-workflows
description: >
  Authoring, linting, and submitting Argo Workflows and WorkflowTemplates in
  the lab. Use when writing or editing any .yaml file under
  argo/workflow-templates/, argo/bootstrap/, or argo/*.yaml, or when
  debugging a failed workflow run.
metadata:
  context7-sources:
    - /argoproj/argo-workflows
    - /kubernetes/website
    - /oras-project/oras
    - /websites/github_en_rest
---

# Argo Workflows — lab Skill

## When to Use

- Editing any `argo/workflow-templates/*.yaml` or `argo/bootstrap/*.yaml`
- Writing a new pipeline (provision, test, teardown)
- Adding a new `argo/*.yaml` submit-time Workflow
- Debugging a stuck or failed workflow
- Adding a CronWorkflow to `manifests/`

## When NOT to Use

- ArgoCD Application changes → `gitops-argocd.md`
- KubeVirt VM manifest design → `kubevirt-vms.md`

## Core Process

The workflow authoring guidance is split by topic:

- [Authoring rules](authoring.md) — template structure, parameters, outputs, hooks, linting, ArgoCD ownership.
- [Common patterns](patterns.md) — topic-grouped reference: registry publication, concurrency and semaphores, publishing results to GitHub, `when` traps, CronWorkflows, storage and node safety, BuildStream sizing.

## Common Rationalizations

| "The sub-template will see workflow.parameters directly." | It will not. Argo Workflows scopes parameters per-template. Always pass explicitly. |
| "I applied the template with kubectl — it's fine." | ArgoCD selfHeal will overwrite it within minutes. Use git. |
| "The lint passed locally, I'll skip CI." | CI runs against the same offline linter. If it passed locally, it passes in CI. |
| "The template is DEPRECATED, I'll clean it up later." | It will never get cleaned up. Delete it now — `prune: true` handles the rest. |
| "I need each step in the chain to have its own `when` guard." | Use a `dag` with `depends: "prior.Succeeded"` — downstream tasks cascade-omit automatically. |

## Red Flags

- **Host Namespace Crash Risk**: Running containers with `hostPID: true` or `hostIPC: true` (which was previously thought to be needed by loopback installation, but is an anti-pattern). If the container fails or is terminated/deleted, `argoexec` will tear down and SIGTERM all processes in the host namespace, crashing `k3s`, `sshd`, and the node. Avoid `hostPID: true` entirely. Ensure containers-storage and loopback visibility are achieved via volume mounts without host PID exposure.
- **Permission Denied Risk**: Forgetting to mount an `emptyDir` at `/tmp` for containers running as non-root (1000) that need to write results, scripts, or temporary configs to `/tmp`. Inside bootc images, `/tmp` is root-owned and restricted, leading to immediate execution failures.
- Adding a separate log aggregation stack (Loki, Promtail, Vector, etc.) alongside Argo — Argo Server already retains pod logs for the workflow TTL. A separate stack duplicates storage, adds pods/PVCs, and creates a Helm-outside-ArgoCD installation with GitOps debt. `argo logs` covers the same use case.
- **Outage Risk**: Leaving nodes cordoned (`SchedulingDisabled`) after k3s upgrades or manual interventions. This completely blocks system pods (including CoreDNS!) from scheduling, causing cluster-wide DNS timeouts (`read udp i/o timeout`) and a silent, complete cluster outage. Always ensure nodes are uncordoned (`kubectl uncordon`) and `Ready`.
- **Outage Risk**: Setting low memory limits (under 2Gi) for any runner/script step that performs large file transfers (e.g. copying 400MB+ payloads over SCP/kubectl cp). File caching and transfer buffers will instantly trigger the container OOM-killer (exit code 137). Always set memory limits to at least 2Gi–4Gi for transfer-heavy steps.
- `synchronization.semaphore:` (singular) in any pipeline — deprecated, rejected by ArgoCD schema. Use `synchronization.semaphores:` (list with `- configMapKeyRef:` item)
- `spec.schedule:` (singular) on a CronWorkflow — field does not exist in CRD schema; use `spec.schedules:` (array)
- A pipeline with VMs and no `spec.activeDeadlineSeconds` — a stuck VM holds its semaphore slot forever
- A VM pipeline that adds a semaphore without a documented cross-workflow
  capacity need — ordinary VM concurrency is handled by virt-launcher memory
  requests and does not need a lock
- A memory-constrained VM pipeline that omits a documented template-level
  semaphore — concurrent virt-launcher and runner pods can exhaust node memory
- A template that consumes a scarce, node-pinned resource relying only on
  workflow `parallelism` — that limit does not cover simultaneous workflows.
  Put a template-level `synchronization.semaphores` reference on the shared
  template and define its capacity in the GitOps-managed ConfigMap.
- A `dag`/`steps` template that fans out (`withItems`/`withParam`, or several
  sibling tasks) to a semaphore-holding template via `templateRef` but declares
  no template-level `parallelism` — `spec.parallelism` is **not** inherited
  through `templateRef` (only a spec-level `workflowTemplateRef` inherits it),
  so one workflow can hold every slot and starve every other run. Put
  `parallelism` on the fan-out template and keep it below the semaphore limit.
  Enforced by `tests/unit/test_semaphore_topology.py` in `just lint`; see
  [patterns: semaphore topology](patterns.md#semaphore-topology-hold-the-key-at-one-level-cap-every-fan-out).
- A `spec.synchronization` semaphore on a pipeline whose children need the same
  key — the parent holds the slot for the whole run and deadlocks its own
  children. Declare the key only on the leaf template that consumes the
  resource.
- A `synchronization` block placed directly on a `dag.tasks[]` entry — Argo's
  schema rejects it. Wrap the `templateRef` in a local `steps` template and put
  the ConfigMap-backed semaphore on that wrapper when only one DAG task needs
  cross-workflow serialization.
- A `steps` or `dag` task calling a sub-template without `arguments:`
- `{{steps.X.outputs...}}` or `{{tasks.X.outputs...}}` used as an input
  parameter *default inside a leaf template* — that scope only exists at
  the steps/dag call site, and unresolved literals reach the shell. Pass via call-site
  `arguments:`. Corollary: each step is its own pod — never pass file
  paths between steps; pass file *content* via an output parameter
  (`valueFrom.path`, 256KB cap) or an artifact.
- A pipeline with no `onExit` handler (VM will leak on failure)
- A workflow invoking a builder that mounts a named staging PVC without defining
  the matching `volumeClaimTemplates` entry; define the claim at workflow scope
  and set `volumeClaimGC.strategy: OnWorkflowCompletion` so failed builds do not
  leave staging storage behind.
- A workflow that declares `volumeClaimTemplates` without
  `volumeClaimGC.strategy: OnWorkflowCompletion` — completed runs leave staging
  PVCs behind.
- A declared workflow parameter that is not passed to the template or helper
  that consumes it — especially disk/image and host-root parameters. Trace
  every contract parameter through the call-site arguments.
- Any `script:` template without `resources:` limits
- Templates in `argo/workflow-templates/` applied with `kubectl apply` (not via git)
- A VM or build pipeline that uses a node selector to reach local storage. Use
  scheduler-selected `WaitForFirstConsumer` PVC placement on an explicitly
  configured non-root data mount instead.
- Python inside bash inside YAML (colons + quotes cause parse errors — use `curl`+`jq` instead; never `python3 -c` or heredoc Python; see [patterns: Contents API vs standalone git push-back](patterns.md#contents-api-vs-standalone-git-push-back))
- Heredoc `<< 'EOF'` inside a YAML block scalar — indentation breaks the YAML parser. ArgoCD returns `ManifestGenerationError: yaml: could not find expected ':'`. Write scripts to files in initContainers or use inline jq instead.
- **Exclusive GPU contention in nested GNOME QA**: any nested QA target that lets
  GNOME Shell run with mutter's *native* backend takes exclusive DRM master on the
  host's `/dev/dri/card*`. ghost has one GPU, so with `ghost-container-qa` at 6 only
  the first lane ever gets a session; the rest log
  `Failed to open gpu '/dev/dri/card1': ...EBUSY: Device or resource busy`, stall in
  `Failed to make thread 'KMS thread' high priority scheduled`, and GDM loops
  `GdmDisplay: Session never registered, failing`. Force headless via a
  `/etc/systemd/user/org.gnome.Shell@.service.d/*.conf` drop-in with
  `gnome-shell --mode=%i --headless --virtual-monitor WxH`. The host GPU is *not* a
  per-lane resource.
- **Losing `XDG_RUNTIME_DIR` across a display-manager restart**: `systemd-logind`
  destroys `/run/user/<uid>` — and the session bus socket inside it — when the user's
  last session ends. `qecore-headless` stops GDM and SIGTERMs the session, so any
  runner holding `unix:path=/run/user/<uid>/bus` is left pointing at a socket that
  only returns if a brand new login succeeds. Run `loginctl enable-linger <user>`
  before starting the display manager so `user@<uid>.service` and the bus survive.
  This is hardening, not a cure: with the GPU contended, lingering only shifts the
  failure class from `bus-unavailable` to `service-unknown`, because the shell still
  never starts. Fix the GPU contention first.
- **Treating `/run/user/<uid>/dconf/user` as a persistent file**: it is dconf's
  one-byte shm invalidation flag. `dconf_shm_flag()` runs on *every* write to the
  user database and `unlink()`s the file; `dconf_shm_open()` recreates it on the
  next read by any client. Under a live GNOME session the path blinks in and out
  of existence constantly, so any check that tests for it and then acts on it in a
  second process is a TOCTOU race. `qecore-headless`'s `verify_file_ownership()` is
  exactly that — `os.path.isfile()` followed by a separate `sudo stat`, where the
  sudo spawn alone is a tens-of-milliseconds window — and it reports the resulting
  `stat: cannot statx ...: No such file or directory` as an *unrecoverable* headless
  error, which makes `before_scenario` skip the whole suite
  (`0 scenarios passed, 0 failed, N skipped` plus
  `HOOK-ERROR in after_all: AssertionError: No scenario matched tags`). Measured on
  a live lane: ~10% of isfile-true iterations lose the race under ordinary dconf
  traffic. Provisioning makes the stat tolerate a vanished path (`|| true`), which
  is correct because qecore already returns early when the file is simply absent
  and a nonexistent file has no ownership to repair. This is not a linger side
  effect and not something a wait loop can fix: there is no quiescent state to wait
  for while a session is running.
- A multi-line nested script passed as `podman exec <ctr> bash -c '...'` inside a YAML block scalar. The first apostrophe in the body (e.g. `printf '%s\n'`) silently closes the outer quote, so bash receives mangled text (`printf %sn`) with no parse error. Use `podman exec -i <ctr> bash -s <<'MARKER'` with the terminator at the block-scalar indent column instead.
- **Assuming group membership grants a nested QA target access to `/dev/uinput`**:
  podman gives every container its own tmpfs `/dev` (a different device and inode
  from both the pod's and the node's), and materialises `uinput` there as mode
  `0600 root:root` with no group. Adding the test user to `input` therefore
  changes nothing, and dogtail/qecore abort with
  `User '<user>' does not have write permissions for '/dev/uinput'`. Because the
  node is lane-local, `chgrp input /dev/uinput && chmod 0660 /dev/uinput` inside
  the target is both sufficient and safe — it cannot affect concurrent lanes or
  the host.
- **Installing `qecore` without `setuptools`**: qecore's
  `Sandbox._attach_version_status_to_report()` does `import pkg_resources` from
  its `after_scenario` hook. `pkg_resources` ships only with setuptools, was
  dropped in setuptools 81, and is no longer seeded into fresh Python 3.12+
  environments, so every scenario logs a `ModuleNotFoundError` traceback.
  `@non_critical_execution` swallows it, so this is report loss and log noise —
  not scenario failures — but it buries real errors. Install `setuptools<81`
  alongside qecore.
- **Installing packages at container runtime** (`dnf install`, `apt-get
  install`, `pip install`, `curl | sh`, or enabling a third-party repo from
  inside a pod) — banned by
  [`gitops-argocd/image-policy.md`](../gitops-argocd/image-policy.md): it
  bypasses the registry allowlist, destroys reproducibility, and breaks
  offline resilience. Use an org-published image that already carries the
  kubectl), or `ghcr.io/projectbluefin/skopeo` (distroless skopeo, no shell).
  If no published image fits, build one: package installs belong in a
  Containerfile against a digest-pinned base, never in a running pod.
- `registry.k8s.io/kubectl` used as a shell-capable image — it is distroless, has no bash, nc, or any shell utilities. Use a digest-pinned `ghcr.io/projectbluefin/lab-runner` release when you need kubectl + bash together (`cgr.dev/chainguard/kubectl:latest-dev` only as a fallback)
- Any `ghcr.io/projectbluefin/*:latest` reference — fsdk-containers stopped publishing `:latest` (fsdk-containers#23); the tags that still resolve are frozen pre-removal images (e.g. a 25.08 `lab-runner` without skopeo, tar, find, awk, or argo). Pin a `YY.MM.X` release by digest (`lab-runner@sha256:… # 26.08.2`); that release carries skopeo, yq, and tar, but not oras or podman. Use digest-pinned `ghcr.io/oras-project/oras` when registry referrers are required, and the distroless `ghcr.io/projectbluefin/skopeo` for shell-free copy steps.
- Publishing a BuildStream OCI export from the `bst2` container — `bst2` ships podman but no skopeo, so the export round-trips through local containers-storage (minutes per variant). Run the build as the `main` container of a `containerSet` and `skopeo copy oci:<dir>` from a `publish` container (`ghcr.io/projectbluefin/skopeo`) that shares the pod's CAS volume, as `dakota-build-pipeline` does.
- A WorkflowTemplate file name that doesn't match its `metadata.name` (confuses ArgoCD tracking)
- A shared containerDisk builder that hard-codes its output repository — pass the
  destination repository through check, build, and push templates whenever
  multiple image families share the builder, or one family can clobber another.
- Templates annotated `DEPRECATED` that haven't been deleted from git
- Two CronWorkflows with the same schedule covering overlapping namespaces
- A `steps` template with the same `when` condition on 3+ sequential steps (convert to `dag` + `depends` chain)
- A CronWorkflow that has a `dry-run` parameter defaulting to `"true"` — it will log `KEEP`/`DELETE` decisions and then do nothing; disk fills silently
- Setting a global Argo `parallelism` / `namespaceParallelism` cap in the workflow-controller-configmap — the real backpressure is Kubernetes pod scheduling (pod resource requests). Remove the cap; let the scheduler self-limit.
- Using `pr-test-N-` as a workflow generateName prefix — use the repo slug (e.g. `dak-N-`) so k9s and the Argo UI show meaningful names at a glance
- **GC CronWorkflow using `registry.k8s.io/kubectl`** — distroless, no bash; every run exits with `bash: not found` and the GC step is skipped silently. Pods and orphaned objects accumulate until the cluster fills. Use a digest-pinned `ghcr.io/projectbluefin/lab-runner` release. Symptom: `kubectl get cronworkflow orphan-pod-gc -n argo` shows `LAST SCHEDULE` advancing but pods keep piling up; check the workflow pod logs for `bash: not found`.
- Any `image:` in `argo/` or `manifests/` referencing `:5000` for the local OCI registry — kubelet pulls on the host and cannot resolve cluster DNS; use the NodePort `<lab-ip>:30500` for `image:` fields. In-pod clients (skopeo, oras) should push and pull through `registry.local-registry.svc.cluster.local:5000` instead: that path is pod-to-pod over USB4, while the NodePort is a node IP routed over 2.5GbE.
- Any `image:` referencing a registry not in the allowlist (`ghcr.io`, `quay.io`, `registry.fedoraproject.org`, `registry.k8s.io`, `cgr.dev`, `lscr.io`, `<lab-ip>`, `localhost`) — enforced by the lint gate in `.github/workflows/lint.yaml`
- `depends: "X.Succeeded"` on a task that follows a conditionally-skippable upstream — if upstream is Skipped, the downstream task is Omitted and the whole DAG may appear to succeed even though the chain broke; use `depends: "(X.Succeeded || X.Skipped)"` when the upstream has its own `when` guard
- A downstream `when` condition that references `{{tasks.X.outputs.result}}` where task X has its own `when` guard — if X is Skipped its output is undefined and the downstream task silently skips too. Fix: let X always run; handle the bypass inside the script (see [patterns: the when/Skipped output trap](patterns.md#the-whenskipped-output-trap-never-reference-a-skipped-tasks-outputs)).
- A `force=true` rebuild workflow where only 1–2 nodes appear (DAG + a Skipped check) and no build step ever runs — this is the `when`/Skipped output bug from the previous entry, not a semaphore or mutex issue
- Passing `containerdisk-tag`, `ssh-key-secret`, `vm-memory`, or caller-side `namespace` parameters into `dakota-qa-pipeline` after the container-only migration — those callers must send only `image`, `image-tag`, `suites`, `variant`, `branch`, and `testsuite-branch`.
- Any Argo CronWorkflow script template in `argo` namespace without explicit `resources.requests` and `resources.limits` — the `argo-quota` admission check rejects pod creation.
- Any pod containing `initContainers` (like `git-sync`) that lacks explicit `resources.requests` and `resources.limits` blocks — the `argo-quota` admission controller evaluates all containers in a pod (including init containers), and will reject the entire pod if any container lacks resource definitions.
- `orphan-pod-gc` memory capped too low (128Mi) — large pod inventories can OOM the cleanup step (`exit code 137`) and silently skip GC.
- An image poller that writes the new digest to `image-polling-digests` before the downstream QA pipeline succeeds — failures under cluster pressure then drop work permanently (digest is marked seen, no retry on next poll). Persist digest only after `run-pipeline.Succeeded`.
- A success-only poller that blindly writes its captured SHA after a retry or resume — an older workflow can overwrite state advanced by a newer successful run. Capture the stored value during admission and compare it again before the final write.
- Commit message not in Conventional Commits format — the pre-commit hook rejects any commit not matching `<type>(<scope>): <description>`. Valid types: `feat fix ci chore docs refactor test build perf revert`
- Removing `suspend: true` from a CronWorkflow, seeing ArgoCD report `Synced`, and stopping there — the live field can silently stay `true`. Always re-check with `kubectl get cronworkflow <name> -o jsonpath='{.spec.suspend}'` after sync.
- A digest-comparison poller (`dakota-commit-poller`, `image-poll-dakota`, etc.) treated as a guarantee that a downstream artifact exists — it only reacts to source digest *changes*, not to the artifact disappearing out-of-band (disk wipe, registry GC). After any disk/registry event, force-rebuild manually; don't wait for the poller.
- A BuildStream poller relying only on the `bst-build` semaphore — execution is bounded by its lanes, but waiting workflows can still grow without bound. Automated callers must enforce the `bluefin.io/bst-workload=true` admission ceiling (lanes + 1, read from `workflow-semaphores`) before submission.
- **Queue Starvation / `activeDeadlineSeconds` Trap**: Leaving a workflow's `activeDeadlineSeconds` at default (or unspecified) when it queues under a template-level semaphore or resource limit. The workflow-level deadline starts ticking upon *submission/creation*, not *execution/scheduling*. If a workflow queues for longer than the global default deadline (e.g., 2h), it gets instantly canceled with `DeadlineExceeded` as soon as it begins running. Always set a generous workflow-level deadline (e.g., 4h/14400s) on queueable templates and dynamic API submission specs.
- **Clock-only Cron serialization**: Spacing a CronWorkflow away from other schedules is not a concurrency guard. When a scheduled workflow shares a scarce VM namespace or runner, reference a ConfigMap-backed template semaphore and document the key; keep the schedule as a trigger only.
- **Secret leakage via shell tracing**: Never use `set -x`/`set -eux` in a script that invokes authenticated APIs or expands secret-bearing variables. Argo retains command output in workflow logs. Disable tracing for the whole script or bracket only non-secret diagnostics with explicit `set +x`/`set -x` boundaries, then inspect logs for credentials before publishing evidence.
- **Assuming registry or archive tools exist in `lab-runner`**: check the
  pinned release. `26.08.x` releases carry skopeo and tar but not
  ORAS. Use a pinned tool image that already carries the client —
  never bootstrap a tool by downloading it at pod start (banned runtime
  dependency per `gitops-argocd/image-policy.md`) — and validate flags against
  that pinned release. In particular, ORAS v1.2.3
  `discover` supports `--format json` but not `--depth`.
- **Doubling braces for generated child workflows**: `{{{{workflow.*}}}}`
  reaches a child Workflow literally and its `when` expressions compare the
  wrong value. When an outer script must emit an Argo expression, build the
  braces at runtime (for example with `printf '\x7b\x7b'`) so the outer
  template does not consume them.
- **PR approval gate bypass**: Routine labels such as `automerge` or `chore/deps` are not maintainer approval. PR-batch templates must stop before build/QA when `pr/needs-review` remains or live GitHub review data lacks a verified maintainer approval.
- **Custom metric cardinality**: Never label workflow metrics with workflow
  names, UIDs, commit SHAs, refs, image digests, or build elements. Use only
  constant pipeline identifiers and bounded states. Workflow-level completion
  metrics are safe only when the workflow status truthfully represents the
  publish result; non-blocking or transitional DAG branches must be fixed first.
- **Dakota-on-Dakota artifact verification**: Never claim Dakota runtime proof
  from an `ubuntu:*`, `debian:*`, or `fedora:*` pod, and never verify a PR that
  touches `elements/` or `files/` by injecting files into `:testing` after
  boot. Build the PR's exact commit SHA through `dakota-build-pipeline`
  (`image-tag: pr-<N>`, `variants: default`) and boot that built artifact from
  the local Zot `dakota:testing` (or `dakota:pr-<N>`) image. Verify both
  positive and negative/inert paths (e.g., opt-in kernel command line present
  vs absent; upgrade transition vs same-digest skip), retain logs with
  `podGC.deleteDelayDuration: 1h`, and capture verbatim probe output before
  pushing speculative CI iterations. For loopback
  `bootc install to-disk --via-loopback` in a privileged pod, mount `/dev` and
  read-only `/run/udev` with `emptyDir` `/var/lib/containers`, and do **not**
  set `hostPID: true` alongside an `emptyDir` `/var/lib/containers` (PID 1's
  mount namespace hides the pod's pulled image).

## Verification

Before marking any WorkflowTemplate change done:

- [ ] Nested GNOME QA targets force `gnome-shell --headless` and enable
      `loginctl enable-linger` for the test user before starting GDM
- [ ] Nested GNOME QA targets make the `qecore-headless` dconf ownership check
      tolerate a vanished `/run/user/<uid>/dconf/user`, and the patch is asserted
      (fail the provisioning step if it does not apply) rather than best-effort
- [ ] Nested GNOME QA targets grant the test user `/dev/uinput` by mode, not by
      group membership alone, and install `setuptools` alongside `qecore`
- [ ] All VM-running pipelines have `spec.activeDeadlineSeconds` set
- [ ] All queueable templates/dynamic workflows (e.g. `dakota-build-pipeline` and poller submit payloads) have a generous workflow-level `activeDeadlineSeconds` (e.g., 14400s / 4h) to avoid queue starvation
- [ ] Any new CronWorkflow uses `spec.schedules:` (array), not `spec.schedule:` (singular)
- [ ] Any scheduled workflow sharing a VM namespace or scarce runner uses a
      documented ConfigMap-backed template semaphore; clock separation alone is
      not treated as serialization
- [ ] All sub-template calls include explicit `arguments:` blocks
- [ ] Pipeline has `onExit: cleanup` handler
- [ ] All pod-running templates have `resources:` requests and limits
- [ ] Every node-pinned, high-memory shared template has a ConfigMap-backed
      template-level semaphore sized to the node's allocatable capacity
- [ ] Any semaphore intended for one DAG task is attached to a wrapper template,
      not directly to `dag.tasks[]`; the wrapper's `steps` call the external
      `templateRef`
- [ ] VM pipelines are scheduler-managed by default; if cross-workflow memory
      contention requires serialization, use a documented template-level
      ConfigMap semaphore with an explicit capacity
- [ ] Change is committed and pushed — not manually applied to cluster
- [ ] `description:` annotation present on the new/modified template
- [ ] File name matches `metadata.name` (e.g. `dakota-qa-pipeline.yaml` for `name: dakota-qa-pipeline`)
- [ ] Any VM pipeline semaphore is justified by documented cross-workflow
      memory contention and is attached at template level, not workflow scope
- [ ] VM pipeline spec has `activeDeadlineSeconds` (1h or 2h) so stuck VMs self-evict
- [ ] No `nodeSelector: kubernetes.io/hostname: ghost` in VM specs — VMs float to any KubeVirt-capable node
- [ ] GitHub Contents API write-backs use curl+jq, not inline Python; output is
      retained through the workflow artifact/log mechanism or a workflow PVC,
      never a root-backed hostPath
- [ ] `kubectl get workflowtemplate -n argo` shows no cluster-only templates (not in git) unless they're intentional bootstrap one-shots
- [ ] No CronWorkflow with a `dry-run` parameter whose default is `"true"` — verify GC jobs actually delete
- [ ] `image:` fields reference the local registry as `<lab-ip>:30500` (NodePort), never `:5000`; in-pod registry clients use `registry.local-registry.svc.cluster.local:5000`
- [ ] `grep -rn 'image:' argo/ manifests/` shows only allowlisted registries: `ghcr.io`, `quay.io`, `registry.fedoraproject.org`, `registry.k8s.io`, `cgr.dev`, `lscr.io`, `<lab-ip>`, `localhost`
- [ ] Image pollers update digest state only after QA pipeline success (failed runs must retry on next poll)
- [ ] Poller state writers depend on the downstream task's `.Succeeded` result and reject stale writes when the stored value changed after admission
- [ ] After removing `suspend: true` from a CronWorkflow and syncing, live `spec.suspend` confirmed via `kubectl get -o jsonpath` — not assumed from ArgoCD's `Synced` status alone
- [ ] After any disk wipe/registry migration/Zot cleanup, every affected containerDisk tag manually force-rebuilt rather than assuming a digest-comparison poller will self-heal
- [ ] Custom metrics share identical help text and histogram buckets across
      templates, and labels are limited to low-cardinality constants/states
- [ ] Registry workflows use a pinned image that actually contains every CLI
      invoked by the script, with flags valid for that exact version
- [ ] Dakota PR verification runs on local Zot `dakota:*` (zero foreign base
      images); `elements/`/`files/` PRs are built via `dakota-build-pipeline`
      and tested in both positive and negative/inert paths with verbatim probe
      output captured under `podGC.deleteDelayDuration: 1h`
