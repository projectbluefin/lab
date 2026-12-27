---
name: image-policy
description: >
  CNCF/OCI-over-distro image policy, Zot pull-through cache upstreams, and
  verified FSDK 26.08.2 tool matrix.
---

# Image Policy & FSDK Tool Matrix

Policy summary (see [`AGENTS.md`](../../../AGENTS.md)): compose from
[`fsdk-containers`](https://github.com/projectbluefin/fsdk-containers); no RPM,
`dnf`, `apt`, or `apk` inside lab workloads; fetch upstream release binaries by
checksum. CI ([`.github/workflows/lint.yaml`](../../../.github/workflows/lint.yaml))
and [`test_exo_prime_invariants.py`](../../../tests/unit/test_exo_prime_invariants.py)
enforce the registry allowlist and ban external floating `:latest` / `:latest-dev` tags.

## Zot Pull-Through Cache (`192.168.1.249:5000`)

Mirrored automatically via containerd `hosts.toml` in `clusters/exo-prime/butane/*.bu`
([`zot-cache.yaml`](../../../clusters/exo-prime/infra/zot-cache.yaml)):

| Upstream | Prefix | Upstream | Prefix |
|---|---|---|---|
| `ghcr.io` | `/ghcr` | `registry.k8s.io` | `/k8s` |
| `docker.io` | `/docker` | `cgr.dev` | `/cgr` |
| `quay.io` | `/quay` | `public.ecr.aws` | `/ecr` |
| `registry.fedoraproject.org` | `/fedora` | `lscr.io` | `/lscr` |

## Verified FSDK `26.08.6` Image Contents

`fsdk-containers` no longer updates `:latest` (leftover `:latest` is frozen at
25.08). Pin explicit version tags or digests.

| Image | Key tools | Known gaps / traps |
|---|---|---|
| `ghcr.io/projectbluefin/lab-runner` | `bash`, `kubectl`, `argo`, `jq`, `yq`, `git`, `python3`, `oras` (`1.5.0`), `skopeo`, `nginx`, `helm`, `qemu-img`, `swtpm`, `just`, `actionlint`, `hadolint`, `shellcheck`, `mkfs.ext4`, `mkfs.xfs` | Runs as UID `65532` by default (set `securityContext.runAsUser: 0` when initializing root-owned PVCs); no `podman`, no `virtctl` yet |
| `ghcr.io/projectbluefin/skopeo` | `skopeo` | Distroless, no entrypoint — always set `command: [skopeo]` |
| `ghcr.io/projectbluefin/static` | CA certificates, `tzdata`, `/etc/passwd`, `/etc/group` | Empty static-binary base for Go/Rust images (no libc, no shell) |
| `ghcr.io/projectbluefin/bluefin` | Full org-built `ffmpeg` + Mesa RADV Vulkan | Base for `images/video-upscale/` |
| `192.168.1.248:5000/dakota` | `qemu-system-x86_64`, `qemu-img`, `skopeo`, `ssh`, `mkfs.ext4` | No `runc`, `bcvk`, `oras`, or `virtiofsd` |

## Rules & Traps

- **Verify Dakota on Dakota:** never use `ubuntu`/`fedora`/`debian` pods to
  validate Dakota — `runc`/`crun`, `bootc`, `qemu`, and OVMF paths differ.
- **bootc build-time symlinks:** `/opt` → `/var/opt`, `/usr/local` →
  `/var/usrlocal`, `/root` → `/var/roothome`, and `/var` is empty at build
  time. Install tooling under `/usr/lib` and set `HOME` to a real in-image path.
