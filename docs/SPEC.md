# Spec

How the whole app works. Update it in the same change that alters how the app works.

## Keeping this file short

This file stays an overview that can be read in one sitting. When a section grows past
about a page, move its detail to `docs/spec/<area>.md` and leave here a short summary with
a link to that file. A reader starts here and opens only the area files the task needs.

## What each section holds

- "What the app does": what the app is, who it is for and what it does for them.
- "How it works": the main parts of the app and how they connect, with an architecture
  diagram of the app whose file is in `docs/images/`.
- "Areas": one entry per area, with a short summary and a link to its file in
  `docs/spec/` if it has one.

## What the app does

`inference-server-template` runs one small open language model on one GPU behind vLLM,
an open-source serving engine, and holds what a person needs around the engine to set
it, call it and measure it.

An inference server with batching takes requests from many callers and groups them, so
that the GPU does more work per second, at some cost in how long each caller waits. The
project does not write that server. vLLM already queues requests, forms the batches,
runs the model and sends each result back to its caller. The project sets vLLM's
options deliberately, with a reason for each, and shows with numbers from a real run
what the settings trade.

It holds four things:

- One settings file for the engine, with a reason written above each option.
- The steps to start the engine in Docker and on a rented GPU at RunPod.
- A small Python caller, built on the OpenAI SDK, that gives each request a deadline
  and turns what the engine can do to a request into a few named failures.
- The measurements: vLLM's own load tool for latency and throughput, a short probe
  that fills the server and records what the next caller gets, and the results of both
  from a real run.

The project is a template. Someone starts from it and changes it for their own use, so
it builds little, puts each part that differs between uses behind a swap point, and
lists what it leaves out and where each would attach. A swap point is a part with one
built choice that someone starting from the template is likely to replace.

## What is built

- The checks, the pre-commit hook and the CI workflow.
- `serving/vllm.yaml`: the engine's settings, with the values the runs on a GPU
  support.
- `inference_client/ask_the_engine.py`: `connect`, `wait_until_ready`, `served_model`,
  `ask`, `Answer` and the named failures, tested against a made-up engine.
- `inference_client/engine_metrics.py`: the engine's running and waiting requests,
  read from `/metrics`.
- `inference_client/fill_the_server.py`: the probe, tested against a made-up engine
  with a cap.
- The commands `ask` and `fill`.
- `serving/README.md`: the start steps for Docker and for RunPod, and the commands of
  the runs, the probe and the drills. The RunPod steps and the commands were run on a
  pod. The Docker command was not run.
- `results/` and `docs/what-the-run-showed.md`: the saved results of the first session
  on a GPU, what the runs, the probe and the drills showed, and what a second pod
  showed.
- `docs/reference/helm-values-sample.yaml`: the sample values file for vLLM's Helm
  chart, rendered with `helm template` and not installed on a cluster.
- `README.md`: how to start the engine, how to call it and how to measure it. Its
  steps to start and to call were followed on a fresh clone and a new pod.

Update this section in the change that builds a part.

## How it works

![The caller, the engine on the GPU pod, and the two measurements](images/architecture.svg)

A caller reaches the engine directly, over HTTP. There is no server of the project's
own between them, and no queue of the project's own.

The path of one request:

1. The caller calls `ask` with a prompt and a deadline. `ask` starts the clock and
   sends one chat request through the OpenAI SDK, with streaming on and retries off.
2. The engine checks the key, then its cap on requests in flight. At the cap it answers
   HTTP 503 at once, and `ask` raises `ServerFull`. To some of the requests that arrive
   together at a full server it answers HTTP 200 and sends the rejection as an error
   event in the stream, and `ask` raises `ServerFull` for that as well.
3. Below the cap, the request waits in the engine's queue, first come, first served.
4. At its next step the engine admits the request into the running batch. A step is
   one run of the model over every running request, and it produces the next token of
   each. A request joins at a step and leaves when its own output ends, so the batch
   changes from step to step. This is continuous batching. The engine has no setting
   that waits for a batch to fill.
5. The engine streams the tokens back on the request's own HTTP connection. `ask`
   joins them and returns an `Answer` with the text, the token counts, the time to the
   first token and the total time.
6. If the deadline passes first, `ask` closes the connection and raises
   `DeadlineExceeded`. The engine cancels a request whose caller has gone.
7. If the engine fails, the connection breaks or answers with an error, and `ask`
   raises `EngineFailed`. When the engine's server process was killed on the pod, the
   callers in flight lost their connection at once.

### The six functions of a batching inference server

