from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse


def mount_ui(app: FastAPI, dist_dir: Path) -> bool:
    """Serve the built Studio UI at /ui with SPA fallback; no-op if it is not built."""
    index = dist_dir / "index.html"
    if not index.is_file():
        return False
    root = dist_dir.resolve()

    @app.get("/ui/{path:path}", include_in_schema=False)
    def serve_ui(path: str) -> FileResponse:
        try:
            candidate = (root / path).resolve()
            servable = bool(path) and candidate.is_relative_to(root) and candidate.is_file()
        except (ValueError, OSError):  # e.g. an embedded null byte
            servable = False
        if servable:
            return FileResponse(candidate)
        if path.startswith("assets/"):
            raise HTTPException(status_code=404)
        return FileResponse(root / "index.html")

    @app.get("/", include_in_schema=False)
    def redirect_to_ui() -> RedirectResponse:
        return RedirectResponse("/ui/")

    return True
