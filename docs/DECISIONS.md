# Decisions

A dated log of decisions about this repo: what was chosen, and what was turned down or not
built.

## Keeping this log

- Add an entry when the user decides for or against something that someone might later
  question or redo, for example a feature that was considered and not built. Leave out
  routine implementation detail.
- Add new entries at the end. Don't edit old entries. To reverse a decision, add a new
  entry that names the one it replaces.
- Before proposing a new approach or feature, search this file for an earlier decision on
  it.
- When this file gets long, move the older entries to `docs/decisions/` and link to them
  from here.

## Entry format

```markdown
### YYYY-MM-DD: the decision in one sentence

- Why: the reason, in a sentence or two.
- Rejected or not built: what was turned down, and why.
```

## Log

### 2026-12-05: the server is vLLM, and no batcher is written by hand

- Why: a team that serves a model in production uses a serving engine, which already
  queues, batches and returns results. The project is what is needed around the engine.
- Rejected or not built: a queue with a cap and a batcher that closes a batch at a
  maximum size or a maximum wait, written in Python. Also a batcher shown beside the
  engine as an example.

### 2026-12-05: where a production team uses an existing tool, the project uses it too

- Why: the template is meant to be started from for real use, so its parts are the ones
  a team would run.
- Rejected or not built: a load generator of the project's own, which two of the four
  draft specs wrote. Latency and throughput are measured with `vllm bench serve`.

### 2026-12-05: the runs on a GPU are done on a rented RunPod pod

- Why: vLLM's GPU backend needs an NVIDIA card, and the machine the project is
  developed on has none.
- Rejected or not built: vLLM's CPU build on a Mac, and the community plugin that runs
  vLLM on an Apple GPU. Their numbers would not resemble a deployment on an NVIDIA
  card.

### 2026-12-05: the caller is built on the OpenAI SDK

- Why: it follows from the decision to use what a production team uses. A caller of an
  OpenAI-compatible server uses the SDK with the server's address.
- Rejected or not built: an HTTP client written by hand, which all four draft specs wrote.

### 2026-12-05: callers reach the engine directly, and the deadline is kept by the caller

- Why: vLLM has no option for a deadline per request, and it cancels a request whose
  caller disconnects. A proxy of the project's own would be a second server to run for
  one function.
- Rejected or not built: a proxy in front of the engine that enforces a deadline. A
  deadline kept by the server is listed under "Not built" in `docs/SPEC.md`, attached
  to a gateway.

### 2026-12-05: a rejected request is not retried

- Why: a retry into a full server adds load, and when to try again differs by use. The
  OpenAI SDK retries a 503 by default, so the caller turns that off.
- Rejected or not built: retries with backoff in the caller.

### 2026-12-05: the cap is on the number of requests, in one settings file

- Why: one rule for rejection is easier to reason about and to probe than two. One file
  keeps one set of reasons, and each run changes one option on the command line.
- Rejected or not built: the cap by prompt tokens, `--max-num-queued-tokens`, set
  beside it. A settings file per run.

### 2026-12-05: the caller streams the answer

- Why: a production chat caller streams, and the time to the first token exists only
  for a streamed answer.
- Rejected or not built: a caller that waits for the whole answer, which three of the four
  draft specs wrote.

### 2026-12-05: the template runs one replica, with a sample Helm values file for reference

- Why: the engine's container is the unit a team replicates and scales, and its
  measurements on one replica come before any scaling threshold. A reader who deploys
  on Kubernetes still needs to see where the settings go, so `docs/reference/` holds a
  sample values file for vLLM's own Helm chart, `vllm-stack`.
- Rejected or not built: an autoscaled deployment that is built and run, which needs a
  Kubernetes cluster with GPU nodes. A Helm chart of the project's own, since vLLM
  publishes one.

### 2026-12-05: the review runs by hand, not from a workflow on each pull request

- Why: a repo made from the template inherits the workflow, and without the two model
  keys in its Actions secrets the review fails on the first pull request. The review
  by hand in `docs/agents/REVIEW.md` is the one path.
- Rejected or not built: keeping the workflow; a guard that skips the review when the
  keys are missing.

### 2026-12-06: Add the community files from agent-repo-template 2026-12-06.1

- Why: the repo is public, and GitHub's Community standards checklist looks for a code of
  conduct, a contributing guide, a security policy, issue templates and a pull request
  template. All five were added; security reports go through GitHub's private
  vulnerability reporting.
- Rejected or not built: an email or forwarding address for reports, since the maintainer
  is one person; the Contributor Covenant, whose promise to investigate every report one
  person cannot keep.
