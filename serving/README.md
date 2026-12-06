# Start the engine and measure it

The steps to start vLLM with `serving/vllm.yaml`, in Docker and on a RunPod pod, and
the commands of the runs, the probe and the drills that `docs/spec/gpu-session.md`
describes.

These steps have not been run on a GPU yet. The commands are written from vLLM's
source and Dockerfile at the release v0.34.0. The steps marked "to be checked" are
the ones the first session on a pod settles, and this file is corrected then.

## What is needed

- A machine with an NVIDIA card of 24 GB: a RunPod pod, or any machine with Docker and
  the NVIDIA Container Toolkit.
- A key for the engine. Make one up, a long random string, and put it in the
  environment of both the engine and the caller as `INFERENCE_API_KEY`. The key is
  never written in `serving/vllm.yaml`.
- On the machine that runs the caller: this repo, `uv`, and `.env.example` copied to
  `.env` and filled in.

## Start the engine in Docker

Run this in the repo's folder, on the machine with the card:

```sh
docker run --rm --gpus all --ipc=host -p 8000:8000 \
  -v "$PWD/serving:/serving:ro" \
  -v "$HOME/.cache/huggingface:/root/.cache/huggingface" \
  vllm/vllm-openai:v0.34.0 \
  --config /serving/vllm.yaml --api-key "$INFERENCE_API_KEY"
```

The image starts `vllm serve` itself, so what follows the image's name are the
engine's options. The second volume keeps the downloaded model between starts. The
engine is at `http://localhost:8000`.

## Start the engine on RunPod

1. Create a pod with one NVIDIA card of 24 GB from the image
   `vllm/vllm-openai:v0.34.0`. Expose the HTTP port 8000. Set the environment variable
   `INFERENCE_API_KEY` to the key.
2. The image starts the engine by itself, with no settings file. Replace the
   container's start command with `sleep infinity`, so that the engine is started by
   hand in the next step and can be started again for each run. To be checked: that
   RunPod's start command replaces the image's own.
3. In the pod's terminal, get the settings file and start the engine:

   ```sh
   git clone https://github.com/abhydesai/inference-server-template.git
   cd inference-server-template
   vllm serve --config serving/vllm.yaml --api-key "$INFERENCE_API_KEY"
   ```

The engine is at `https://<pod-id>-8000.proxy.runpod.net` from outside, and at
`http://localhost:8000` inside the pod. Loading the model takes a few minutes. The
engine is ready when `/health` answers 200.

## Ask one question

On the machine with the repo, with `INFERENCE_BASE_URL` and `INFERENCE_API_KEY` set:

```sh
uv run python -m inference_client ask "What is continuous batching?"
```

The command waits until the engine is ready, and prints the answer.

## The latency and throughput runs

Each run starts the engine again with the options of its row added to the start
command. An option on the command line overrides the settings file. Every run raises
the cap on requests in flight above the load, so that nothing is rejected and the runs
differ in one option only.

| Run | Options added to the start command |
|---|---|
| `seqs-1` | `--max-num-seqs 1 --max-num-queued-reqs 256` |
| `seqs-8` | `--max-num-seqs 8 --max-num-queued-reqs 256` |
| `seqs-32` | `--max-num-queued-reqs 256` |
| `tokens-8192` | `--max-num-batched-tokens 8192 --max-num-queued-reqs 256` |

When the engine is ready, run the load inside the pod, in a second terminal, with the
run's name in place of `<run>`. Inside the pod, RunPod's proxy is not in the numbers.

```sh
OPENAI_API_KEY="$INFERENCE_API_KEY" vllm bench serve \
  --base-url http://localhost:8000 \
  --backend openai-chat --endpoint /v1/chat/completions \
  --model Qwen/Qwen2.5-1.5B-Instruct \
  --dataset-name random --random-input-len 512 --random-output-len 128 \
  --num-prompts 512 --max-concurrency 64 \
  --percentile-metrics ttft,tpot,itl,e2el --metric-percentiles 50,99 \
  --save-result --result-dir results --result-filename <run>.json
```

The load is the same in every run: made-up prompts, and twice as many requests at once
as the widest batch. Its numbers are starting values and are fixed on the first
session. Each run saves one file in `results/`, with the requests per second, the
output tokens per second, and the time to the first token, the time between tokens and
the total time at the median and at the 99th percentile.

## The probe: a full server

Start the engine with the settings file as it is. On the machine with the repo:

```sh
mkdir -p results
uv run python -m inference_client fill --cap 64 > results/full-server.json
```

`--cap` is the `max-num-queued-reqs` of the settings file. The probe holds the server
at that cap with long requests, sends one more, and saves a report: the status and the
body that request got, how long the answer took, and the highest running and waiting
counts it read from `/metrics`.

## The drills

Both drills are run from the machine with the repo, against an idle engine started
with the settings file as it is. Write down what each shows, for
`docs/what-the-run-showed.md`.

The deadline that passes. Read the engine's counts, ask for a long answer with a short
deadline, then read the counts again:

```sh
curl -s "$INFERENCE_BASE_URL/metrics" | grep -E "num_requests_running|request_success"
uv run python -m inference_client ask "Write a long story about a lighthouse keeper." \
  --max-output-tokens 2048 --deadline-seconds 2
```

`ask` should print `DeadlineExceeded`. The second reading shows whether the count with
`finished_reason="abort"` rose, which is how the engine reports a request it
cancelled, and how soon the running count is back at zero.

The engine stopped. Start several long requests, and while they run, stop the engine's
process in the pod with `pkill -KILL -f "vllm serve"`. A kill stands for a failure:
the engine gets no chance to finish its requests.

```sh
for n in 1 2 3 4; do
  (time uv run python -m inference_client ask "Write a long story." \
    --max-output-tokens 2048 --deadline-seconds 120) &
done
wait
```

Each caller prints what it got and how long it took.

## Stop the pod

`--api-key` protects the `/v1` routes only. `/health` and `/metrics` stay open to
anyone with the pod's address. Copy `results/` off the pod, then stop the pod and
terminate it in RunPod's console when the session ends. A pod that is stopped and not
terminated still costs money for its disk.
