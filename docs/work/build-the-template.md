# Build the template

Status: in progress

## What and why

Build what `docs/SPEC.md`, `docs/spec/caller-and-probe.md` and
`docs/spec/gpu-session.md` describe. Nothing exists yet beyond the documents and the
architecture diagram.

## Spec

`docs/SPEC.md` and the two files in `docs/spec/`. The rule numbers below are the ones
in `docs/spec/caller-and-probe.md`.

## Plan

Each step ends with `npm run check` passing. Each stage is one pull request, with a
review before its merge.

Stage 1

- [x] 1. Checks, hooks and CI as `docs/agents/CHECKS.md` describes, for the Python half
      only, with the agent hooks for Claude Code. Proof: `npm run check` passes on a
      placeholder module and test, and the `check` job passes on GitHub. Then delete
      `docs/agents/START.md` and "Starting a new project" from `AGENTS.md`.

Stage 2

- [x] 2. `serving/vllm.yaml`, with the starting values and a reason above each option.
      Proof: rules 11 and 12.
- [x] 3. `ask_the_engine.py`. Proof: rules 1 to 7 and 10, with the OpenAI SDK given a
      transport that answers from a script in the test.

Stage 3

- [x] 4. `engine_metrics.py`. Proof: rule 8.
- [x] 5. `fill_the_server.py` and `command_line.py`. Proof: rules 9 and 10.

Stage 4

- [x] 6. `serving/README.md`: the start steps for Docker and for RunPod, the commands
      of each run, the probe and the drills, and stopping the pod. Proof: a read
      against `docs/spec/gpu-session.md`. Also
      `docs/reference/helm-values-sample.yaml`, a sample values file for vLLM's Helm
      chart `vllm-stack` with this project's engine settings, two or more replicas and
      scaling on the waiting requests, and a short `docs/reference/README.md` that
      says it was not run. Read the chart's `values.yaml` and schema at a pinned
      chart version before writing it. Proof: `helm template` renders the chart with
      the file, and the engine's options in it equal those in `serving/vllm.yaml`.
- [ ] 7. The GPU session, by hand. It is paid, so it waits on the user's word. Answer
      each item under "Checked on the first session", then the runs, the probe and the
      drills. Commit `results/` and `docs/what-the-run-showed.md`, and put the values
      the runs support into `serving/vllm.yaml`. Proof: every run of the spec has a row
      whose numbers are in the saved results, and `npm run check` still passes.

Stage 5

- [ ] 8. The README: how to start the engine, how to call it, how to measure it, the
      swap points and the files. The architecture diagram is checked against what was
      built. Proof: on a fresh clone and a new pod, the README's steps alone give one
      answer from the engine.

## Open questions

None for the user. What the documentation leaves open is listed under "Checked on the
first session" in `docs/spec/gpu-session.md`, and is answered in step 7.

## Notes for the next session

Steps 1 to 6 are built. Start at step 7, which waits on the user's word. The steps in
`serving/README.md` marked "to be checked" are corrected in that session.
