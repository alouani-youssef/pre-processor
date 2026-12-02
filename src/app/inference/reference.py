"""Model references in Docker-tag form: `<use_case>[:<version>]`.

The model name is the use case name. A bare name normalizes to `<name>:latest`, and
`latest` means the use case's active version (it is reserved, never a trained version).
"""

import re

LATEST = "latest"
NAME_PATTERN = r"[A-Za-z0-9_-]{1,100}"
VERSION_PATTERN = r"[A-Za-z0-9][A-Za-z0-9._+-]{0,99}"
REFERENCE_PATTERN = rf"^{NAME_PATTERN}(:{VERSION_PATTERN})?$"
_REFERENCE = re.compile(REFERENCE_PATTERN)


class InvalidModelReferenceError(ValueError):
    """The string is not `<use_case>[:<version>]`."""


def normalize_reference(reference: str) -> str:
    """`"x"` -> `"x:latest"`; `"x:v1"` stays `"x:v1"`."""
    if not _REFERENCE.fullmatch(reference):
        raise InvalidModelReferenceError(f"invalid model reference: {reference!r}")
    return reference if ":" in reference else f"{reference}:{LATEST}"


def parse_reference(reference: str) -> tuple[str, str | None]:
    """Return `(use_case, version)`; `version` is None for `latest` (the active version)."""
    name, _, tag = normalize_reference(reference).partition(":")
    return name, None if tag == LATEST else tag


def format_reference(use_case: str, version: str) -> str:
    return f"{use_case}:{version}"
