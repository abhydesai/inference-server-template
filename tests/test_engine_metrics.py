"""Rule 8: the engine's load is read from a made-up metrics text."""

import httpx2
import pytest

from inference_client.ask_the_engine import EngineFailed
from inference_client.engine_metrics import fetch_engine_load, read_engine_load

METRICS_TEXT = """\
# HELP vllm:num_requests_running Number of requests in model execution batches.
# TYPE vllm:num_requests_running gauge
vllm:num_requests_running{engine="0",model_name="made-up/model"} 32.0
# HELP vllm:num_requests_waiting Number of requests waiting to be processed.
# TYPE vllm:num_requests_waiting gauge
vllm:num_requests_waiting{engine="0",model_name="made-up/model"} 7.0
# TYPE vllm:kv_cache_usage_perc gauge
vllm:kv_cache_usage_perc{engine="0",model_name="made-up/model"} 0.25
# TYPE vllm:request_success counter
vllm:request_success_total{engine="0",finished_reason="stop",model_name="m"} 40.0
vllm:request_success_total{engine="0",finished_reason="length",model_name="m"} 3.0
vllm:request_success_total{engine="0",finished_reason="abort",model_name="m"} 2.0
# TYPE python_gc_objects_collected counter
python_gc_objects_collected_total{generation="0"} 1234.0
# TYPE http_requests_in_progress gauge
http_requests_in_progress 5.0
"""


def test_the_load_is_read_from_a_text_with_labels_comments_and_other_metrics() -> None:
    load = read_engine_load(METRICS_TEXT)

    assert (load.running, load.waiting, load.cache_usage) == (32.0, 7.0, 0.25)
    assert load.finished_by_reason == {"stop": 40.0, "length": 3.0, "abort": 2.0}


def test_the_counts_of_two_engines_in_one_process_are_added() -> None:
    text = METRICS_TEXT + 'vllm:num_requests_running{engine="1",model_name="m"} 4.0\n'

    assert read_engine_load(text).running == 36.0


def test_a_metric_whose_name_begins_with_the_waiting_counts_name_is_not_added() -> None:
    # The real engine has this metric beside the waiting count.
    by_reason = "vllm:num_requests_waiting_by_reason"
    text = METRICS_TEXT + f'{by_reason}{{engine="0",reason="capacity"}} 5.0\n'

    assert read_engine_load(text).waiting == 7.0


def test_the_cache_usage_of_two_engines_is_the_fuller_one_and_not_their_sum() -> None:
    text = METRICS_TEXT + 'vllm:kv_cache_usage_perc{engine="1",model_name="m"} 0.75\n'

    assert read_engine_load(text).cache_usage == 0.75


@pytest.mark.parametrize("missing", ["num_requests_running", "num_requests_waiting"])
def test_a_text_without_the_running_or_the_waiting_count_raises(missing: str) -> None:
    lines = [line for line in METRICS_TEXT.splitlines() if missing not in line]

    with pytest.raises(ValueError, match=missing):
        read_engine_load("\n".join(lines) + "\n")


async def test_fetch_engine_load_reads_the_metrics_route() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/metrics"
        return httpx2.Response(200, text=METRICS_TEXT)

    load = await fetch_engine_load(
        "http://engine.test/", transport=httpx2.MockTransport(engine)
    )

    assert load.waiting == 7.0


async def test_a_metrics_route_that_fails_raises_engine_failed_naming_it() -> None:
    async def engine(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(502)

    with pytest.raises(EngineFailed, match="/metrics"):
        await fetch_engine_load(
            "http://engine.test", transport=httpx2.MockTransport(engine)
        )


@pytest.mark.parametrize("missing", ["num_requests_running", "num_requests_waiting"])
async def test_a_metrics_route_without_a_needed_count_raises_engine_failed(
    missing: str,
) -> None:
    lines = [line for line in METRICS_TEXT.splitlines() if missing not in line]

    async def engine(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, text="\n".join(lines) + "\n")

    with pytest.raises(EngineFailed, match=missing):
        await fetch_engine_load(
            "http://engine.test", transport=httpx2.MockTransport(engine)
        )
