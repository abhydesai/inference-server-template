# Changelog

What changed in each version of the template, for someone who started from an earlier
one. Add an entry when a change is one a user of the template would notice.

A version is named by its date and is a git tag of the same name. A second version on
the same day adds a number, as in `2026-12-04.1`.

## Unreleased

- The engine's settings file, `serving/vllm.yaml`.
- The caller, `inference_client/ask_the_engine.py`: `ask` sends one chat request with
  a deadline and raises a named failure when no answer comes.
- The probe, `inference_client/fill_the_server.py`, which fills the server to its cap
  and reports what the next request gets, and the reader of the engine's `/metrics`.
- The commands `python -m inference_client ask` and `fill`.
