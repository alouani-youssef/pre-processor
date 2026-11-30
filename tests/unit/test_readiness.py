import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
from sqlalchemy import create_engine

from app.readiness import DependencyStatus, ReadinessService, check_database, check_duckling


def test_check_database_ok() -> None:
    assert check_database(create_engine("sqlite://")).ok is True


def test_check_database_fails_fast() -> None:
    engine = create_engine(
        "postgresql+psycopg://u:secret@127.0.0.1:1/x", connect_args={"connect_timeout": 1}
    )
    started = time.monotonic()
    status = check_database(engine)
    assert status.ok is False
    assert "secret" not in (status.detail or "")
    assert time.monotonic() - started < 3


def client_returning(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


def test_check_duckling_ok() -> None:
    client = client_returning(httpx.MockTransport(lambda r: httpx.Response(200, text="quack!")))
    assert check_duckling(client, "http://duckling:8000").ok is True


def test_check_duckling_down() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    status = check_duckling(client_returning(httpx.MockTransport(refuse)), "http://duckling:8000")
    assert status.ok is False


def test_check_duckling_server_error() -> None:
    client = client_returning(httpx.MockTransport(lambda r: httpx.Response(500)))
    assert check_duckling(client, "http://duckling:8000").ok is False


@pytest.fixture
def blackhole() -> Iterator[int]:
    """A TCP server that accepts connections and never sends a byte."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    accepted: list[socket.socket] = []
    stop = threading.Event()

    def accept_forever() -> None:
        server.settimeout(0.1)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
                accepted.append(conn)
            except OSError:
                continue

    thread = threading.Thread(target=accept_forever, daemon=True)
    thread.start()
    yield server.getsockname()[1]
    stop.set()
    thread.join()
    for conn in accepted:
        conn.close()
    server.close()


def test_check_returns_not_ready_within_deadline_when_dependencies_hang(blackhole: int) -> None:
    # No driver-level timeouts at all: only the service's own deadline may end the wait.
    engine = create_engine(f"postgresql+psycopg://u:p@127.0.0.1:{blackhole}/x")
    client = httpx.Client(timeout=30)
    service = ReadinessService(
        engine, client, f"http://127.0.0.1:{blackhole}", deadline_seconds=1.0
    )
    started = time.monotonic()
    report = service.check()
    assert time.monotonic() - started < 2
    assert report.status == "not_ready"
    assert report.dependencies["database"] == DependencyStatus(ok=False, detail="Timeout")
    assert report.dependencies["duckling"] == DependencyStatus(ok=False, detail="Timeout")


def test_static_entries_are_reported_and_gate_readiness() -> None:
    ok = httpx.MockTransport(lambda request: httpx.Response(200, text="quack!"))
    failed = DependencyStatus(ok=False, detail="FileNotFoundError")
    service = ReadinessService(
        create_engine("sqlite://"),
        httpx.Client(transport=ok),
        "http://duckling",
        static={"fasttext_model": failed, "spacy_models": DependencyStatus(ok=True)},
    )
    report = service.check()
    assert report.status == "not_ready"
    assert report.dependencies["fasttext_model"] == failed
    assert report.dependencies["spacy_models"].ok is True
    assert report.dependencies["database"].ok and report.dependencies["duckling"].ok
