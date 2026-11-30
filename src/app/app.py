import uvicorn

from settings import settings


def main() -> None:
    """Run the Uvicorn server using loaded settings."""
    uvicorn.run("app.server:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    main()
