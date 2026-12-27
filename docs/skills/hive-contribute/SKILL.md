---
name: hive-contribute
description: >
  Non-obvious llm-d (llama.cpp Vulkan, Qwen4 35B-A3B as ornith) and Hive
  contributor runtime invariants on exo-0 and exo-1.
---

# Hive Contribute & `llm-d` Invariants

Source of truth:
[`llm-d.yaml`](../../../clusters/exo-prime/infra/llm-d.yaml),
[`contribute.yaml`](../../../clusters/exo-prime/infra/contribute.yaml),
[`contribute.just`](contribute.just), and
[`tests/unit/test_contribute_*.py`](../../../tests/unit/).

Gen-2 runs `llm-d-exo-0` (`exo-0`, NodePort `30800`) and `llm-d-exo-1`
(`exo-1`, NodePort `30801`) using `ghcr.io/ggml-org/llama.cpp:server-vulkan@sha256:7b9d34b28eec989a7495b07d865b5268d55087c781453a221d6e818a9b2f9773` (`b13728`).
*(Note: [`contribute.just`](contribute.just) currently still references legacy
`ghost` names and awaits a code + test update to `exo-1`.)*

- **Replica counts in Git:** `llm-d` stays `replicas: 1` (avoids
  `WaitForFirstConsumer` PVC deadlock on first sync); `contribute-reviewed`
  stays `replicas: 0` (needs runtime Secret written by `contribute-on`).
  `lab-infra.yaml` ignores `/spec/replicas` for both.
- **`llama.cpp` `b13032` overlay:** upstream lacks a per-build Docker tag for
  `b13032`; release binaries are overlaid onto the `b12973` runtime in local Zot.
- **Qwen4 UD-Q4_K_XL memory layout:** `override-tensor = per_layer_token_embd=CPU`,
  `load-mode = mmap`, and `lazy-mode = on` are mandatory to keep the 11.5 GiB
  PLE table from OOMing the 52 GiB pod (`load-mode = none` forces it resident).
- **Preset INI & reasoning budget:** `common/preset.cpp` strips leading
  whitespace from INI values. Code-quality probes need > 3600 output tokens or
  reasoning consumes the entire budget.
- **OMP 18.12.6 extensions:** not hot-loadable. Verify via disposable
  `omp --mode rpc --no-session` (`get_state.data.systemPrompt` is a block array),
  use ESM `export default`, and set `reasoning: false` on disposable reviewer
  catalogs.
- **Token rotation:** `register` will not return an existing token; use
  `POST <hub>/api/contribute/reissue-token` with `gh auth token`. It
  invalidates the previous token — confirm no active pods before retrying.
- **Safety gate:** never manually patch
  `bluefin.io/contributor-mode: dual-review-v1` onto a legacy runtime.
  Kubernetes cannot add `volumeClaimTemplates` to an existing StatefulSet.
