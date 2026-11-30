"""Readiness checks for external dependencies (Postgres, Duckling)."""

from typing import Literal, Protocol

import httpx
from fastapi import Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError


class DependencyStatus(BaseModel):
    model_config = ConfigDict(frozen=True)

    ok: bool
    detail: str | None = None


class ReadinessReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: Literal["ready", "not_ready"]
    dependencies: dict[str, DependencyStatus]


def check_database(engine: Engine) -> DependencyStatus:
    """Run `SELECT 1`. The detail is the error class only, never the URL or credentials."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        return DependencyStatus(ok=False, detail=type(exc).__name__)
    return DependencyStatus(ok=True)


def check_duckling(client: httpx.Client, base_url: str) -> DependencyStatus:
    """Duckling answers `quack!` on its root path when it is up."""
    try:
        response = client.get(base_url.rstrip("/") + "/")
    except httpx.HTTPError as exc:
        return DependencyStatus(ok=False, detail=type(exc).__name__)
    if response.status_code != 200:
        return DependencyStatus(ok=False, detail=f"HTTP {response.status_code}")
    return DependencyStatus(ok=True)


class ReadinessChecker(Protocol):
    def check(self) -> ReadinessReport: ...


class ReadinessService:
    def __init__(self, engine: Engine, client: httpx.Client, duckling_url: str) -> None:
        self._engine = engine
        self._client = client
        self._duckling_url = duckling_url

    def check(self) -> ReadinessReport:
        dependencies = {
            "database": check_database(self._engine),
            "duckling": check_duckling(self._client, self._duckling_url),
        }
        ready = all(dep.ok for dep in dependencies.values())
        return ReadinessReport(status="ready" if ready else "not_ready", dependencies=dependencies)


def get_readiness_service(request: Request) -> ReadinessChecker:
    service: ReadinessChecker = request.app.state.readiness
    return service
