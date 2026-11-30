"""Readiness checks for external dependencies (Postgres, Duckling)."""

from concurrent.futures import Future, ThreadPoolExecutor, wait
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
    """Runs all checks concurrently under one overall deadline.

    Driver timeouts do not cover every hang (e.g. a pooled connection to a frozen
    Postgres blocks on a socket read), so a check that misses the deadline is reported
    as failed. Its worker thread is abandoned; the small fixed pool bounds that leak.
    """

    def __init__(
        self,
        engine: Engine,
        client: httpx.Client,
        duckling_url: str,
        deadline_seconds: float = 3.0,
    ) -> None:
        self._engine = engine
        self._client = client
        self._duckling_url = duckling_url
        self._deadline_seconds = deadline_seconds
        self._executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="readiness")

    def check(self) -> ReadinessReport:
        futures: dict[str, Future[DependencyStatus]] = {
            "database": self._executor.submit(check_database, self._engine),
            "duckling": self._executor.submit(check_duckling, self._client, self._duckling_url),
        }
        wait(futures.values(), timeout=self._deadline_seconds)
        dependencies = {
            name: future.result() if future.done() else DependencyStatus(ok=False, detail="Timeout")
            for name, future in futures.items()
        }
        ready = all(dep.ok for dep in dependencies.values())
        return ReadinessReport(status="ready" if ready else "not_ready", dependencies=dependencies)

    def close(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)


def get_readiness_service(request: Request) -> ReadinessChecker:
    service: ReadinessChecker = request.app.state.readiness
    return service
