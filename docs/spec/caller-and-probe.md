# Caller and probe

The Python code of the project: the modules, the types, the functions and the rules the
tests check. `docs/SPEC.md` is the overview.

All of it runs on a machine with no GPU and without vLLM installed. The tests give the
OpenAI SDK an HTTP transport that answers from a script written in the test, so no test
opens a connection. `tests/scripted_engine.py` holds that made-up engine.

## Modules

The package is `inference_client`.

| Module | What it holds |
|---|---|
| `ask_the_engine.py` | `connect`, `ask`, `Answer` and the named failures |
| `engine_metrics.py` | The engine's running and waiting requests, read from the text of `/metrics`. The only module that holds vLLM's metric names |
| `fill_the_server.py` | The probe that fills the server and records what the next request gets |
| `command_line.py`, `__main__.py` | `ask` and `fill` as commands |

## The caller

```python
@dataclass(frozen=True)
class Answer:
    text: str
    finish_reason: str
    prompt_tokens: int | None
    output_tokens: int | None
    seconds_to_first_token: float
    seconds_total: float


class InferenceError(Exception): ...


class ServerFull(InferenceError): ...  # the engine's cap rejected the request


class DeadlineExceeded(InferenceError): ...  # no complete answer by the deadline


class EngineFailed(InferenceError): ...  # another 5xx, or a lost connection


class RequestRefused(InferenceError): ...  # a 4xx or a redirect: the request is wrong


def connect(
    base_url: str, api_key: str, *, transport: AsyncBaseTransport | None = None
) -> AsyncOpenAI: ...


async def wait_until_ready(
    base_url: str,
    *,
    timeout_seconds: float,
    transport: AsyncBaseTransport | None = None,
) -> None: ...


async def served_model(client: AsyncOpenAI) -> str: ...


async def ask(
    client: AsyncOpenAI,
    model: str,
    prompt: str,
    *,
    max_output_tokens: int,
    deadline_seconds: float,
) -> Answer: ...
```

- `connect` returns the SDK's client for the engine's address, with the SDK's own
  retries set to zero. `ask` sets them to zero again for its own request, so rule 1
  holds for a client that `connect` did not make. The SDK retries a 503 by default,
  and a retry into a full server adds load and hides the rejection from the caller.
- The client does not follow redirects, since a followed redirect is a second request.
  A 3xx raises `RequestRefused`. `ask` cannot turn redirects off for one request, so a
  client that `connect` did not make must not follow them either.
- `transport` replaces the network. The tests pass one that answers from a script, and
  nothing else passes it.
- `wait_until_ready` asks `/health` until it answers 200, and raises `EngineFailed` when
  the time runs out.
- `served_model` reads the model's name from `/v1/models`, so the name is written only
  in the settings file.
- `ask` sends the prompt as one user message to `/v1/chat/completions` with streaming
  on, and asks for the token counts in the last chunk of the stream.
- The deadline is one clock over the whole call: connecting, waiting in the engine's
  queue, and reading the stream to its end. The SDK's own timeout is a limit on each
  wait for data, not on the whole call, so `ask` does not use it for the deadline.
- An `Answer` is returned only when the stream ended with a finish reason. A stream cut
  short raises `EngineFailed`, and the text received so far is dropped.
- Each failure keeps the HTTP status when there was one, and a short cause. The cause
  is the engine's message, cut to 200 characters and with the key removed.
- The SDK is version 3 and its HTTP library is `httpx2`. It raises its own connection
  error both for a connection that cannot be made and for one lost in the middle of a
  stream, so `ask` reads the SDK's errors only.

## The engine's load

```python
@dataclass(frozen=True)
class EngineLoad:
    running: float
    waiting: float
    cache_usage: float  # 1.0 is a full cache
    finished_by_reason: dict[str, float]  # stop, length, abort


def read_engine_load(metrics_text: str) -> EngineLoad: ...


async def fetch_engine_load(
    base_url: str, *, transport: AsyncBaseTransport | None = None
) -> EngineLoad: ...
```

