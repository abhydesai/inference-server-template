"""A made-up engine for the tests: an HTTP transport that answers from a script."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable, Coroutine

import httpx2
from openai import AsyncOpenAI

from inference_client.ask_the_engine import connect

API_KEY = "made-up-key-for-the-tests"
Handler = Callable[[httpx2.Request], Coroutine[None, None, httpx2.Response]]


def client_for(handler: Handler) -> AsyncOpenAI:
    """Return the caller's own client, with the handler in place of the network."""
    return connect("http://engine.test", API_KEY, transport=httpx2.MockTransport(handler))


def chunk(text: str | None = None, finish_reason: str | None = None) -> bytes:
    """One event of a chat stream, as the engine sends it."""
    delta = {} if text is None else {"content": text}
    choice = {"index": 0, "delta": delta, "finish_reason": finish_reason}
    return _event({"choices": [choice]})


def token_counts(prompt_tokens: int, output_tokens: int) -> bytes:
    """The last event of a stream that was asked for its token counts."""
    usage = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": output_tokens,
        "total_tokens": prompt_tokens + output_tokens,
    }
    return _event({"choices": [], "usage": usage})


DONE = b"data: [DONE]\n\n"


def _event(fields: dict) -> bytes:
    body = {"id": "c1", "object": "chat.completion.chunk", "created": 0, "model": "m"}
    return b"data: " + json.dumps(body | fields).encode() + b"\n\n"


class ScriptedStream(httpx2.AsyncByteStream):
    """A response body that sends its events, then ends, stalls or breaks."""

    def __init__(self, events: list[bytes], then: str = "end") -> None:
        self.events = events
        self.then = then
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for event in self.events:
            yield event
        if self.then == "stall":
            await asyncio.Event().wait()
        if self.then == "break":
            raise httpx2.ReadError("the connection dropped")

    async def aclose(self) -> None:
        self.closed = True


def streamed(stream: ScriptedStream) -> httpx2.Response:
    """A 200 response whose body is the scripted stream."""
    return httpx2.Response(
        200, headers={"content-type": "text/event-stream"}, stream=stream
    )


def prompt_of(request: httpx2.Request) -> str:
    """The prompt of a chat request the caller sent."""
    return json.loads(request.content)["messages"][0]["content"]
