# Start the engine and measure it

The steps to start vLLM with `serving/vllm.yaml`, in Docker and on a RunPod pod, and
the commands of the runs, the probe and the drills that `docs/spec/gpu-session.md`
describes.

The RunPod steps and every command from "Ask one question" on were run on a pod with
one NVIDIA L4. `docs/what-the-run-showed.md` holds what they showed. The Docker
command is written from vLLM's Dockerfile at the release v0.34.0 and was not run.

## What is needed

- A machine with an NVIDIA card of 24 GB: a RunPod pod, or any machine with Docker and
  the NVIDIA Container Toolkit.
- A key for the engine. Make one up, a long random string, and put it in the
  environment of both the engine and the caller as `INFERENCE_API_KEY`. The key is
  never written in `serving/vllm.yaml`.
- On the machine that runs the caller: this repo, `uv`, and `.env.example` copied to
  `.env` and filled in. `uv run` does not read `.env` by itself. Load it into the
  shell first with `set -a; source .env; set +a`, which the commands below assume.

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

The image's entrypoint is `vllm serve`, and it has no SSH server and no git. The start
command in RunPod's console replaces only what follows the entrypoint, so the pod is
created through RunPod's API with the entrypoint replaced. The container then starts
an SSH server and waits, and the engine is started by hand, again for each run.

1. Register an SSH public key in RunPod's account settings. RunPod gives it to the
   pod as the environment variable `PUBLIC_KEY`.
2. Create the pod. `RUNPOD_API_KEY` is a RunPod key that can create pods. Put it in
   the shell's environment first. It is not in `.env`.

   ```sh
   START='apt-get update -qq
   DEBIAN_FRONTEND=noninteractive apt-get install -y -qq openssh-server
   mkdir -p /root/.ssh /run/sshd
   echo "$PUBLIC_KEY" >> /root/.ssh/authorized_keys
   chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys
   for name in $(compgen -e | grep -E "^(INFERENCE_|HF_|PATH$|LD_|NVIDIA_|CUDA)"); do
     printf "export %s=%q\n" "$name" "${!name}"
   done > /root/pod-env
   /usr/sbin/sshd; sleep infinity'

   jq -n --arg start "$START" --arg key "$INFERENCE_API_KEY" '{
     name: "inference-server", image: "vllm/vllm-openai:v0.34.0",
     gpu: {id: "NVIDIA L4", count: 1}, cloud: "SECURE", disk: 40,
     ports: ["8000/http", "22/tcp"], env: {INFERENCE_API_KEY: $key},
     startSsh: true, entrypoint: ["bash", "-c"], cmd: [$start]
   }' | curl -sS https://api.runpod.io/v2/pods \
     -H "Authorization: Bearer $RUNPOD_API_KEY" \
     -H "Content-Type: application/json" -d @-
   ```

   The answer holds the pod's id. A shell opened over SSH does not have the pod's
   environment variables, so the start command writes the ones the engine needs,
   the key among them, to `/root/pod-env`, each value quoted for the shell.
3. Read the SSH address once the pod runs. It is `ssh.direct` in the pod's record,
   a host and a port, and is empty in the first seconds after the pod starts:

   ```sh
   curl -sS https://api.runpod.io/v2/pods/<pod-id> \
     -H "Authorization: Bearer $RUNPOD_API_KEY" | jq .ssh.direct
   ```

   Copy the settings file to the pod, then start the engine in the pod:

   ```sh
   scp -P <port> serving/vllm.yaml root@<host>:/root/vllm.yaml
   ssh -p <port> root@<host>
   source /root/pod-env
   vllm serve --config /root/vllm.yaml --api-key "$INFERENCE_API_KEY"
   ```

The engine is at `https://<pod-id>-8000.proxy.runpod.net` from outside, and at
`http://localhost:8000` inside the pod. On the L4 it was ready 85 seconds after the
first start, which downloads the model, and 35 to 65 seconds after a later one. The
engine is ready when `/health` answers 200.

To start the engine again for another run, stop it with `pkill -TERM -f "vllm serve"`
and wait until the process is gone.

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
source /root/pod-env
OPENAI_API_KEY="$INFERENCE_API_KEY" vllm bench serve \
  --base-url http://localhost:8000 \
  --backend openai-chat --endpoint /v1/chat/completions \
  --model Qwen/Qwen2.5-1.5B-Instruct \
  --dataset-name random --random-input-len 512 --random-output-len 128 --ignore-eos \
  --num-prompts 512 --max-concurrency 64 \
  --percentile-metrics ttft,tpot,itl,e2el --metric-percentiles 50,99 \
  --save-result --result-dir results --result-filename <run>.json
```

The load is the same in every run: made-up prompts, and twice as many requests at once
as the widest batch. With the model's own sampling defaults an answer often ends
early, and `--ignore-eos` makes every request produce all 128 tokens. On the L4 the
run of the file as it is took about one minute, and `seqs-1` took 15 minutes. Each
run saves one file in `results/`, with the requests per second, the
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
curl -s "$INFERENCE_BASE_URL/metrics" | grep -E "num_requests_running|request_success"
```

`ask` prints `DeadlineExceeded`. The second reading shows whether the running count
is back at zero, which is how a cancelled request is seen. It does not time the fall:
`docs/what-the-run-showed.md` holds a timing made with repeated readings. The count with
`finished_reason="abort"` does not rise when the engine cancels a request whose
caller has disconnected.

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

The kill leaves the process that runs the model, `VLLM::EngineCore`, alive and holding
the card's memory. `nvidia-smi` lists its process id. Stop it with `kill -KILL <pid>`
before the engine is started again.

## Stop the pod

`--api-key` protects the `/v1` routes only. `/health` and `/metrics` stay open to
anyone with the pod's address. Copy `results/` off the pod with `scp`, then terminate
the pod when the session ends, in RunPod's console or with
`DELETE https://api.runpod.io/v2/pods/<pod-id>`. A pod that is stopped and not
terminated still costs money for its disk.
