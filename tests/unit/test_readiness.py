import time

import httpx
from sqlalchemy import create_engine

from app.readiness import check_database, check_duckling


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
