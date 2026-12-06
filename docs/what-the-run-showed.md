# What the run showed

The measurements made on a GPU with the engine's settings file, `serving/vllm.yaml`:
four latency and throughput runs, a probe of a full server, and two drills.
`docs/spec/gpu-session.md` describes each of them, and `serving/README.md` holds the
commands.

The runs support the settings file as it is, so its values did not change. Batching
is what gives the throughput: with 32 requests in a batch the engine produced 1290
output tokens per second, against 73 with one request at a time, and the median time
between a caller's tokens rose from 13.5 to 17.5 milliseconds. A larger step changed
little. A full server rejected the next request with HTTP 503 in 0.21 seconds.

The real engine behaved differently from the project's documents in three ways, and
the documents are corrected: a rejection can arrive inside a stream that began with
HTTP 200, the engine's count of aborted requests does not rise when it cancels a
request, and killing the engine's server process leaves a second process holding the
card's memory.

## The session

| | |
|---|---|
| Date | Dec 5 2026, Pacific time. The saved results carry the UTC date, Dec 6 |
| Card | One NVIDIA L4 with 23034 MiB, on a RunPod pod in the secure cloud |
| Image | `vllm/vllm-openai:v0.34.0` |
| Model | `Qwen/Qwen2.5-1.5B-Instruct`, 2.98 GiB on the card |
| Cache of the running requests | 16.66 GiB, which holds 606,208 tokens |
| Time until the engine was ready | 85 seconds on the first start, which downloads the model, and 35 to 65 seconds on the later ones |
| Time the pod ran | 38 minutes |
| Price of the pod | $0.69 an hour |
| Cost | $0.43 |

<sub>The cost is the time the pod ran at its price.</sub>

## The latency and throughput runs

Each run started the engine again with one option changed on the command line, and
with the cap on requests in flight raised to 256, so that nothing was rejected. The
load tool, `vllm bench serve`, ran inside the pod, so RunPod's proxy is not in the
numbers. The load was the same in every run:

| | |
|---|---|
| Requests | 512 |
| Requests at once | 64 |
| Prompt | 512 made-up tokens |
| Output | 128 tokens, with `--ignore-eos` so that no request ends earlier |

Every run completed all 512 requests, and none failed.

