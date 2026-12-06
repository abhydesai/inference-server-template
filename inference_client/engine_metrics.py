"""The engine's running and waiting requests, read from the text of `/metrics`."""

from dataclasses import dataclass

import httpx2
from prometheus_client.parser import text_string_to_metric_families

from inference_client.ask_the_engine import EngineFailed

# vLLM's metric names, from `vllm/v1/metrics/loggers.py` at the release v0.34.0. No
# other module holds them.
RUNNING = "vllm:num_requests_running"
WAITING = "vllm:num_requests_waiting"
CACHE_USAGE = "vllm:kv_cache_usage_perc"
FINISHED = "vllm:request_success_total"
FINISHED_REASON_LABEL = "finished_reason"


@dataclass(frozen=True)
class EngineLoad:
    """What the engine reports about its requests at one moment."""

    running: float
    waiting: float
    cache_usage: float  # 1.0 is a full cache
    finished_by_reason: dict[str, float]  # stop, length, abort


def read_engine_load(metrics_text: str) -> EngineLoad:
    """Read the engine's load from the text of `/metrics`."""
    totals: dict[str, float] = {}
    finished_by_reason: dict[str, float] = {}
    cache_usage = 0.0
    for family in text_string_to_metric_families(metrics_text):
        for sample in family.samples:
            # A metric has one sample per engine in the process. The counts are
            # added, and the cache's use, a share of one cache, is the fullest one.
            totals[sample.name] = totals.get(sample.name, 0.0) + sample.value
            if sample.name == CACHE_USAGE:
                cache_usage = max(cache_usage, sample.value)
            if sample.name == FINISHED:
                reason = sample.labels.get(FINISHED_REASON_LABEL, "")
                finished_by_reason[reason] = (
                    finished_by_reason.get(reason, 0.0) + sample.value
                )
    for needed in (RUNNING, WAITING):
        if needed not in totals:
            raise ValueError(f"the metrics text has no {needed}")
    return EngineLoad(
        running=totals[RUNNING],
        waiting=totals[WAITING],
        cache_usage=cache_usage,
        finished_by_reason=finished_by_reason,
    )


async def fetch_engine_load(
    base_url: str, *, transport: httpx2.AsyncBaseTransport | None = None
) -> EngineLoad:
    """Fetch `/metrics` from the engine and read its load, or raise `EngineFailed`."""
    try:
        async with httpx2.AsyncClient(transport=transport) as http:
            response = await http.get(f"{base_url.rstrip('/')}/metrics")
    except httpx2.TransportError as error:
        raise EngineFailed(
            f"/metrics could not be read: {type(error).__name__}"
        ) from None
    if response.status_code != 200:
        raise EngineFailed("/metrics could not be read", response.status_code)
    try:
        return read_engine_load(response.text)
    except ValueError as error:
        raise EngineFailed(f"/metrics could not be read: {error}") from None
