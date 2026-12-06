"""The caller's rules, against a made-up engine that answers from a script."""

import asyncio
import json
import time

import httpx2
import pytest
from openai import AsyncOpenAI

from inference_client.ask_the_engine import (
    Answer,
    DeadlineExceeded,
    EngineFailed,
    InferenceError,
    RequestRefused,
    ServerFull,
    ask,
    served_model,
    wait_until_ready,
)
from tests.scripted_engine import (
    API_KEY,
    DONE,
    Handler,
    ScriptedStream,
    chunk,
    client_for,
    prompt_of,
    streamed,
    token_counts,
)

WHOLE_ANSWER = [chunk("Hel"), chunk("lo"), chunk(finish_reason="stop"), DONE]


async def ask_once(
    handler: Handler, *, prompt: str = "hi", deadline_seconds: float = 5.0
) -> Answer:
    return await ask(
        client_for(handler),
        "m",
        prompt,
        max_output_tokens=16,
        deadline_seconds=deadline_seconds,
    )


def error_response(status: int, message: str = "no") -> httpx2.Response:
    return httpx2.Response(status, json={"error": {"message": message}})


@pytest.mark.parametrize("status", [200, 400, 500, 503])
async def test_one_call_of_ask_sends_one_request_whatever_the_engine_answers(
    status: int,
) -> None:
    requests: list[httpx2.Request] = []

    async def engine(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if status == 200:
            return streamed(ScriptedStream(WHOLE_ANSWER))
        return error_response(status)

    try:
        await ask_once(engine)
    except InferenceError:
        pass

    assert len(requests) == 1


async def test_a_503_raises_server_full_with_its_status() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return error_response(503, "too many requests in flight")

    with pytest.raises(ServerFull) as raised:
        await ask_once(engine)

    assert raised.value.status == 503
    assert raised.value.cause == "too many requests in flight"


async def test_a_client_with_the_sdk_default_retries_still_sends_one_request() -> None:
    requests: list[httpx2.Request] = []

    async def engine(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return error_response(503)

    http_client = httpx2.AsyncClient(transport=httpx2.MockTransport(engine))
    client = AsyncOpenAI(
        base_url="http://engine.test/v1", api_key="made-up", http_client=http_client
    )
    with pytest.raises(ServerFull):
        await ask(client, "m", "hi", max_output_tokens=16, deadline_seconds=5.0)

    assert len(requests) == 1


async def test_a_redirect_is_not_followed_so_one_call_still_sends_one_request() -> None:
    requests: list[httpx2.Request] = []

    async def engine(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx2.Response(307, headers={"location": "/v1/chat/completions/"})
        return streamed(ScriptedStream(WHOLE_ANSWER))

    with pytest.raises(RequestRefused) as refused:
        await ask_once(engine)

    assert refused.value.status == 307
    assert len(requests) == 1


async def test_the_request_carries_the_output_limit_and_asks_for_token_counts() -> None:
    bodies: list[dict] = []

    async def engine(request: httpx2.Request) -> httpx2.Response:
        bodies.append(json.loads(request.content))
        return streamed(ScriptedStream(WHOLE_ANSWER))

    await ask_once(engine)

    assert bodies[0]["max_completion_tokens"] == 16
    assert bodies[0]["stream"] is True
    assert bodies[0]["stream_options"] == {"include_usage": True}


async def test_an_engine_that_does_not_answer_raises_deadline_exceeded_in_time() -> None:
    gave_up_waiting = False

    async def engine(request: httpx2.Request) -> httpx2.Response:
        nonlocal gave_up_waiting
        try:
            await asyncio.Event().wait()
        finally:
            gave_up_waiting = True
        raise AssertionError("unreachable")

    started = time.monotonic()
    with pytest.raises(DeadlineExceeded):
        await ask_once(engine, deadline_seconds=0.1)

    assert time.monotonic() - started < 0.5
    assert gave_up_waiting


async def test_a_stream_that_stalls_past_the_deadline_raises_and_is_closed() -> None:
    stream = ScriptedStream([chunk("Hel")], then="stall")

    async def engine(request: httpx2.Request) -> httpx2.Response:
        return streamed(stream)

    with pytest.raises(DeadlineExceeded):
        await ask_once(engine, deadline_seconds=0.1)

    assert stream.closed


@pytest.mark.parametrize("status", [500, 502])
async def test_another_5xx_raises_engine_failed(status: int) -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return error_response(status)

    with pytest.raises(EngineFailed) as raised:
        await ask_once(engine)

    assert raised.value.status == status
    assert not isinstance(raised.value, ServerFull)


async def test_a_connection_that_cannot_be_made_raises_engine_failed() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused")

    with pytest.raises(EngineFailed) as raised:
        await ask_once(engine)

    assert raised.value.status is None


@pytest.mark.parametrize("then", ["break", "end"])
async def test_a_stream_cut_short_raises_engine_failed(then: str) -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return streamed(ScriptedStream([chunk("Hel")], then=then))

    with pytest.raises(EngineFailed):
        await ask_once(engine)


@pytest.mark.parametrize("status", [400, 401, 404, 422])
async def test_a_4xx_raises_request_refused(status: int) -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return error_response(status)

    with pytest.raises(RequestRefused) as raised:
        await ask_once(engine)

    assert raised.value.status == status


async def test_two_calls_answered_in_the_opposite_order_each_get_their_own_text() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        prompt = prompt_of(request)
        if prompt == "first":
            await asyncio.sleep(0.05)
        events = [chunk(f"answer to {prompt}"), chunk(finish_reason="stop"), DONE]
        return streamed(ScriptedStream(events))

    client = client_for(engine)
    first, second = await asyncio.gather(
        ask(client, "m", "first", max_output_tokens=16, deadline_seconds=5.0),
        ask(client, "m", "second", max_output_tokens=16, deadline_seconds=5.0),
    )

    assert first.text == "answer to first"
    assert second.text == "answer to second"


async def test_an_answer_joins_its_chunks_in_order_with_counts_and_times() -> None:
    events = [
        chunk("Hel"),
        chunk("lo"),
        chunk(" there", finish_reason="length"),
        token_counts(7, 3),
        DONE,
    ]

    async def engine(request: httpx2.Request) -> httpx2.Response:
        return streamed(ScriptedStream(events))

    answer = await ask_once(engine)

    assert answer.text == "Hello there"
    assert answer.finish_reason == "length"
    assert (answer.prompt_tokens, answer.output_tokens) == (7, 3)
    assert 0 <= answer.seconds_to_first_token <= answer.seconds_total


async def test_an_answer_without_token_counts_has_none_for_them() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return streamed(ScriptedStream(WHOLE_ANSWER))

    answer = await ask_once(engine)

    assert (answer.prompt_tokens, answer.output_tokens) == (None, None)


@pytest.mark.parametrize("status", [401, 500, 503])
async def test_the_key_is_in_no_failure_even_when_the_engine_echoes_it(
    status: int,
) -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return error_response(status, f"bad header {request.headers['authorization']}")

    with pytest.raises(InferenceError) as raised:
        await ask_once(engine)

    assert API_KEY not in str(raised.value)
    assert API_KEY not in raised.value.cause


async def test_served_model_reads_the_name_from_the_models_route() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/models"
        model = {"id": "made-up/model", "object": "model", "created": 0, "owned_by": "x"}
        return httpx2.Response(200, json={"object": "list", "data": [model]})

    assert await served_model(client_for(engine)) == "made-up/model"


async def test_wait_until_ready_returns_once_health_answers_200() -> None:
    answers = [httpx2.ConnectError("not listening"), 503, 200]

    async def engine(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/health"
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return httpx2.Response(answer)

    transport = httpx2.MockTransport(engine)
    await wait_until_ready(
        "http://engine.test/", timeout_seconds=5.0, transport=transport
    )

    assert answers == []


async def test_wait_until_ready_raises_engine_failed_when_never_ready() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(503)

    transport = httpx2.MockTransport(engine)
    with pytest.raises(EngineFailed):
        await wait_until_ready(
            "http://engine.test", timeout_seconds=0.1, transport=transport
        )


async def test_a_rejection_sent_as_an_error_event_in_the_stream_raises_server_full() -> (
    None
):
    busy = {"message": "The engine is currently busy.", "type": "x", "code": 503}
    event = b"data: " + json.dumps({"error": busy}).encode() + b"\n\n"

    async def engine(request: httpx2.Request) -> httpx2.Response:
        return streamed(ScriptedStream([event]))

    with pytest.raises(ServerFull, match="busy") as full:
        await ask_once(engine)

    # The 503 is the event's code. The HTTP status was 200, so none is kept.
    assert full.value.status is None
