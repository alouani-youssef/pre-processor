"""Immutable model packaging and checksum verification (spec §7.5)."""

from .package import (
    FileChecksum,
    PackageError,
    PackageManifest,
    build_package,
    manifest_checksum,
    verify_package,
)

__all__ = [
    "FileChecksum",
    "PackageError",
    "PackageManifest",
    "build_package",
    "manifest_checksum",
    "verify_package",
]
