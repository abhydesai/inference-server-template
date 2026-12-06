"""`ask` and `fill` as commands: `python -m inference_client ask "<prompt>"`."""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict

from inference_client.ask_the_engine import (
    InferenceError,
    ask,
    connect,
    served_model,
    wait_until_ready,
)
from inference_client.fill_the_server import fill_the_server

# Loading the model takes minutes after the engine's process starts.
SECONDS_TO_WAIT_FOR_THE_ENGINE = 300.0


def main(arguments: list[str] | None = None) -> int:
    """Run one command and return its exit code."""
    options = _read_arguments(arguments)
    base_url = os.environ.get("INFERENCE_BASE_URL")
    api_key = os.environ.get("INFERENCE_API_KEY")
    if not base_url or not api_key:
        print("Set INFERENCE_BASE_URL and INFERENCE_API_KEY.", file=sys.stderr)
        return 2
    try:
        print(asyncio.run(_run(options, base_url, api_key)))
    except InferenceError as failure:
        print(f"{type(failure).__name__}: {failure}", file=sys.stderr)
        return 1
    return 0


def _read_arguments(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m inference_client")
    commands = parser.add_subparsers(dest="command", required=True)
    ask_command = commands.add_parser("ask", help="send one prompt")
    ask_command.add_argument("prompt")
    ask_command.add_argument("--max-output-tokens", type=int, default=256)
    ask_command.add_argument("--deadline-seconds", type=float, default=30.0)
    fill_command = commands.add_parser("fill", help="fill the server to its cap")
    fill_command.add_argument("--cap", type=int, required=True)
    fill_command.add_argument("--holders", type=int, help="default: the cap plus 8")
    return parser.parse_args(arguments)


async def _run(options: argparse.Namespace, base_url: str, api_key: str) -> str:
    await wait_until_ready(base_url, timeout_seconds=SECONDS_TO_WAIT_FOR_THE_ENGINE)
    async with connect(base_url, api_key) as client:
        model = await served_model(client)
        if options.command == "ask":
            answer = await ask(
                client,
                model,
                options.prompt,
                max_output_tokens=options.max_output_tokens,
                deadline_seconds=options.deadline_seconds,
            )
            return answer.text
        holders = options.cap + 8 if options.holders is None else options.holders
        report = await fill_the_server(
            client, base_url, model, cap=options.cap, holders=holders
        )
        return json.dumps(asdict(report), indent=2)
