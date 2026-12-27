---
name: argo-workflows
description: >
  Non-obvious Argo Workflows, templateRef, bootc container, and nested
  GNOME/Wayland QA traps in clusters/exo-prime/workflow-templates/.
---

# Argo Workflows Invariants

Source of truth: [`clusters/exo-prime/workflow-templates/`](../../../clusters/exo-prime/workflow-templates/),
[`workflow-semaphores.yaml`](../../../clusters/exo-prime/infra/workflow-semaphores.yaml),
[`admission-policies.yaml`](../../../clusters/exo-prime/infra/admission-policies.yaml),
[`cron-workflows.yaml`](../../../clusters/exo-prime/infra/cron-workflows.yaml),
[`tests/unit/test_semaphore_topology.py`](../../../tests/unit/test_semaphore_topology.py),
and [`.github/workflows/lint.yaml`](../../../.github/workflows/lint.yaml).

## Argo & `templateRef` Traps

- **`templateRef` drops root-level fields:** a called template's root
  `spec.onExit`, `spec.parallelism`, and workflow-level `serviceAccountName`
  are ignored. Declare `hooks.exit`, template-level `parallelism`, and
  template-level `serviceAccountName` on the template itself.
- **Semaphores:** use plural `synchronization.semaphores:`. It cannot sit
  directly on `dag.tasks[]` (wrap in a local `steps` template). The
  `ghost-container-qa` key is declared only on the leaf `run-container-tests`
  (and `run-chairlift-wayland-tests`) — enforced by
  `test_semaphore_topology.py`.
- **No artifact repository:** `outputs.artifacts` fails. Pass data through
  `outputs.parameters.valueFrom.path` (256 KiB cap). Normalize
  `withItems`/`withParam` JSON outputs with
  `if (.[0]|type)=="string" then map(fromjson) else . end`.
- **Deadlines & podGC:** `activeDeadlineSeconds` ticks from submission/queue
  time, not execution start. `podGC: OnWorkflowSuccess` deletes logs in ~5 s;
  evidence-bearing pipelines use `OnWorkflowCompletion` with
  `deleteDelayDuration: 2h` (`< 3h`, when `orphan-pod-gc` sweeps terminal pods).
- **`when` traps:** never put `when` on a task whose outputs are referenced
  downstream (move the skip inside the script). Quote hyphenated literals
  (`'cache-only'`), or expr-lang parses them as subtraction.
- **Child workflow braces:** construct literal Argo template braces at runtime
  with `printf '\x7b\x7b'`.
- **YAML & shell traps:** `volumes:` belongs on the template, `volumeMounts:`
  inside `container:`/`script:`. Feed multi-line `podman exec` scripts over
  stdin (`bash -s <<'EOF'`), never `bash -c '...'`.
- **CronWorkflow SSA stickiness:** removing `spec.suspend: true` in git can
  leave live `suspend: true` under Server-Side Apply even when `Synced`; verify
  with `kubectl -n argo get cronworkflow`.
- **Submit-time snapshots:** workflows snapshot the live template at submit
  time; confirm the synced revision before resubmitting.
- **`ORAS v1.2.3 discover`:** supports `--format json`, not `--depth`.

## Bootc & Nested GNOME/Wayland QA Traps

Used by `run-container-tests` and `run-chairlift-wayland-tests`:

- **Empty OCI `Cmd` on bootc images:** pass `/sbin/init` explicitly after the
  image ref in `podman run --systemd=always`, or `crun` fails with
  `cannot find "" in $PATH`.
- **Non-root `/tmp`:** bootc image `/tmp` is root-owned; mount an `emptyDir`
  at `/tmp` for non-root containers.
- **Unsigned local Zot pulls inside pods:** base Bluefin images enforce a
  strict `/etc/containers/policy.json`; overwrite it with
  `insecureAcceptAnything` inside the test pod before pulling unsigned images.
- **Exclusive DRM master:** Mutter's native backend grabs `/dev/dri/card*`
  exclusively (`EBUSY` under concurrency). Force
  `gnome-shell --headless --virtual-monitor 1920x1080` via a user drop-in.
- **GDM restart destroys session bus:** run `loginctl enable-linger <user>`
  before starting GDM so `/run/user/<uid>/bus` survives `qecore-headless`.
- **Blinking dconf flag:** `/run/user/<uid>/dconf/user` is an ephemeral 1-byte
  shm flag that blinks out on writes (~10% TOCTOU in `qecore-headless`
  `verify_file_ownership()`); append `|| true` to that `stat` call.
- **Private `/dev/uinput`:** Podman gives nested targets a private tmpfs `/dev`
  where `uinput` is `0600 root:root`; run `chgrp input /dev/uinput && chmod 0660 /dev/uinput`.
- **`qecore` needs `setuptools<81`:** `pkg_resources` was dropped in
  setuptools 81+ on Python 3.12+.
- **ChairLift Wayland specifics:** `qecore-headless` omits `WAYLAND_DISPLAY`
  and sets `DISPLAY=:0` — read `WAYLAND_DISPLAY` from
  `systemctl --user show-environment`, set `GDK_BACKEND=wayland`, and unset
  `DISPLAY`. Activate new windows via `Shell.Eval` (`--unsafe-mode`), spend
  the first ponytail key on a bare Shift, and run app steps through
  `systemd-run --user --wait --pipe --slice=app.slice` with lifted `TasksMax`
  (outside the logind session, polkit denies system Flatpak installs).
