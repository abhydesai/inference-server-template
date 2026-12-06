# Changelog

What changed in each version of the template, for someone who started from an earlier
one. Add an entry when a change is one a user of the template would notice.

A version is named by its date and is a git tag of the same name. A second version on
the same day adds a number, as in `2026-12-04.1`.

## Unreleased

- The engine's settings file, `serving/vllm.yaml`.
- The caller, `inference_client/ask_the_engine.py`: `ask` sends one chat request with
  a deadline and raises a named failure when no answer comes.
