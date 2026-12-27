---
name: bluefin-server
description: >
  Bluefin Server BuildStream dev-key loop, checkout wrapping, and release
  channel verification invariants.
---

# Bluefin Server Invariants

Source of truth:
[`bluefin-server-build-pipeline.yaml`](../../../clusters/exo-prime/workflow-templates/bluefin-server-build-pipeline.yaml),
[`bluefin-server-boot-test.yaml`](../../../clusters/exo-prime/workflow-templates/bluefin-server-boot-test.yaml),
`server-commit-poller` in [`cron-workflows.yaml`](../../../clusters/exo-prime/infra/cron-workflows.yaml),
and local output `192.168.1.248:5000/bluefin-server-image:latest`.

- **Fixed dev keys are intentional:** `argo/bluefin-server-dev-boot-keys`
  keeps the kernel module certificate stable (`components/linux-module-cert.bst`
  override). Per-run generated keys invalidate the kernel cache key and force
  a ~1h45m rebuild every run.
- **Release keys never enter the lab:** lab dev-key builds never substitute for
  verifying the release-signed channel `ghcr.io/projectbluefin/bluefin-server:testing`
  against `files/os/sysupdate-keys/import-pubring.gpg`.
- **Rotating the dev-key Secret:** recreate out of band with
  `scripts/gen-dev-keys.sh --force` in `projectbluefin/server` and store the
  resulting `keys.tgz` in `argo/bluefin-server-dev-boot-keys`.
- **Non-OCI checkout wrapping:** `bst-build-re` wraps raw checkout files into
  an OCI 1.0 tar layer (no overlayfs). Extract with
  `skopeo copy --dest-decompress` followed by `tar -xf`.
- **Triggering:** `just run-bluefin-server-build [ref=main]`. See
  [`buildstream.md`](../cluster-tooling/buildstream.md) for RE/USB4 invariants.
