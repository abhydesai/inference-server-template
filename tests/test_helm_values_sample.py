"""The sample Helm values file gives the engine the options of the settings file."""

from pathlib import Path

import yaml

from inference_client.engine_metrics import WAITING

REPO = Path(__file__).parent.parent
SETTINGS_FILE = REPO / "serving" / "vllm.yaml"
SAMPLE_FILE = REPO / "docs" / "reference" / "helm-values-sample.yaml"

# The chart `vllm-stack` writes these two into the engine's command itself.
SET_BY_THE_CHART = {"host": "0.0.0.0", "port": "8000"}
# The fields of the chart's `vllmConfig` that become an option of the engine.
CHART_FIELDS = {
    "maxModelLen": "max-model-len",
    "maxNumSeqs": "max-num-seqs",
    "gpuMemoryUtilization": "gpu-memory-utilization",
}


def the_model_of_the_sample() -> dict:
    return yaml.safe_load(SAMPLE_FILE.read_text())["servingEngineSpec"]["modelSpec"][0]


def test_the_sample_gives_the_engine_the_options_of_the_settings_file() -> None:
    model = the_model_of_the_sample()
    config = model["vllmConfig"]
    flags = config["extraArgs"]
    in_the_sample = {"model": model["modelURL"]} | SET_BY_THE_CHART
    in_the_sample |= {CHART_FIELDS[field]: str(config[field]) for field in CHART_FIELDS}
    in_the_sample |= {
        flag.removeprefix("--"): value
        for flag, value in zip(flags[::2], flags[1::2], strict=True)
    }
    settings = yaml.safe_load(SETTINGS_FILE.read_text())

    assert in_the_sample == {option: str(value) for option, value in settings.items()}


def test_the_sample_scales_two_or_more_replicas_on_the_waiting_requests() -> None:
    scaling = the_model_of_the_sample()["keda"]

    assert scaling["enabled"] and scaling["minReplicaCount"] >= 2
    assert WAITING in scaling["triggers"][0]["metadata"]["query"]
