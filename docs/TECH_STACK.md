# Tech stack

The main technology choices for this repo: one line per choice, saying what it is and why
it was chosen, for example the language and framework of the frontend and of the backend,
the database, and where the app is hosted. The dependency files list every package, so
this file lists only the choices a change should not go against. The test, lint and format
tools are in `docs/agents/CHECKS.md`.

Update it in the same change that adds or replaces a choice.

## Choices

- vLLM, release v0.34.0, as the serving engine, from the official image
  `vllm/vllm-openai`. It queues, batches, runs the model and answers over an
  OpenAI-compatible HTTP interface.
- `Qwen/Qwen2.5-1.5B-Instruct` as the model. It is open, under the Apache 2.0 licence,
  needs no access request, and is small enough to leave most of a 24 GB card for the
  running requests.
- A RunPod pod with one NVIDIA card of 24 GB for the runs on a GPU. vLLM's GPU backend
  needs an NVIDIA card, and the pod is rented by the hour.
- Python 3.12 for the caller and the probe.
- The OpenAI SDK for Python, version 3, as the HTTP client. It is the client a production caller of
  an OpenAI-compatible server uses, and it takes the engine's address in place of
  OpenAI's.
- `vllm bench serve`, vLLM's own load tool, for latency and throughput. The project
  writes no load generator.
- `prometheus-client` for its parser of the `/metrics` text.
- No server, queue or proxy of the project's own. Callers reach the engine directly.
- `uv` to run the commands and the tests. It is the Python tool in
  `docs/agents/CHECKS.md`.
- pytest, `ruff` and `ty` for the checks, as `docs/agents/CHECKS.md` gives for a Python
  backend. This repo has no frontend, so it sets up only that half.
- `npm run check` to run the checks, with `lefthook` for the pre-commit hook, as
  `docs/agents/CHECKS.md` names them. Node.js is needed for the checks only.
