---
name: kubevirt-vms
description: >
  KubeVirt ephemeral VMs, Dakota plain-root QEMU/KVM boot lane, and Console
  imperative VM control invariants.
---

# KubeVirt & Dakota Boot Invariants

Source of truth:
[`clusters/exo-prime/apps/kubevirt.yaml`](../../../clusters/exo-prime/apps/kubevirt.yaml)
(`v1.10.0`, `host-passthrough`, feature gates `HostDisk`,
`ExperimentalIgnitionSupport`, `Sidecar`; no CDI),
[`bluefin-server-boot-test.yaml`](../../../clusters/exo-prime/workflow-templates/bluefin-server-boot-test.yaml),
[`dakota-vm-boot-test.yaml`](../../../clusters/exo-prime/workflow-templates/dakota-vm-boot-test.yaml),
and [`bootc-migrate-e2e.yaml`](../../../clusters/exo-prime/workflow-templates/bootc-migrate-e2e.yaml).

## Why Raw Bootc OCI Cannot Boot Directly in KubeVirt

- `kernelBoot.container` supplies only `-kernel`/`-initrd`, not the ostree
  root filesystem (`root=UUID=…`, `ostree=…`).
- `containerDisk` expects `/disk/*` inside the OCI image rather than OS layers.
  Custom `containerDisk` builds from `scratch` must include
  `/containerDisk.json` declaring `capacity`, or KubeVirt defaults
  `ephemeral-storage` to 50 MiB and evicts `virt-launcher`.

## Dakota Plain-Root QEMU/KVM Lane (`dakota-vm-boot-test`)

- Unpacks `192.168.1.248:5000/dakota:<tag>` into a raw ext4 disk via
  `mkfs.ext4 -d` (no loop devices) and boots direct kernel under QEMU/KVM
  with `-machine q35,accel=kvm -cpu host` (required for nested `kvm_amd`).
- Exists because `bootc install to-disk` hits ostree `bootupd` requirements and
  upstream composefs splitstream EOF bugs, and Dakota does not ship `virtiofsd`
  for `bcvk ephemeral`.
- `systemctl is-system-running` reporting `degraded` solely from
  `ublue-boot-timeout.service` (no systemd-boot ESP) is expected.
- Scope: validates image contents and runtime behavior, not bootloader/ostree updates.

## Imperative Control & Lifecycle Rules

- **KubeStellar Console:** `kubestellar-console-lab-surfaces` may patch VMs
  for start/stop/restart only; VM definitions stay in Git. Prefer
  `spec.runStrategy: Always|Halted` over deprecated `spec.running`. Console
  does not proxy VNC — use `virtctl console <vm>` / `virtctl vnc <vm>`.
- **63-char name limit:** VM names populate Kubernetes labels; keep them short.
- **Always clean up in `onExit`:** delete both the VM and any created PVCs.
  `orphan-vm-cleanup` runs every 6 h.
- **Stuck `Terminating`:** `kubectl delete pod -n argo -l kubevirt.io/vm=<name>`.