The metric names are read from vLLM's source at the release v0.34.0:
`vllm:num_requests_running`, `vllm:num_requests_waiting`, `vllm:kv_cache_usage_perc`
and `vllm:request_success_total` with the label `finished_reason`. A metric has one
sample per engine in the process. The counts are added, and the cache's use is the
fullest one. `fetch_engine_load` raises `EngineFailed` when `/metrics` cannot be read,
or has no running or waiting count.

`running` and `waiting` are the engine's own counts of requests in the batch and in the
queue. They are how the deadline drill sees that the engine cancelled a request: the
running count falls back. The `abort` count of `finished_by_reason` does not rise on
the real engine when it cancels a request whose caller has disconnected.

The engine also has a metric named `vllm:num_requests_waiting_by_reason`. A metric is
taken by its exact name, so it is not added to the waiting count.

## The probe

`vllm bench serve` measures latency and throughput, and does not set out to fill the
server. The probe does that one thing.

```python
@dataclass(frozen=True)
class FullServerReport:
    cap: int
    cap_reached: bool
    peak_running: float
    peak_waiting: float
    extra_status: int | None
    extra_seconds: float | None
    extra_body: str | None
    holder_outcomes: dict[str, int]


async def fill_the_server(
    client: AsyncOpenAI,
    base_url: str,
    model: str,
    *,
    cap: int,
    holders: int,
    transport: AsyncBaseTransport | None = None,
) -> FullServerReport: ...
```

A holder is a request with a long output, sent only to occupy the server. The probe
starts more holders than the cap, reads the engine's load until running plus waiting
reaches the cap, and then sends one extra request. The report holds what that request
got back: the status, the body and how long the answer took. `holder_outcomes` counts
the holders by how each ended: `Answer`, the name of a named failure, or
`StillRunning` for a holder the probe cancelled when it ended. The body is cut to 500
characters, with the key removed. The extra request is not streamed, asks for one
token and is not retried. It has a deadline of 30 seconds. When no answer arrives by
then, the report has no status, and its body says so.

## Commands

```
uv run python -m inference_client ask "<prompt>"
uv run python -m inference_client fill --cap 64
```

`ask` takes `--max-output-tokens` (256) and `--deadline-seconds` (30). `fill` takes
`--holders`, which is the cap plus 8 when left out. Both commands first wait up to five
minutes for the engine to be ready.

Both read `INFERENCE_BASE_URL` and `INFERENCE_API_KEY` from the environment. `ask`
prints the answer's text, or the failure's name and cause on standard error with a
non-zero exit. `fill` prints the report.

## Rules

Each rule is a test on made-up data.

1. For one call of `ask` the engine receives one request, whatever it answers.
2. An HTTP 503 raises `ServerFull`. So does an error event with the code 503 inside a
   stream that began with HTTP 200, which the engine sends to some of the requests
   that arrive together at a full server. That failure has no status, since the HTTP
   status was 200.
3. When the engine does not answer, `ask` raises `DeadlineExceeded` within the deadline
   plus a small margin, and the connection is closed.
4. When the stream starts and then stalls past the deadline, `ask` raises
   `DeadlineExceeded` and returns no text.
5. Another 5xx, a connection that drops, and a stream that ends with no finish reason
   each raise `EngineFailed`. A 4xx or a 3xx raises `RequestRefused`.
6. Two calls whose answers arrive in the opposite order each return their own text.
7. An `Answer` has the chunks of its stream joined in order, and its time to the first
   token is at most its total time.
8. `read_engine_load` reads a made-up metrics text with labels, comments and other
   metrics in it, and raises when the running or the waiting count is missing.
9. `fill_the_server` reports the extra request only after it has seen running plus
   waiting reach the cap. When the holders finish before that, the report says the cap
   was not reached.
10. The key appears in no failure's message and in no report.
11. `serving/vllm.yaml` has a comment above every option, has no key in it, and its cap
    on requests in flight is above its `max-num-seqs`.
12. No module of the package imports `vllm`.
