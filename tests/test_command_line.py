"""What the commands promise a shell: the text or the failure, and the exit code."""

import httpx2
import pytest

from inference_client import command_line
from tests.scripted_engine import DONE, ScriptedStream, chunk, client_for, streamed


def run_ask_against(
    status: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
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
