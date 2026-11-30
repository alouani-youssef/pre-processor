import uvicorn

from settings import get_settings


def main() -> None:
    """Run the Uvicorn server using loaded settings."""
    s = get_settings()
    uvicorn.run("app.server:app", host=s.host, port=s.port, reload=False)


if __name__ == "__main__":
    main()
