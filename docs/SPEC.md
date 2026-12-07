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

## At scale: what breaks first, and where the fix attaches

The template runs one replica, one copy of the engine, on one card. The engine holds at
most 64 requests in flight, 32 running in the batch and 32 waiting in its queue, and
answers the next request with HTTP 503 at once. `ask` raises `ServerFull` for it and does
not retry. Each row below is a break that comes with growth, in the order it comes, and
the fix in this design.

| What breaks | What grows | The sign | The fix | Where it attaches |
|---|---|---|---|---|
| Requests wait for a place in the batch, and deadlines pass in the queue | Requests at once, past 32, the width of the batch | The waiting count, which `fetch_engine_load` reads from `/metrics`, rises above zero, the time to the first token grows, and callers get `DeadlineExceeded`. The deadline of `ask` counts the wait in the queue | A wider batch on the same card, set from a new run. No width above 32 was run, and the cache of the running requests, the card's memory that holds their tokens, stayed nearly empty in the runs | `max-num-seqs` in `serving/vllm.yaml`, kept below `max-num-queued-reqs`, which a test checks. The Helm sample takes the same value, and `tests/test_helm_values_sample.py` fails when the two differ |
| A request past the cap gets HTTP 503 | Requests in flight on the one replica, past 64, in a burst or sustained | `ask` raises `ServerFull`. Some rejections come as an error event in a stream that began with HTTP 200, so a count of 503 statuses misses them | Replicas of the engine, one card each, behind a router that sends each request to one of them. Each replica keeps its own cap and still answers 503 when it is full | In front of the engine. On Kubernetes, vLLM's Helm chart `vllm-stack` runs the replicas behind its router, and `docs/reference/helm-values-sample.yaml` holds a sample values file for it, not run |
| One caller's requests fill the cap for all | Callers, who share one key and one first-come, first-served queue | Every caller gets `ServerFull`, and nothing shows whose requests fill the engine. A caller that does not use `ask` has no deadline, and the OpenAI SDK by default retries a 503 into the full server | Keys per caller, rate limits and a deadline kept by the server. Priorities where some callers must go first | A gateway in front of the engine. Priorities: `--scheduling-policy priority` in `serving/vllm.yaml`, and a priority on each request in `ask` |
| The settings no longer fit the load | Prompt and output length, past the 512 tokens in and 128 out of the runs | The time to the first token and `DeadlineExceeded` rise before the cap is reached, since the cap counts requests and not their tokens | Run the measurements again with recorded real prompts as the load, and set the batch width, the tokens in one step and the cap from that run | The load swap point: `--dataset-name` and `--dataset-path` of `vllm bench serve`. Then `max-num-seqs`, `max-num-batched-tokens` and `max-num-queued-reqs` in `serving/vllm.yaml` |
| A request longer than the limit is not served | Prompt plus output, past 4096 tokens | The engine does not serve the request, at any load. Its answer was not recorded on the GPU; a 4xx reaches the caller as `RequestRefused` | A higher limit, then the runs again, since the limit sets how many requests fit | `max-model-len` in `serving/vllm.yaml`, and `maxModelLen` in the Helm sample |
| A fixed number of replicas does not follow the load | The gap between peak and quiet hours, once there are replicas | Waiting requests and 503s at the peak, idle cards at quiet hours. A new replica is not ready at once: on the L4 pod the engine took 35 to 85 seconds, the most on the first start, which downloads the model | Scaling on the engine's waiting count, with the threshold set from measurements on one replica. With 32 running, at most 32 wait on a replica, so a threshold of 32 or more is never reached. The sample's threshold of 8 is a placeholder | A controller that reads `/metrics`. In the Helm sample, the `keda` block, which needs KEDA, a Kubernetes add-on that scales on a metric, and the Prometheus operator in the cluster |
| The engine's load can no longer be read from one address | Replicas | `fetch_engine_load` and the probe `fill` read `/metrics` at one address and add only the engines of one process, so they show one replica at most | Prometheus, which collects metrics, scraping the `/metrics` of each replica, with dashboards and alerts. The probe run against one replica's own address | Prometheus on `/metrics`. In the Helm sample, `serviceMonitor` |
| A failed engine stays down until someone restarts it | Callers in flight on the replica, up to 64, and replicas, each of which can fail | Every caller in flight gets `EngineFailed` at once, and a new call gets 502 from RunPod's proxy. After the server process is killed, the engine's second process, `VLLM::EngineCore`, keeps the card's memory, so the engine cannot start again on that card | A restart policy or a supervisor that stops both processes before it starts the engine again | The start command in `serving/README.md` |
| The cache of the running requests fills | A larger model, a higher `max-model-len` or a wider batch | `cache_usage`, read from `vllm:kv_cache_usage_perc`, nears 1.0. The engine's log shows the same use every 10 seconds | `max-num-active-seqs`, left unset because the cache stayed nearly empty in the runs, or a card with more memory, then the runs again | `serving/vllm.yaml`, and the "Where the GPU is" swap point for the card |
| A second model has no place | Models served at once | One engine serves the one `model` in `serving/vllm.yaml` and takes 0.90 of the card's memory. `served_model` returns the first name in `/v1/models`, and the commands `ask` and `fill` use it | One engine per model, on its own card. Callers name the model on each request, which `ask` already takes | In front of the engine, as for replicas, and `command_line.py`, where the commands call `served_model` |

The first break comes with a burst of more than 32 requests at once: the extra requests
wait in the queue, and past 64 in flight the next gets HTTP 503. The fixes that are a
setting in `serving/vllm.yaml` are the batch width, the tokens in one step, the cap, the
length limit, `max-num-active-seqs` and the scheduling policy for priorities. The
replicas, their scaling, the gateway, Prometheus and a second model are outside the
engine, and the restart is in the start command. The code changes are a priority on each
request in `ask` and a model named by the commands in `command_line.py`.

## Areas

- Caller and probe: the modules, the types, the functions and the rules the tests
  check. `docs/spec/caller-and-probe.md`.
- GPU session: the settings and their reasons, the runs, the drills and what is checked
  on the first session. `docs/spec/gpu-session.md`. The results of the first session
  are in `docs/what-the-run-showed.md`.
