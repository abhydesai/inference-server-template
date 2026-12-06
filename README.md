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

## Status

The engine's settings file, the caller, the probe and the commands are built and
tested without a GPU. `serving/README.md` holds the steps to start the engine and to
measure it. They were run on a rented GPU, and `docs/what-the-run-showed.md` holds
the results. `docs/SPEC.md` describes what is built, and
`docs/work/build-the-template.md` holds the build steps. This README gains the
commands and the setup in the last build step.

## Change the template

`uv sync` installs the tools, and `uv run lefthook install` sets up the pre-commit
hook. `npm run check` runs the formatter check, the linter, the type checker, the
secrets scan and the tests. It needs Node.js and
[gitleaks](https://github.com/gitleaks/gitleaks) as well as uv. `AGENTS.md` says how to
work in the repo.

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
| `docs/work/build-the-template.md` | The build steps |
| `serving/vllm.yaml` | The engine's settings, with a reason above each option |
| `inference_client/ask_the_engine.py` | `ask`: one chat request with a deadline, and the named failures |
| `inference_client/engine_metrics.py` | The engine's running and waiting requests, read from `/metrics` |
| `inference_client/fill_the_server.py` | The probe that fills the server and records what the next request gets |
| `inference_client/command_line.py` | `ask` and `fill` as commands |
| `tests/` | The tests |
| `package.json`, `pyproject.toml`, `lefthook.yml`, `.gitleaks.toml` | The checks and the pre-commit hook |
| `.github/workflows/ci.yaml` | The `check` job, which runs `npm run check` on every push |
| `.github/workflows/review-pull-requests.yaml`, `.ai-code-review.toml` | The review of each pull request by `ai-code-review`, and its settings |
| `.claude/settings.json` | The hooks for Claude Code: the checks at the end of a turn, and no edits to `.env` |
| `.env.example` | The names of what the caller reads from the environment |
| `CHANGELOG.md` | What changed in each version |
| `LICENSE` | The MIT license |