| Function | What vLLM provides | What the project does |
|---|---|---|
| Requests queue behind a cap, and a request is rejected at the cap | A queue with no limit by default. `--max-num-queued-reqs` caps the requests in flight, waiting or running, and rejects with HTTP 503 | Sets the cap. `ask` raises `ServerFull` and does not retry. The probe records what a caller sees |
| Requests are formed into batches | Continuous batching, bounded per step by `--max-num-seqs` and `--max-num-batched-tokens`, in the order `--scheduling-policy` gives | Sets all three, and measures two of them |
| The model runs once per batch | One run of the model per step over the running requests | Nothing to set. The measurements show throughput against the batch width |
| Each result goes back to its caller | One HTTP response per request, on the caller's own connection | `ask` returns the answer of its own request only |
| A request past its deadline is not worked on | No deadline option. The engine cancels a request when its caller disconnects | The deadline is in `ask`, which disconnects when it passes. A caller that does not use `ask` has no deadline |
| When the engine fails, the callers are told | The HTTP connection breaks or returns an error. The documentation does not describe it | `ask` raises `EngineFailed`, and no caller waits past its deadline. A drill on the GPU recorded what callers saw |

Two of these were checked on the GPU: a disconnect cancels a request, running or
waiting, and a caller in flight loses its connection when the engine is killed.
`docs/what-the-run-showed.md` holds both.

### Swap points

| Swap point | What is built |
|---|---|
| The engine | vLLM, in `serving/vllm.yaml` and the start steps. Another engine with the same HTTP interface, such as SGLang, needs its own settings and start steps, and its metric names in `engine_metrics.py` |
| The model | `Qwen/Qwen2.5-1.5B-Instruct`, one line in `serving/vllm.yaml` |
| Where the GPU is | A RunPod pod with one NVIDIA card of 24 GB |
| The load | The made-up prompts of vLLM's load tool |

## Features

| Feature | Kind |
|---|---|
| A settings file for vLLM with a reason above each option | Core |
| Start steps for Docker and for RunPod, with the image pinned to a release | Core |
| A cap on requests in flight, with HTTP 503 at the cap | Core |
| `ask`: one chat request through the OpenAI SDK, streamed, with a deadline and no retry | Core |
| Named failures: server full, deadline passed, engine failed, request refused | Core |
| The latency and throughput runs with `vllm bench serve` | Core |
| A probe that fills the server and records what the next request gets | Core |
| The drills: a deadline that passes, and the engine stopped with requests in flight | Core |
| The measured results and what they showed, committed | Core |
| A key on the engine and in the caller | Extra |
| A wait until the engine is ready before the first request | Extra |
| A reading of the engine's running and waiting requests from `/metrics` | Extra |
| A sample values file for vLLM's Helm chart, for reference and not run | Extra |

## Not built, and where each attaches

| Feature | Where it attaches |
|---|---|
| A batcher written by hand, or a wait for a batch to fill | Nowhere. Batching stays in the engine |
| A deadline kept by the server, also for a request still in the queue | A gateway in front of the engine, with a time limit per request |
| Retries and backoff after `ServerFull` | A wrapper around `ask` |
| Keys per caller, rate limits and spending limits | The same gateway. The engine has one key |
| Closing `/metrics` and `/health` to the public | A reverse proxy in front of port 8000 |
| A cap by prompt tokens | `--max-num-queued-tokens` in `serving/vllm.yaml` |
| Priorities | `--scheduling-policy priority` in `serving/vllm.yaml`, and a priority on each request in `ask` |
| Tool calls, structured output and system prompts | The request `ask` builds |
| A second engine | A second settings file and start steps under `serving/`, and its metric names in `engine_metrics.py` |
| More than one model, GPU or replica, and a balancer | In front of the engine. On Kubernetes, vLLM's Helm chart `vllm-stack` runs the replicas behind its router. `docs/reference/` holds a sample values file for it |
| Scaling up and down with load | A controller that reads the running and waiting counts from `/metrics`. The sample values file shows where the chart takes it |
| Restarting the engine after a failure | The start command: a restart policy or a supervisor |
| A scraper, dashboards and alerts | Prometheus on `/metrics` |
| A recorded set of real prompts as the load | `--dataset-name` and `--dataset-path` of `vllm bench serve` |
| Creating and stopping the pod from a script | The top of the start steps |
| A run on a GPU in CI | A workflow started by hand, with a paid runner |

## Areas

- Caller and probe: the modules, the types, the functions and the rules the tests
  check. `docs/spec/caller-and-probe.md`.
- GPU session: the settings and their reasons, the runs, the drills and what is checked
  on the first session. `docs/spec/gpu-session.md`. The results of the first session
  are in `docs/what-the-run-showed.md`.
