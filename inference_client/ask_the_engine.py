"""One chat request to the engine, with a deadline and a few named failures."""

import asyncio
import time
from dataclasses import dataclass

import httpx2
from openai import APIError, APIStatusError, AsyncOpenAI, DefaultAsyncHttpxClient

SECONDS_BETWEEN_READINESS_CHECKS = 0.5
LONGEST_CAUSE = 200


@dataclass(frozen=True)
class Answer:
    """The engine's whole answer to one prompt, and how long it took."""

    text: str
    finish_reason: str
    prompt_tokens: int | None
    output_tokens: int | None
    seconds_to_first_token: float
    seconds_total: float


class InferenceError(Exception):
    """A request that got no answer, with the HTTP status when there was one."""

    def __init__(self, cause: str, status: int | None = None) -> None:
        super().__init__(cause if status is None else f"HTTP {status}: {cause}")
        self.cause = cause
        self.status = status


class ServerFull(InferenceError):
    """The engine's cap on requests in flight rejected the request."""


class DeadlineExceeded(InferenceError):
    """No complete answer arrived by the deadline."""


class EngineFailed(InferenceError):
    """Another 5xx, a lost connection, or a stream cut short."""


class RequestRefused(InferenceError):
    """A 4xx, or a redirect: the request itself is wrong."""


def connect(
    base_url: str, api_key: str, *, transport: httpx2.AsyncBaseTransport | None = None
) -> AsyncOpenAI:
    """Return the SDK's client for the engine at `base_url`, with its retries off."""
    return AsyncOpenAI(
        base_url=f"{base_url.rstrip('/')}/v1",
        api_key=api_key,
        # The SDK retries a 503 by default. A retry into a full server adds load and
        # hides the rejection from the caller.
        max_retries=0,
        # The SDK's own HTTP client, with its limits on connections, and with
        # redirects off: following one would send a second request for one call. A
        # transport only replaces the network under that client.
        http_client=DefaultAsyncHttpxClient(transport=transport, follow_redirects=False),
    )


async def wait_until_ready(
    base_url: str,
    *,
    timeout_seconds: float,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> None:
    """Return once the engine's `/health` answers 200, or raise `EngineFailed`."""
    health_url = f"{base_url.rstrip('/')}/health"
    not_ready = EngineFailed(f"the engine was not ready within {timeout_seconds} seconds")
    try:
        async with asyncio.timeout(timeout_seconds):
            async with httpx2.AsyncClient(transport=transport) as http:
                while not await _answers_ok(http, health_url):
                    await asyncio.sleep(SECONDS_BETWEEN_READINESS_CHECKS)
    except TimeoutError:
        raise not_ready from None


async def _answers_ok(http: httpx2.AsyncClient, url: str) -> bool:
    try:
        return (await http.get(url)).status_code == 200
    except httpx2.TransportError:
        # The engine does not listen until the model is loaded.
        return False


async def served_model(client: AsyncOpenAI) -> str:
    """Return the name of the model the engine serves, read from `/v1/models`."""
    try:
        models = await client.models.list()
    except APIError as error:
        raise _named_failure(error, client.api_key) from None
    return models.data[0].id


async def ask(
    client: AsyncOpenAI,
    model: str,
    prompt: str,
    *,
    max_output_tokens: int,
    deadline_seconds: float,
) -> Answer:
    """Send one prompt and return the streamed answer, or raise a named failure.

    A client that `connect` did not make must not follow redirects: `ask` turns the
    retries off for its request, and the SDK gives it no way to do the same for
    redirects.
    """
    started = time.monotonic()
    try:
        # One clock over connecting, waiting in the engine's queue and reading the
        # stream. Leaving the block closes the connection, and the engine cancels a
        # request whose caller has gone.
        async with asyncio.timeout(deadline_seconds):
            return await _read_the_stream(
                client, model, prompt, max_output_tokens, started
            )
    except TimeoutError:
        raise DeadlineExceeded(f"no answer within {deadline_seconds} seconds") from None
    except APIError as error:
        # The SDK raises its own connection error for a connection that cannot be made
        # and for one lost in the middle of a stream.
        raise _named_failure(error, client.api_key) from None


async def _read_the_stream(
    client: AsyncOpenAI, model: str, prompt: str, max_output_tokens: int, started: float
) -> Answer:
    pieces: list[str] = []
    finish_reason: str | None = None
    prompt_tokens: int | None = None
    output_tokens: int | None = None
    seconds_to_first_token: float | None = None

    # Retries are off here as well as in `connect`, so that one call of `ask` sends
    # one request also through a client that `connect` did not make.
    stream = await client.with_options(max_retries=0).chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_completion_tokens=max_output_tokens,
        stream=True,
        # The token counts come in one last chunk that has no choices.
        stream_options={"include_usage": True},
        # The SDK's timeout limits each wait for data, not the whole call, so the
        # deadline in `ask` is the only clock.
        timeout=None,
    )
    async with stream:
        async for chunk in stream:
            if chunk.usage is not None:
                prompt_tokens = chunk.usage.prompt_tokens
                output_tokens = chunk.usage.completion_tokens
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            if choice.delta.content:
                if seconds_to_first_token is None:
                    seconds_to_first_token = time.monotonic() - started
                pieces.append(choice.delta.content)
            finish_reason = choice.finish_reason or finish_reason

    seconds_total = time.monotonic() - started
    if finish_reason is None:
        raise EngineFailed("the stream ended with no finish reason")
    if seconds_to_first_token is None:
        # An answer with no text has no first token, so it takes the total.
        seconds_to_first_token = seconds_total
    return Answer(
        text="".join(pieces),
        finish_reason=finish_reason,
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        seconds_to_first_token=seconds_to_first_token,
        seconds_total=seconds_total,
    )


def without_key(text: str, api_key: str) -> str:
    """Return the text with the key cut out of it."""
    return text.replace(api_key, "<key>")


def _engine_message(error: APIError) -> str:
    # The SDK's own message puts the status and the whole body in front of the
    # engine's words.
    body = error.body
    if isinstance(body, dict) and isinstance(body.get("message"), str):
        return body["message"]
    return error.message


def _named_failure(error: APIError, api_key: str) -> InferenceError:
    # The engine's message is kept short, and the key is cut from it in case a server
    # in front of the engine echoes the request's headers.
    cause = without_key(_engine_message(error), api_key)[:LONGEST_CAUSE]
    if not isinstance(error, APIStatusError):
        # Seen on a GPU: of several requests that arrive together at a full server,
        # the engine answers some with HTTP 200 and then one error event in the
        # stream, with the code 503. It is the same rejection. The HTTP status was
        # 200, so the failure carries no status.
        if str(error.code) == "503":
            return ServerFull(cause)
        return EngineFailed(cause)
    status = error.status_code
    if status == 503:
        return ServerFull(cause, status)
    if status >= 500:
        return EngineFailed(cause, status)
    return RequestRefused(cause, status)
