# LLM

llama.cpp router on Atlas's Tesla P40, reachable only from the `coder` and `openhands` namespaces at `http://llm.llm.svc.cluster.local/v1`. There is no API key; the NetworkPolicy is the access boundary. Do not expose this Service publicly.

## Models

Presets are in `models.ini`. The router holds one model at a time (`--models-max=1`) and swaps on the request's `model` field.

| Model ID | Use | File | Size | Context |
| --- | --- | --- | ---: | ---: |
| `ornith-1.5-9b` | Coding agent (MIT) | `Ornith-1.5-9B-Q6_K.gguf` | 7.56 GB | 262144 |
| `hemmingway-1.5` | Prose (CC BY-NC 4.0, non-commercial) | `HemmingwayAI_Hemmingway-1.5-Q4_K_L.gguf` | 18.82 GB | 32768 |
| `qwen4-35b-a3b` | General and coding agent, vision not loaded (Apache-2.0) | `Qwen4-35B-A3B-UD-IQ4_XS-0000{1,2}-of-00002.gguf` (unsloth) | 32.04 GB | 262144 |

The `fetch-models` init container downloads missing files at pinned Hugging Face revisions and checks their SHA-256 before use. To add or change a model, update the init script and `models.ini`, and grow the PVC if needed. Check Longhorn's schedulable space on Atlas first: a rejected expansion blocks the whole `apps` Kustomization.

## Storage

`llm-models` is 60 GiB, the most Atlas's fast disk can schedule, on `longhorn-ci-cache`: one replica, no backup, because every file can be downloaded again.

## GPU

This Deployment holds the P40 exclusively. DubQuick's VibeVoice override needs the GPU and is unavailable while it does. To return the card, scale this Deployment to zero through GitOps, verify the GPU is released, then restore DubQuick's `runtimeClassName: nvidia` and `nvidia.com/gpu` limit.

## Qwen4-35B-A3B on the P40

Qwen4 has 35B main parameters (about 3.8B active) plus a 20.5B per-layer n-gram
table. Every published 4-bit GGUF stores that table as one 11.5 GB IQ4_NL tensor.
Each token reads only 16 of its rows, so `override-tensor` keeps it in system RAM
(memory-mapped; hence the 48 GiB memory limit) and the rest, about 20.2 GB, on the GPU.

Quant: unsloth UD-IQ4_XS, the smallest well-made 4-bit file. It keeps the `hc_*`
control tensors at Q6_K/Q8_0 and avoids BF16 in hot paths, which Pascal handles
poorly. mradermacher's IQ4_XS quantizes `hc_*` to IQ4_XS (see llama.cpp's
qwen4exp quantization fixes); ggml-org's Q4_K_M and unsloth's IQ4_NL or larger do
not leave room for a 256k cache.

Measured on 2026-12-04 (llama.cpp v1.1.1, warm, one request at a time):

| Context depth | Prefill (tok/s) | Decode (tok/s) |
| ---: | ---: | ---: |
| short | — | 39 |
| 2k | 1,080 | 41 |
| 16k | 700–920 | 33–34 |
| 64k | 485–495 | 21 |
| 128k | 304 (average over the prompt) | 12.6 |
| 250k | 179 (average; 23 minutes) | 6.8 |

Decode slows with depth because attention still reads the whole cache; a 250k-token prompt completed in one request.

Settings compared: q8_0 K+V at ubatch 512 (prefill about half, decode 11.5 at
64k), q4_0 K+V at ubatch 2048 (prefill within 5%, decode 17.6–18 at 64k), q8_0 K+V
at ubatch 2048 (does not fit). MTP speculative decoding does not fit at 256k even
with a q4_0 draft cache. No thermal or power throttling was seen (1,531 MHz
throughout, 79 °C peak).

The first request after the pod starts is slow while CUDA compiles the Pascal
kernels; loading Qwen4 from cold disk takes about three minutes, and seconds when
the files are in page cache.
