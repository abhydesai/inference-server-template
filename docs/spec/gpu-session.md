# GPU session

The settings the engine starts with, the runs and the drills done on a GPU, and what is
checked on the first session. `docs/SPEC.md` is the overview.

The session is done by hand, a few times, on a rented RunPod pod with one NVIDIA card of
24 GB. It costs money, so it is not part of the tests or of CI.

## The engine

- vLLM, release v0.34.0 (Nov 16 2026), from the official image
  `vllm/vllm-openai:v0.34.0`.
- Started with `vllm serve --config serving/vllm.yaml`, and with `--api-key` taken from
  the environment. The key is never in the settings file.
- On RunPod, HTTP port 8000 is exposed, and the engine is reached at
  `https://<pod-id>-8000.proxy.runpod.net`. Inside the pod it is
  `http://localhost:8000`.
- `--api-key` protects the `/v1` routes only. `/health` and `/metrics` stay open, so the
  pod is stopped when the session ends.

## The settings

The values in `serving/vllm.yaml` when the project starts. They are starting values:
the session replaces them, and their reasons, with what the runs showed.

| Option | Starting value | Reason |
|---|---|---|
| `model` | `Qwen/Qwen2.5-1.5B-Instruct` | An open model under the Apache 2.0 licence with no access gate. It is small, so most of the card is left for the running requests |
| `host`, `port` | `0.0.0.0`, `8000` | RunPod's proxy reaches the engine only when it listens on every address |
| `gpu-memory-utilization` | `0.90` | One engine owns the card, with some memory left outside it |
| `max-model-len` | `4096` | A limit on prompt plus output, so that how many requests fit is predictable |
| `max-num-seqs` | `32` | The most requests in one step of the model |
| `max-num-batched-tokens` | `2048` | The most tokens in one step. The documentation gives a smaller value a better time between tokens and a larger one a better time to the first token |
| `max-num-queued-reqs` | `64` | The cap on requests in flight. With 32 running, at most 32 more wait, and the next is rejected with HTTP 503 |
| `scheduling-policy` | `fcfs` | First come, first served, written out so that the order is visible in the file |

Left unset on purpose:

| Option | Why it is unset |
|---|---|
| `max-num-queued-tokens` | One rule for rejection is easier to reason about and to probe than two |
| `max-num-active-seqs` | It lowers the running requests below `max-num-seqs`, and is needed only when the cache of the running requests fills. The session reads the cache's use to see whether it does |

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

Every run uses the same load: the load tool's made-up prompts, the same number of
requests, and more requests at once than the widest batch. In the three `seqs` runs the
cap on requests in flight is raised above the load, so that nothing is rejected and the
runs differ in one option only. The load's exact numbers are fixed in the start steps
once the load tool's options are checked on the pod.

For each run the results hold the requests per second, the output tokens per second,
and the time to the first token, the time between tokens and the total time at the
median and at the 99th percentile.

## The probe and the drills

| Step | What is done | What is recorded |
|---|---|---|
| Full server | `fill` against the file as it is | The status and the body the extra request got, how long that took, and the peak running and waiting counts |
| Deadline | `ask` with a long output and a short deadline, on an idle engine | That `ask` raised `DeadlineExceeded`, whether the engine's `abort` count rose, and how long the running count took to fall back |
| Engine stopped | Several long requests in flight, then the engine's process is stopped | What each caller got, and how soon |

## What the session leaves in the repo

- `results/`: the saved results of the load tool, and the probe's report.
- `docs/what-the-run-showed.md`: the card, the image, the date and the cost, a table of
  the runs made from the saved results, what the probe and each drill showed, and the
  answer to each item under "Checked on the first session".
- `serving/vllm.yaml` with the values the runs support, and their reasons.

## Checked on the first session

Each of these is answered on the pod before the runs. The documentation does not settle
them.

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
