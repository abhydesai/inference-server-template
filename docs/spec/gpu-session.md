# GPU session

The settings the engine starts with, the runs and the drills done on a GPU, and what is
checked on the first session. `docs/SPEC.md` is the overview.

The session is done by hand, a few times, on a rented RunPod pod with one NVIDIA card of
24 GB. It costs money, so it is not part of the tests or of CI. The first session was
on Dec 5 2026, and `docs/what-the-run-showed.md` holds its results.

## The engine

- vLLM, release v0.34.0 (Nov 16 2026), from the official image
  `vllm/vllm-openai:v0.34.0`.
- Started with `vllm serve --config serving/vllm.yaml`, and with `--api-key` taken from
  the environment. The key is never in the settings file.
- The image's entrypoint is `vllm serve`, so the pod is created with the entrypoint
  replaced by a command that starts an SSH server and waits. The engine is started by
  hand over SSH, again for each run.
- On RunPod, HTTP port 8000 is exposed, and the engine is reached at
  `https://<pod-id>-8000.proxy.runpod.net`. Inside the pod it is
  `http://localhost:8000`.
- `--api-key` protects the `/v1` routes only. `/health` and `/metrics` stay open, so the
  pod is terminated when the session ends.

## The settings

The values in `serving/vllm.yaml`. The first session's runs support the values the
project started with, so none changed.

| Option | Value | Reason |
|---|---|---|
| `model` | `Qwen/Qwen2.5-1.5B-Instruct` | An open model under the Apache 2.0 licence with no access gate. It is small, so most of the card is left for the running requests |
| `host`, `port` | `0.0.0.0`, `8000` | RunPod's proxy reaches the engine only when it listens on every address |
| `gpu-memory-utilization` | `0.90` | One engine owns the card, with some memory left outside it |
| `max-model-len` | `4096` | A limit on prompt plus output, so that how many requests fit is predictable |
| `max-num-seqs` | `32` | The most requests in one step of the model. Of the widths run, 1, 8 and 32, it gave the most throughput and the shortest wait |
| `max-num-batched-tokens` | `2048` | The most tokens in one step. A run with 8192 gave about the same throughput and a longer time between tokens at the 99th percentile |
| `max-num-queued-reqs` | `64` | The cap on requests in flight. With 32 running, at most 32 more wait, and the next is rejected with HTTP 503, which the probe saw |
| `scheduling-policy` | `fcfs` | First come, first served, written out so that the order is visible in the file |

Left unset on purpose:

| Option | Why it is unset |
|---|---|
| `max-num-queued-tokens` | One rule for rejection is easier to reason about and to probe than two |
| `max-num-active-seqs` | It lowers the running requests below `max-num-seqs`, and is needed only when the cache of the running requests fills. In the first session's runs the cache stayed nearly empty |

## The runs

Each run starts the engine again, with one option changed on the command line, which
overrides the file. The load tool is `vllm bench serve`, run inside the pod against
`http://localhost:8000`, so that RunPod's proxy is not in the numbers. Its results are
saved with `--save-result`.

| Run | Option changed | What it shows |
|---|---|---|
| `seqs-1` | `--max-num-seqs 1` | No batching: one request at a time |
| `seqs-8` | `--max-num-seqs 8` | A narrow batch |
| `seqs-32` | none | The file as it is |
| `tokens-8192` | `--max-num-batched-tokens 8192` | A larger step |

Every run uses the same load: 512 requests of the load tool's made-up prompts, 64 at
once, which is more than the widest batch, with 512 tokens in and 128 out. The load
tool's `--ignore-eos` makes every request produce all 128 tokens. In every run the
cap on requests in flight is raised above the load, so that nothing is rejected and
the runs differ in one option only.

For each run the results hold the requests per second, the output tokens per second,
and the time to the first token, the time between tokens and the total time at the
median and at the 99th percentile.

## The probe and the drills

| Step | What is done | What is recorded |
|---|---|---|
| Full server | `fill` against the file as it is | The status and the body the extra request got, how long that took, and the peak running and waiting counts |
| Deadline | `ask` with a long output and a short deadline, on an idle engine | That `ask` raised `DeadlineExceeded`, and how long the running count took to fall back. The engine's `abort` count does not rise when it cancels a request, so it is not what the drill reads |
| Engine stopped | Several long requests in flight, then the engine's server process is killed | What each caller got, and how soon. The kill leaves the engine's second process, which runs the model, holding the card's memory, and it is stopped before the next start |

## What the session leaves in the repo

- `results/`: the saved results of the load tool, and the probe's report.
- `docs/what-the-run-showed.md`: the card, the image, the date and the cost, a table of
  the runs made from the saved results, what the probe and each drill showed, and the
  answer to each item under "Checked on the first session".
- `serving/vllm.yaml` with the values the runs support, and their reasons.

## Checked on the first session

The documentation does not settle these, so each was answered on the pod in the first
session. The answers are in `docs/what-the-run-showed.md`.

- How a RunPod pod from the vLLM image is started with the settings file, since the
  image starts the engine itself.
- Whether `model` is accepted as a key in the settings file.
- Whether `max-num-batched-tokens` must be at least `max-model-len`.
- The options of `vllm bench serve` for the address, the key, the number of requests at
  once and the saved results, from its help text.
- The body of the 503, and whether RunPod's proxy passes the 503 through unchanged.
- Whether a disconnect cancels a request that is running, and one that is still
  waiting.
- That `/metrics` on the pod shows the count of finished requests by reason under the
  name read from the source, `vllm:request_success_total`.
- Whether the stream's last chunk carries the token counts when `ask` asks for them.
- What a caller in flight receives when the engine stops.
