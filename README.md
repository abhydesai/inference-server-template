# Inference server template

A small project to start from when serving a language model on a GPU with batching. It
runs one small open model behind [vLLM](https://github.com/vllm-project/vllm), an
open-source serving engine, and holds what a person needs around the engine to set it,
call it and measure it.

An inference server with batching takes requests from many callers and groups them, so
that the GPU does more work per second, at some cost in how long each caller waits.
This project does not write that server: vLLM already queues requests, forms the
batches, runs the model and sends each result back to its caller. The project sets
vLLM's options deliberately, with a reason for each, and shows with numbers from a real
run what the settings trade.

It is a template, not a finished product. It builds the least that makes the system
work, puts each part that differs between uses behind a swap point, and lists what it
leaves out and where each would attach.

## What it does

- **Engine settings with reasons.** One settings file for vLLM, with the reason for each
  option written above it.
- **Start steps** for Docker and for a rented GPU on RunPod, with the image pinned to a
  release.
- **A cap on requests in flight.** A request past the cap gets HTTP 503.
- **A Python caller.** `ask` sends one chat request through the OpenAI SDK with a
  deadline, and turns what can go wrong into four named failures: server full, deadline
  passed, engine failed and request refused.
- **Measurements.** Latency and throughput runs with vLLM's load tool, and a probe that
  fills the server and records what the next request gets. The results from a run on an
  NVIDIA L4 are committed.
- **Drills.** A deadline that passes, and the engine stopped with requests in flight.

It writes no batcher of its own; batching stays in vLLM. It runs one model on one GPU,
with no balancer and no scaling with load. The full list of what is left out is in the
["Not built" table of `docs/SPEC.md`](docs/SPEC.md#not-built-and-where-each-attaches).

## What was run

The steps of "Start the engine" and "Call the engine" below were run from a fresh
clone of this repo on a RunPod pod with one NVIDIA L4, and the measurements on an
earlier pod of the same kind. The Docker command in `serving/README.md` is written
from vLLM's Dockerfile and was not run.

## How it works

![The caller, the engine on the GPU pod, and the two measurements](docs/images/architecture.svg)

A caller reaches the engine directly over HTTP, through a small Python function built
on the OpenAI SDK. The engine rejects a request when its cap on requests in flight is
reached, and otherwise adds the request to the batch that is running. The function
gives each request a deadline and turns what can happen to it into four named failures:
the server is full, the deadline passed, the engine failed, or the request was refused.

Latency and throughput are measured with vLLM's own load tool. A short probe fills the
server and records what the next caller gets.

Each part is described in `docs/SPEC.md`.

## Start the engine

What is needed: [uv](https://docs.astral.sh/uv/), `jq`, `curl` and `openssl` on the
machine with the repo, and a RunPod account with an API key that can create pods and
an SSH public key registered in its settings. The pod is paid by the hour.

1. Install the caller's packages, in the repo's folder:

   ```sh
   uv sync
   ```

2. Make up a key for the engine and put it in `.env`, which is git-ignored:

   ```sh
   cp .env.example .env
   sed -i.bak "s/^INFERENCE_API_KEY=.*/INFERENCE_API_KEY=$(openssl rand -hex 32)/" .env
   rm .env.bak
   set -a; source .env; set +a
   ```

3. Create the pod and start the engine with `serving/vllm.yaml`, by the three steps
   of ["Start the engine on RunPod" in `serving/README.md`](serving/README.md#start-the-engine-on-runpod).
   The same file has the command for a machine with Docker.
4. Put the engine's address in `.env` as `INFERENCE_BASE_URL`, which is
   `https://<pod-id>-8000.proxy.runpod.net`, and load the file again:

   ```sh
   set -a; source .env; set +a
   ```

The pod costs money until it is terminated.
["Stop the pod" in `serving/README.md`](serving/README.md#stop-the-pod) says how.

## Call the engine

From the command line:

```sh
uv run python -m inference_client ask "What is continuous batching?"
```

The command waits until the engine is ready, then prints the answer.

From Python, `ask` sends one prompt with a deadline. It returns an `Answer`, or raises
one of the four named failures:

```python
import asyncio
import os

from inference_client.ask_the_engine import InferenceError, ask, connect, served_model


async def main() -> None:
    base_url = os.environ["INFERENCE_BASE_URL"]
    async with connect(base_url, os.environ["INFERENCE_API_KEY"]) as client:
        model = await served_model(client)
        try:
            answer = await ask(
                client,
                model,
                "What is continuous batching?",
                max_output_tokens=256,
                deadline_seconds=30.0,
            )
        except InferenceError as failure:
            # ServerFull, DeadlineExceeded, EngineFailed or RequestRefused.
            print(type(failure).__name__, failure)
            return
        print(answer.text)
        print(answer.seconds_to_first_token, answer.seconds_total)


asyncio.run(main())
```

`ask` does not retry. `docs/spec/caller-and-probe.md` says what raises each failure.

## Measure the engine

`serving/README.md` holds the commands, and `docs/what-the-run-showed.md` holds the
results of the session on an L4.

| Measurement | What it does | Where the command is |
|---|---|---|
| The latency and throughput runs | vLLM's load tool, `vllm bench serve`, sends the same load to the engine started four times, with one option changed each time | ["The latency and throughput runs"](serving/README.md#the-latency-and-throughput-runs) |
| The probe | `python -m inference_client fill` holds the server at its cap and records what one more request gets | ["The probe: a full server"](serving/README.md#the-probe-a-full-server) |
| The drills | A deadline that passes, and the engine killed with requests in flight | ["The drills"](serving/README.md#the-drills) |

The four runs on the L4, under the same load:

| Run | Requests in one batch, at most | Output tokens per second | Whole request, median (s) | Between tokens, median (ms) |
|---|---|---|---|---|
| `seqs-1` | 1 | 73 | 112.89 | **13.5** |
| `seqs-8` | 8 | 491 | 16.69 | 14.4 |
| `seqs-32`, the settings file as it is | 32 | **1290** | **6.33** | 17.5 |
| `tokens-8192`, a larger step | 32 | 1264 | 6.46 | 17.4 |

<sub>Bold marks the best number in each column.</sub><br>
<sub>The numbers are from `results/<run>.json`. Each run was made once.</sub>

Batching gives the throughput: with 32 requests in a batch the engine produced 1290
output tokens per second, against 73 with one request at a time, and the median time
between a caller's tokens rose from 13.5 to 17.5 milliseconds.

## Swap points

A swap point is a part with one built choice that someone starting from the template is
likely to replace.

| Swap point | What is built |
|---|---|
| The engine | vLLM, release v0.34.0 |
| The model | `Qwen/Qwen2.5-1.5B-Instruct` |
| Where the GPU is | A RunPod pod with one NVIDIA card of 24 GB |
| The load | The made-up prompts of vLLM's load tool |

What the template leaves out, such as a deadline kept by the server and more than one
replica, is listed with where each would attach in the
["Not built" table of `docs/SPEC.md`](docs/SPEC.md#not-built-and-where-each-attaches).

## At scale

The template runs one replica of the engine on one card, so the first break comes with a
burst of more than 32 requests at once: the extra requests wait in the engine's queue,
and past 64 in flight the next one gets HTTP 503. The breaks that follow, as callers,
prompt length, replicas and models grow, are listed in order with their fix and where it
attaches in
["At scale" in `docs/SPEC.md`](docs/SPEC.md#at-scale-what-breaks-first-and-where-the-fix-attaches).

## Change the template

`uv sync` installs the tools, and `uv run lefthook install` sets up the pre-commit
hook. `npm run check` runs the formatter check, the linter, the type checker, the
secrets scan and the tests. It needs Node.js and
[gitleaks](https://github.com/gitleaks/gitleaks) as well as uv. `AGENTS.md` says how to
work in the repo.

## Files

| File | What it holds |
|---|---|
| `AGENTS.md` | How to work in this repo |
| `docs/SPEC.md` | How the system works, what is built and what is not |
| `docs/spec/caller-and-probe.md` | The Python modules, the types, the functions and the rules the tests check |
| `docs/spec/gpu-session.md` | The engine's settings and their reasons, the runs and the drills on a GPU |
| `docs/what-the-run-showed.md` | The results of the runs, the probe and the drills on a GPU |
| `results/` | The saved results of the load tool and the probe's report |
| `docs/DECISIONS.md` | What was chosen and what was turned down |
| `docs/TECH_STACK.md` | The main technology choices |
| `docs/reference/` | A sample values file for vLLM's Helm chart, for reference and not run |
| `serving/vllm.yaml` | The engine's settings, with a reason above each option |
| `serving/README.md` | The steps to start the engine in Docker and on RunPod, and the commands of the runs, the probe and the drills |
| `inference_client/ask_the_engine.py` | `ask`: one chat request with a deadline, and the named failures |
| `inference_client/engine_metrics.py` | The engine's running and waiting requests, read from `/metrics` |
| `inference_client/fill_the_server.py` | The probe that fills the server and records what the next request gets |
| `inference_client/command_line.py` | `ask` and `fill` as commands |
| `tests/` | The tests |
| `package.json`, `pyproject.toml`, `lefthook.yml`, `.gitleaks.toml` | The checks and the pre-commit hook |
| `.github/workflows/ci.yaml` | The `check` job, which runs `npm run check` on every push |
| `.ai-code-review.toml` | The settings of the review run by hand, as `docs/agents/REVIEW.md` describes |
| `.claude/settings.json` | The hooks for Claude Code: the checks at the end of a turn, and no edits to `.env` |
| `.env.example` | The names of what the caller reads from the environment |
| `CHANGELOG.md` | What changed in each version |
| `LICENSE` | The MIT license |
