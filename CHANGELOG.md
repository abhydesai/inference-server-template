# Changelog

What changed in each version of the template, for someone who started from an earlier
one. Add an entry when a change is one a user of the template would notice.

A version is named by its date and is a git tag of the same name. A second version on
the same day adds a number, as in `2026-12-04.1`.

## Unreleased

- An "At scale" section in `docs/SPEC.md`, with a short one in the README: what
  breaks first as the server grows, the sign of it, and where each fix attaches.
- A code of conduct, a contributing guide, a security policy, issue forms and a pull
  request template, from agent-repo-template 2026-12-06.1.

## 2026-12-05.1

- The review workflow, `.github/workflows/review-pull-requests.yaml`, is removed. A
  pull request is reviewed by hand before the merge, as `docs/agents/REVIEW.md`
  describes.

## 2026-12-05

- The engine's settings file, `serving/vllm.yaml`.
- The caller, `inference_client/ask_the_engine.py`: `ask` sends one chat request with
  a deadline and raises a named failure when no answer comes.
- The probe, `inference_client/fill_the_server.py`, which fills the server to its cap
  and reports what the next request gets, and the reader of the engine's `/metrics`.
- The commands `python -m inference_client ask` and `fill`.
- The start steps for Docker and for RunPod, and the commands of the runs, the probe
  and the drills, in `serving/README.md`.
- The results of the first session on a GPU, in `results/`, and what they showed, in
  `docs/what-the-run-showed.md`.
- `ask` raises `ServerFull` for a rejection the engine sends inside a stream.
- A sample values file for vLLM's Helm chart, in `docs/reference/`, for reference.
- The README: how to start the engine, how to call it and how to measure it.
