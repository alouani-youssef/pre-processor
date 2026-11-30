import subprocess
import sys

import pytest

FORBIDDEN = ("settings", "fastapi", "app.use_cases", "app.app", "uvicorn")


@pytest.mark.parametrize(
    "module",
    [
        "app.language.detection",
        "app.language.processing",
        "app.language.capabilities",
        "app.extraction.duckling",
        "app.extraction.patterns",
        "app.extraction.dictionary",
    ],
)
def test_language_module_imports_nothing_app_level(module: str) -> None:
    """The language layer is independent: importing it must not load settings or HTTP."""
    code = f"import sys, {module}; print([m for m in {FORBIDDEN!r} if m in sys.modules])"
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert out == "[]", out
