"""What the commands promise a shell: the text or the failure, and the exit code."""

import json

import httpx2
import pytest
from openai import AsyncOpenAI

from inference_client import command_line
from inference_client.fill_the_server import FullServerReport
from tests.scripted_engine import DONE, ScriptedStream, chunk, client_for, streamed


def put_an_engine_in_place_of_the_network(
    status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v1/models":
            model = {"id": "m", "object": "model", "created": 0, "owned_by": "x"}
            return httpx2.Response(200, json={"object": "list", "data": [model]})
        if status != 200:
            return httpx2.Response(status, json={"error": {"message": "in flight cap"}})
        return streamed(ScriptedStream([chunk("Hello", finish_reason="stop"), DONE]))

    async def ready_at_once(base_url: str, *, timeout_seconds: float) -> None:
        return None

    monkeypatch.setenv("INFERENCE_BASE_URL", "http://engine.test")
    monkeypatch.setenv("INFERENCE_API_KEY", "made-up-key")
    monkeypatch.setattr(command_line, "wait_until_ready", ready_at_once)
    monkeypatch.setattr(command_line, "connect", lambda url, key: client_for(engine))


def run_ask_against(
    status: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    put_an_engine_in_place_of_the_network(status, monkeypatch)
    exit_code = command_line.main(["ask", "hi"])
    printed = capsys.readouterr()
    return exit_code, printed.out, printed.err


def test_ask_prints_the_answer_and_exits_with_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code, out, err = run_ask_against(200, monkeypatch, capsys)

    assert (exit_code, out.strip(), err) == (0, "Hello", "")


def test_a_failure_goes_to_standard_error_by_name_with_a_non_zero_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code, out, err = run_ask_against(503, monkeypatch, capsys)

    assert exit_code != 0
    assert out == ""
    assert err.startswith("ServerFull") and "in flight cap" in err


def test_a_missing_address_or_key_exits_before_any_request(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("INFERENCE_BASE_URL", raising=False)
    monkeypatch.delenv("INFERENCE_API_KEY", raising=False)

    assert command_line.main(["ask", "hi"]) == 2
    assert "INFERENCE_BASE_URL" in capsys.readouterr().err


def test_fill_gives_the_probe_the_engine_the_cap_and_eight_more_holders(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    given: dict[str, object] = {}

    async def probe(
        client: AsyncOpenAI, base_url: str, model: str, *, cap: int, holders: int
    ) -> FullServerReport:
        given.update(base_url=base_url, model=model, cap=cap, holders=holders)
        return FullServerReport(cap, True, 32.0, 32.0, 503, 0.01, "full", {"Answer": 1})

    put_an_engine_in_place_of_the_network(200, monkeypatch)
    monkeypatch.setattr(command_line, "fill_the_server", probe)

    exit_code = command_line.main(["fill", "--cap", "64"])

    assert exit_code == 0
    assert given == {
        "base_url": "http://engine.test",
        "model": "m",
        "cap": 64,
        "holders": 72,
    }
    assert json.loads(capsys.readouterr().out)["extra_status"] == 503
