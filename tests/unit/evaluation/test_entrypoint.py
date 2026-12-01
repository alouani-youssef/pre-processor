import importlib
import tomllib
from pathlib import Path


def test_evaluation_console_script_resolves_to_callable_main() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    target = project["project"]["scripts"]["evaluation"]
    module_name, function_name = target.split(":", maxsplit=1)

    entrypoint = getattr(importlib.import_module(module_name), function_name)

    assert callable(entrypoint)
