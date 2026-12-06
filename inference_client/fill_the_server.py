"""A probe that fills the server and records what the next request gets."""

import asyncio
import time
from collections import Counter
from dataclasses import dataclass

import httpx2
from openai import APIError, APIStatusError, AsyncOpenAI

from inference_client.ask_the_engine import InferenceError, ask, without_key
from inference_client.engine_metrics import fetch_engine_load

# A holder is a request with a long output, sent only to occupy the server.
HOLDER_PROMPT = "Write a long story about a lighthouse keeper."
HOLDER_OUTPUT_TOKENS = 1024
HOLDER_DEADLINE_SECONDS = 120.0
# A full server rejects at once. An extra request that is let in waits behind the
# holders, and the probe does not wait for it longer than this.
EXTRA_REQUEST_DEADLINE_SECONDS = 30.0
SECONDS_BETWEEN_LOAD_READINGS = 0.2
LONGEST_BODY = 500


@dataclass(frozen=True)
class FullServerReport:
    """What the probe saw: the peak load, and what the extra request got back."""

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
    transport: httpx2.AsyncBaseTransport | None = None,
) -> FullServerReport:
    """Hold the server at its cap, send one extra request and report what it got."""
    holding = [asyncio.create_task(_hold(client, model)) for _ in range(holders)]
    peak_running = peak_waiting = 0.0
    cap_reached = False
    extra: tuple[int | None, float | None, str | None] = (None, None, None)
    try:
        while not cap_reached and not all(holder.done() for holder in holding):
            load = await fetch_engine_load(base_url, transport=transport)
            peak_running = max(peak_running, load.running)
            peak_waiting = max(peak_waiting, load.waiting)
            # At or above the cap, not equal to it: a reading is taken every fifth
            # of a second and can miss the moment of equality. The peaks in the report
            # show a load that went past the cap.
            cap_reached = load.running + load.waiting >= cap
            if not cap_reached:
                await asyncio.sleep(SECONDS_BETWEEN_LOAD_READINGS)
        if cap_reached:
            extra = await _send_the_extra_request(client, model)
    finally:
        for holder in holding:
            holder.cancel()
        outcomes = await asyncio.gather(*holding, return_exceptions=True)
    return FullServerReport(
        cap=cap,
        cap_reached=cap_reached,
        peak_running=peak_running,
        peak_waiting=peak_waiting,
        extra_status=extra[0],
        extra_seconds=extra[1],
        extra_body=extra[2],
        holder_outcomes=dict(Counter(_outcome_name(outcome) for outcome in outcomes)),
    )


async def _hold(client: AsyncOpenAI, model: str) -> str:
    try:
        await ask(
            client,
            model,
            HOLDER_PROMPT,
            max_output_tokens=HOLDER_OUTPUT_TOKENS,
            deadline_seconds=HOLDER_DEADLINE_SECONDS,
        )
    except InferenceError as failure:
        return type(failure).__name__
    return "Answer"


def _outcome_name(outcome: str | BaseException) -> str:
    if isinstance(outcome, asyncio.CancelledError):
        return "StillRunning"
    return outcome if isinstance(outcome, str) else type(outcome).__name__


async def _send_the_extra_request(
    client: AsyncOpenAI, model: str
) -> tuple[int | None, float, str | None]:
    """Send one short request, and return its status, its seconds and its body."""
    started = time.monotonic()
    status: int | None = None
    body: str | None = None
    try:
        # The raw response, because the report holds the body as the engine sent it
        # and not the named failure `ask` would make of it.
        # Retries are off, so that the report is of the first answer.
        no_retries = client.with_options(max_retries=0)
        async with asyncio.timeout(EXTRA_REQUEST_DEADLINE_SECONDS):
            response = await no_retries.chat.completions.with_raw_response.create(
                model=model,
                messages=[{"role": "user", "content": "Hello"}],
                max_completion_tokens=1,
                # The SDK's timeout limits each wait for data, so the block above is
                # the one clock, as in `ask`.
                timeout=None,
            )
        status, body = response.status_code, response.text
    except TimeoutError:
        body = f"no answer within {EXTRA_REQUEST_DEADLINE_SECONDS} seconds"
    except APIStatusError as error:
        status, body = error.status_code, error.response.text
    except APIError as error:
        body = error.message
    seconds = time.monotonic() - started
    if body is not None:
        body = without_key(body, client.api_key)[:LONGEST_BODY]
    return status, seconds, body