| Run | Option changed | Seconds | Requests per second | Output tokens per second | First token, median (s) | First token, p99 (s) | Between tokens, median (ms) | Between tokens, p99 (ms) | Whole request, median (s) | Whole request, p99 (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| `seqs-1` | `--max-num-seqs 1` | 903.0 | 0.57 | 73 | 111.17 | 111.21 | **13.5** | **14.2** | 112.89 | 112.93 |
| `seqs-8` | `--max-num-seqs 8` | 133.5 | 3.83 | 491 | 14.73 | 14.85 | 14.4 | 45.4 | 16.69 | 16.74 |
| `seqs-32` | none | **50.8** | **10.08** | **1290** | **3.37** | **4.18** | 17.5 | 120.6 | **6.33** | 7.05 |
| `tokens-8192` | `--max-num-batched-tokens 8192` | 51.9 | 9.87 | 1264 | 3.94 | 4.28 | 17.4 | 211.9 | 6.46 | **6.79** |

<sub>Bold marks the best number in each column.</sub><br>
<sub>The numbers are from `results/<run>.json`: `duration`, `request_throughput`, `output_throughput`, and the `median_` and `p99_` values of `ttft_ms`, `itl_ms` and `e2el_ms`.</sub><br>
<sub>"First token" is the time from sending a request to its first token, and includes the wait in the engine's queue. "p99" is the 99th percentile.</sub><br>
<sub>Each run was made once, so a small difference between two runs is not separated from the variance between runs.</sub>

The file as it is, `seqs-32`, gave the most throughput and the shortest wait: 1290
output tokens per second and a median whole request of 6.33 seconds. With one request
at a time, `seqs-1`, the engine produced 73 tokens per second and the median request
took 112.89 seconds, nearly all of it in the queue: the first token came after 111.17
seconds. What a caller pays for the batch is the time between its tokens, which was
13.5 milliseconds at the median in `seqs-1` and 17.5 in `seqs-32`, and 14.2 against
120.6 at the 99th percentile.

The larger step, `tokens-8192`, gave about the same throughput as `seqs-32`, 1264
against 1290 tokens per second, and a longer time between tokens at the 99th
percentile, 211.9 against 120.6 milliseconds. So `max-num-batched-tokens` stays at
2048.

The engine logs its running and waiting requests and the use of its cache every 10
seconds. The highest values it logged in each run:

| Run | Running | Waiting | Cache in use |
|---|---|---|---|
| `seqs-1` | 1 | 63 | 0.1% |
| `seqs-8` | 8 | 56 | 0.9% |
| `seqs-32` | 32 | 32 | 3.4% |
| `tokens-8192` | 32 | 32 | 3.1% |

<sub>Read from the engine's logs of the session, which are not kept in the repo.</sub>

With 32 requests running, the cache was at most 3.4% in use, so the cache does not
limit the batch with this model and this load, and `max-num-active-seqs` stays unset.
A batch wider than 32 was not run.

## The probe: a full server

`fill` ran from another machine, through RunPod's proxy, against the engine started
with the settings file as it is. The report is `results/full-server.json`.

| | |
|---|---|
| Cap on requests in flight | 64 |
| Holders sent | 72 |
| Highest running count | 32 |
| Highest waiting count | 32 |
| Status the extra request got | 503 |
| Seconds until it got it | 0.21 |
| Holders that ended with `ServerFull` | 8 |
| Holders still running when the probe ended | 64 |

<sub>A holder is a request with a long output, sent only to occupy the server.</sub>

At the cap of 64 the engine held 32 requests running and 32 waiting, and answered
the extra request with 503 in 0.21 seconds. The 8 holders beyond the cap ended with
`ServerFull`. The body of the 503 was:

```json
{"error":{"message":"The engine is currently busy and cannot accept new requests. Please try again later or on a different instance.","type":"Service Unavailable","param":null,"code":503}}
```

RunPod's proxy passed the status and the body through unchanged.

The engine rejects in two ways. A request that arrives at a full server gets HTTP
503. Of several streamed requests that arrive together at a full server, the engine
answers some with HTTP 200 and then sends one error event in the stream, with the
code 503 and the same message. `ask` named that second kind `EngineFailed` when the
session began. It now raises `ServerFull` for both.

## The drill: a deadline that passes

`ask` was called on an idle engine for a long answer with a deadline of 2 seconds. It
printed `DeadlineExceeded`. At the first reading of `/metrics` after it, the engine's
running count was back at zero, so the engine cancels a running request whose caller
has disconnected. When the probe ended it closed the connections of its holders,
running and waiting, and both counts fell to zero in the same way.

The count `vllm:request_success_total` with `finished_reason="abort"` did not rise,
after the drill or after the probe. The running and waiting counts show a cancelled
request, and the abort count does not.

The first session did not time how soon the running count falls. The drill was run
three more times on the second pod, described at the end of this page, with a reading
of `/metrics` sent every 0.1 seconds through RunPod's proxy.

| Drill | Last reading with one request running, received (s) | First reading with none running, received (s) | Abort count after |
|---|---|---|---|
| 1 | 0.21 | 0.33 | 0 |
| 2 | 0.29 | 0.42 | 0 |
| 3 | 0.30 | 0.41 | 0 |

<sub>The seconds are counted from the moment `ask` raised `DeadlineExceeded`.</sub><br>
<sub>A reading took about 0.4 seconds from sending to arrival, so it shows the count at some moment in that time before it was received.</sub>

In each drill the running count was at zero in a reading received at most 0.42
seconds after `ask` raised `DeadlineExceeded`, and the abort count stayed at 0. The
readings cannot place the cancel more closely than that.

## The drill: the engine stopped

Four calls of `ask` for a long answer were in flight through RunPod's proxy when the
engine's server process was killed in the pod with `pkill -KILL -f "vllm serve"`. The
kill was sent over SSH, and the command took 2.45 seconds to return.

| Caller | What `ask` gave | Seconds from the kill command's return |
|---|---|---|
| 1 | `EngineFailed`, no status, "Connection error." | 0.01 after |
| 2 | `EngineFailed`, no status, "Connection error." | 0.01 after |
| 3 | `EngineFailed`, no status, "Connection error." | 0.00 |
| 4 | An answer with the finish reason `stop` | 0.29 before |
| A new call after the kill | `EngineFailed`, status 502 | 0.74 after it was sent |
| The engine's second process, a minute after the kill | Still running, holding 20094 MiB of the card | |

Three callers lost their connection and got `EngineFailed` as the kill landed, with
none waiting for its deadline. The fourth had ended by itself, with the finish reason
`stop`, 0.29 seconds before the kill command returned. A new call got `EngineFailed`
with the status 502 from RunPod's proxy in 0.74 seconds.

The kill left one process of the engine alive. vLLM runs the model in a process of
its own, named `VLLM::EngineCore`, beside the server process that `vllm serve`
starts. A minute after the kill that second process was still running and held
20094 MiB of the card, with nothing listening on the port. The engine cannot be
started again on that card until this process is stopped as well.

## Checked on the first session

The items `docs/spec/gpu-session.md` lists as not settled by the documentation, and
what the pod showed for each.

| Item | What the session showed |
|---|---|
| How a RunPod pod from the vLLM image is started with the settings file | The image's entrypoint is `vllm serve`, and RunPod's start command replaces only what follows it. The pod was created through RunPod's API with the entrypoint replaced, so that the container starts an SSH server and waits, and the engine is started by hand. The image has no git, so the settings file was copied in with `scp`. `serving/README.md` has the steps |
| Whether `model` is accepted as a key in the settings file | It is |
| Whether `max-num-batched-tokens` must be at least `max-model-len` | It need not be. The engine started with 2048 against 4096, and the three runs with those values completed every request |
| The options of `vllm bench serve` | `--base-url`, `--max-concurrency`, `--save-result`, `--result-dir` and `--result-filename` exist as written. The key is read from the environment variable `OPENAI_API_KEY` |
| The body of the 503, and whether RunPod's proxy passes it through | The body is under "The probe" above. The proxy passed the status and the body through unchanged |
| Whether a disconnect cancels a request that is running, and one that is waiting | It cancels both |
| That `/metrics` shows `vllm:request_success_total` | It does, with the label `finished_reason`. The names of the running count, the waiting count and the cache's use are also as read from the source. The engine has one more metric whose name begins with the waiting count's name, `vllm:num_requests_waiting_by_reason`. The reader takes a metric by its exact name, so it is not added to the waiting count |
| Whether the stream's last chunk carries the token counts | It does |
| What a caller in flight receives when the engine stops | A lost connection, which `ask` raises as `EngineFailed` with no status |

Three more things the session showed:

- `/v1/models` without the key answers 401. `/health` and `/metrics` answer 200
  without it.
- The engine takes its sampling defaults from the model's `generation_config.json`,
  and logs a warning that says so. With them the model often ends an answer early,
  which is why the load uses `--ignore-eos`.
- A shell opened over SSH does not have the pod's environment variables, so the
  engine's key is not in it. The container's start command writes the variables to a
  file that the shell reads.

## The README's steps on a second pod

The steps of "Start the engine" and "Call the engine" in the repo's `README.md` were
followed on a fresh clone and a new pod, with the pod created by the command of
`serving/README.md` as it is written.

| | |
|---|---|
| Date | Dec 5 2026, Pacific time |
| Card | One NVIDIA L4, on a RunPod pod in the secure cloud |
| What the steps gave | One answer from `ask` on the command line, and one from the README's Python example |
| Time until the engine was ready | 70 seconds on its first start |
| Time the pod ran | 6 minutes |
| Cost | $0.07 |

<sub>The cost is the time the pod ran at $0.69 an hour.</sub>

The steps gave an answer with no step added. The three timed deadline drills above
were run on this pod.
