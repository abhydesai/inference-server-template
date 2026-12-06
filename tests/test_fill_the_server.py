"""Rules 9 and 10 for the probe, against a made-up engine with a cap."""

import asyncio
import json

import httpx2
import pytest

from inference_client import fill_the_server as probe
from inference_client.fill_the_server import fill_the_server
from tests.scripted_engine import (
    API_KEY,
    DONE,
    ScriptedStream,
    chunk,
    client_for,
    streamed,
)


class EngineWithACap:
    """A made-up engine: it holds streamed requests, and rejects any past its cap."""

    def __init__(
        self, cap: int, width: int, *, holds: bool = True, stalls_the_extra: bool = False
    ) -> None:
        self.cap = cap
        self.width = width
        self.holds = holds
        self.stalls_the_extra = stalls_the_extra
        self.in_flight = 0
        self.in_flight_when_the_extra_came: int | None = None
        self.held_streams: list[ScriptedStream] = []
        self.extra_requests = 0

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/metrics":
            return httpx2.Response(200, text=self._metrics_text())
        if not json.loads(request.content).get("stream"):
            self.in_flight_when_the_extra_came = self.in_flight
            self.extra_requests += 1
            if self.stalls_the_extra:
                await asyncio.Event().wait()
        if self.in_flight >= self.cap:
            echoed = request.headers["authorization"]
            return httpx2.Response(503, json={"error": {"message": f"full {echoed}"}})
        if not self.holds:
            return streamed(ScriptedStream([chunk("ok", finish_reason="stop"), DONE]))
        self.in_flight += 1
        self.held_streams.append(ScriptedStream([chunk("once")], then="stall"))
        return streamed(self.held_streams[-1])

    def _metrics_text(self) -> str:
        running = min(self.in_flight, self.width)
        return (
            f"vllm:num_requests_running {float(running)}\n"
            f"vllm:num_requests_waiting {float(self.in_flight - running)}\n"
        )


async def test_the_extra_request_is_sent_only_once_the_cap_is_seen_and_is_reported() -> (
    None
):
    engine = EngineWithACap(cap=4, width=2)
    transport = httpx2.MockTransport(engine)

    report = await fill_the_server(
        client_for(engine),
        "http://engine.test",
        "m",
        cap=4,
        holders=6,
        transport=transport,
    )

    assert engine.in_flight_when_the_extra_came == 4
    assert report.cap_reached
    assert (report.peak_running, report.peak_waiting) == (2.0, 2.0)
    assert report.extra_status == 503
    assert report.extra_body is not None and "full" in report.extra_body
    assert report.extra_seconds is not None and report.extra_seconds < 1.0
    assert report.holder_outcomes == {"StillRunning": 4, "ServerFull": 2}


async def test_a_load_read_above_the_cap_counts_as_the_cap_reached() -> None:
    # The engine lets in more than the probe's cap, so no reading equals the cap.
    engine = EngineWithACap(cap=4, width=2)
    transport = httpx2.MockTransport(engine)

    # Without the time limit, a probe that waits for an equal reading never ends.
    async with asyncio.timeout(5):
        report = await fill_the_server(
            client_for(engine),
            "http://engine.test",
            "m",
            cap=3,
            holders=4,
            transport=transport,
        )

    assert report.cap_reached
    assert report.extra_status is not None


async def test_holders_that_finish_before_the_cap_give_a_report_without_an_extra() -> (
    None
):
    engine = EngineWithACap(cap=4, width=2, holds=False)
    transport = httpx2.MockTransport(engine)

    report = await fill_the_server(
        client_for(engine),
        "http://engine.test",
        "m",
        cap=4,
        holders=3,
        transport=transport,
    )

    assert not report.cap_reached
    assert engine.in_flight_when_the_extra_came is None
    assert (report.extra_status, report.extra_seconds, report.extra_body) == (
        None,
        None,
        None,
    )
    assert report.holder_outcomes == {"Answer": 3}


async def test_the_key_is_not_in_the_report_when_the_engine_echoes_it() -> None:
    engine = EngineWithACap(cap=2, width=2)
    transport = httpx2.MockTransport(engine)

    report = await fill_the_server(
        client_for(engine),
        "http://engine.test",
        "m",
        cap=2,
        holders=3,
        transport=transport,
    )

    assert report.extra_status == 503
    assert API_KEY not in json.dumps(report.__dict__)


async def test_the_probe_closes_the_stream_of_every_holder_it_leaves_running() -> None:
    engine = EngineWithACap(cap=2, width=2)
    transport = httpx2.MockTransport(engine)

    await fill_the_server(
        client_for(engine),
        "http://engine.test",
        "m",
        cap=2,
        holders=2,
        transport=transport,
    )

    assert len(engine.held_streams) == 2
    assert all(stream.closed for stream in engine.held_streams)


async def test_the_extra_request_is_sent_once_through_a_client_that_retries() -> None:
    engine = EngineWithACap(cap=2, width=2)
    transport = httpx2.MockTransport(engine)
    client = client_for(engine).with_options(max_retries=2)

    report = await fill_the_server(
        client, "http://engine.test", "m", cap=2, holders=2, transport=transport
    )

    assert report.extra_status == 503
    assert engine.extra_requests == 1


async def test_an_extra_request_that_gets_no_answer_is_reported_with_no_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(probe, "EXTRA_REQUEST_DEADLINE_SECONDS", 0.05)
    engine = EngineWithACap(cap=2, width=2, stalls_the_extra=True)
    transport = httpx2.MockTransport(engine)

    # Without the time limit, a probe that waits on the stalled request never ends.
    async with asyncio.timeout(5):
        report = await fill_the_server(
            client_for(engine),
            "http://engine.test",
            "m",
            cap=2,
            holders=2,
            transport=transport,
        )

    assert report.cap_reached
    assert report.extra_status is None
    assert report.extra_body == "no answer within 0.05 seconds"
    assert report.extra_seconds is not None and 0.05 <= report.extra_seconds < 1.0
    assert all(stream.closed for stream in engine.held_streams)
