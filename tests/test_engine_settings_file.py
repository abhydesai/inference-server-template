"""Rules 11 and 12: the engine's settings file, and no import of the engine."""

import ast
from pathlib import Path

import yaml

REPO = Path(__file__).parent.parent
SETTINGS_FILE = REPO / "serving" / "vllm.yaml"


def test_every_option_in_the_settings_file_has_a_comment_above_it() -> None:
    lines = SETTINGS_FILE.read_text().splitlines()
    options = yaml.safe_load(SETTINGS_FILE.read_text())

    for option in options:
        at = next(i for i, line in enumerate(lines) if line.startswith(f"{option}:"))
        assert lines[at - 1].startswith("#"), f"{option} has no reason above it"


def test_the_settings_file_holds_no_key() -> None:
    options = yaml.safe_load(SETTINGS_FILE.read_text())

    assert not [option for option in options if "key" in option.lower()]


def test_the_cap_on_requests_in_flight_is_above_the_width_of_the_batch() -> None:
    options = yaml.safe_load(SETTINGS_FILE.read_text())

    assert options["max-num-queued-reqs"] > options["max-num-seqs"]


def test_no_module_of_the_package_imports_the_engine() -> None:
    for module in (REPO / "inference_client").glob("*.py"):
        for node in ast.walk(ast.parse(module.read_text())):
            names = [alias.name for alias in getattr(node, "names", [])]
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            elif not isinstance(node, ast.Import):
                continue
            assert not [n for n in names if n.split(".")[0] == "vllm"], module.name
