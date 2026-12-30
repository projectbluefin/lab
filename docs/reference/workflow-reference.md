# Workflow Reference

Index of all Argo resources. Parameter defaults and resource profiles live in
the linked YAML files under [`clusters/exo-prime/`](../../clusters/exo-prime/).

## WorkflowTemplates (18)

| Template | Role | Semaphore | `just` recipe |
|---|---|---|---|
| [`amd-sysext-live-test`](../../clusters/exo-prime/workflow-templates/amd-sysext-live-test.yaml) | Pull-based live AMD ROCm sysext QA (Strix Halo `gfx1151` GPU + HIPRTC + optional booted VM) | `amd-sysext-gpu` / `dakota-vm-boot` | `test-amd-sysext` |
| [`bluefin-server-boot-test`](../../clusters/exo-prime/workflow-templates/bluefin-server-boot-test.yaml) | KubeVirt DDI installer VM boot test | — | — |
| [`bluefin-server-build-pipeline`](../../clusters/exo-prime/workflow-templates/bluefin-server-build-pipeline.yaml) | Bluefin Server BST RE build (`:latest`) | `bst-build` / `bst-cache-warm` | `run-bluefin-server-build` |
| [`bootc-migrate-e2e`](../../clusters/exo-prime/workflow-templates/bootc-migrate-e2e.yaml) | L1 KVM UEFI/TPM2 `bootc-migrate` E2E | `bootc-migrate-e2e` | — |
| [`bst-admission-gate`](../../clusters/exo-prime/workflow-templates/bst-admission-gate.yaml) | Library: USB4 Lease + BuildGrid readiness gate | — | — |
| [`bst-build-re`](../../clusters/exo-prime/workflow-templates/bst-build-re.yaml) | Library: shared BST coordinator + OCI push | *(caller holds)* | — |
| [`bst-cache-warm`](../../clusters/exo-prime/workflow-templates/bst-cache-warm.yaml) | Serial Dakota + Server cache re-warm | `bst-cache-warm` | — |
| [`bst-commit-poller`](../../clusters/exo-prime/workflow-templates/bst-commit-poller.yaml) | Shared branch commit poller + admission | *(triggers `bst-build`)* | `force-dakota-poll` |
| [`dakota-build-pipeline`](../../clusters/exo-prime/workflow-templates/dakota-build-pipeline.yaml) | Dakota BST RE build (`all` or `default`) | `bst-build` / `bst-cache-warm` | `run-bst-build` |
| [`dakota-container-qa-pipeline`](../../clusters/exo-prime/workflow-templates/dakota-container-qa-pipeline.yaml) | Fast bash smoke check inside OCI image | — | `run-dakota-container-qa` |
| [`dakota-pr-batch-pipeline`](../../clusters/exo-prime/workflow-templates/dakota-pr-batch-pipeline.yaml) | Open Dakota PR batch build/QA | — (`bst-build` prio) | — |
| [`dakota-qa-pipeline`](../../clusters/exo-prime/workflow-templates/dakota-qa-pipeline.yaml) | Container-only QA fan-out (`parallelism: 2`) | `ghost-container-qa` *(leaf)* | `run-dakota-qa` |
| [`dakota-vm-boot-test`](../../clusters/exo-prime/workflow-templates/dakota-vm-boot-test.yaml) | Plain-root QEMU/KVM boot test pod | `dakota-vm-boot` | `run-dakota-vm-boot` |
| [`github-status-reporter`](../../clusters/exo-prime/workflow-templates/github-status-reporter.yaml) | Posts GitHub commit status | — | — |
| [`image-poller`](../../clusters/exo-prime/workflow-templates/image-poller.yaml) | Library: OCI digest compare & CAS update | — | — |
| [`run-chairlift-wayland-tests`](../../clusters/exo-prime/workflow-templates/run-chairlift-wayland-tests.yaml) | ChairLift Wayland AT-SPI + Goose E2E | `ghost-container-qa` | — |
| [`run-container-tests`](../../clusters/exo-prime/workflow-templates/run-container-tests.yaml) | Library: leaf nested systemd/Wayland behave runner | `ghost-container-qa` | — |
| [`zot-candidate-lifecycle`](../../clusters/exo-prime/workflow-templates/zot-candidate-lifecycle.yaml) | Preflight + digest-verified `:testing` promotion | — | `run-zot-promotion` |

## CronWorkflows (7, UTC)

Defined in [`clusters/exo-prime/infra/cron-workflows.yaml`](../../clusters/exo-prime/infra/cron-workflows.yaml):

| Name | Schedule | State | Target |
|---|---|---|---|
| `amd-sysext-release-poller` | `0 9 * * *` | Active | Pull-based `amd-sysext-live-test` on new `castrojo/dakota-amd-rocm` release |
| `orphan-pod-gc` | `0 */6 * * *` | Active | Delete Unknown, >3h terminal, and orphan pods |
| `orphan-vm-cleanup` | `0 */6 * * *` | Active | Delete KubeVirt VMs with missing/finished owner |
| `nightly-dakota` | `0 3 * * *` | Active | `dakota-qa-pipeline` on `192.168.1.248:5000/dakota:testing` digest change |
| `image-poll-dakota` | `8 * * * *` | Suspended | `image-poller` on `ghcr.io/projectbluefin/dakota:testing` (`run-qa: "false"`) |
| `dakota-commit-poller` | `2-59/5 * * * *` | Suspended | `bst-commit-poller` (`projectbluefin/dakota@testing`) |
| `server-commit-poller` | `2-59/15 * * * *` | Suspended | `bst-commit-poller` (`projectbluefin/server@main`) |

## Semaphores & Priority Classes

- **Semaphores** ([`workflow-semaphores.yaml`](../../clusters/exo-prime/infra/workflow-semaphores.yaml)):
  `bst-build: 2`, `bst-cache-warm: 1`, `ghost-container-qa: 6`, `dakota-vm-boot: 1`, `bootc-migrate-e2e: 2`, `amd-sysext-gpu: 1`.
- **PriorityClasses**: `bst-build` (`1500000`, [`bst-build-priorityclass.yaml`](../../clusters/exo-prime/infra/bst-build-priorityclass.yaml)) > `lab-test-vm` (`1000000`, [`argo-rbac.yaml`](../../clusters/exo-prime/infra/argo-rbac.yaml)), `llm-d-preempt` (`1000000`, [`llm-d.yaml`](../../clusters/exo-prime/infra/llm-d.yaml)).

## Key Contracts

1. **BST RE mandatory over USB4 (`exo-0`<->`exo-1`):** `bst-admission-gate` requires fresh `usb4-link=up` Leases, Ready BuildGrid workers, and a Ready controller. No Ethernet, local, or cache-only fallback.
2. **`image-poller` bandwidth & state:** inspect upstream directly (never Zot cache) and update `image-polling-digests` only after downstream succeeds.
3. **`nightly-dakota` does not warm caches:** it runs container-only QA against `192.168.1.248:5000/dakota:testing`; BST warming is `dakota-commit-poller` / `bst-cache-warm`.
4. **`dakota-qa-pipeline` is container-only:** runs `run-container-tests` capped at `parallelism: 2` on the fan-out template.
5. **Cached BST failures suppress retry:** `bst-build.sh` exits `3` on cached failed element builds so Argo skips the `retryStrategy`.
