from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ui import mount_ui


def _make_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>studio</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    return dist


def test_ui_served_and_spa_fallback(tmp_path):
    dist = _make_dist(tmp_path)
    app = FastAPI()
    assert mount_ui(app, dist)
    c = TestClient(app)
    assert "studio" in c.get("/ui/").text
    assert c.get("/ui/assets/app.js").status_code == 200
    assert "studio" in c.get("/ui/reservation_management/models/v1.0.0").text
    assert c.get("/ui/assets/nope.js").status_code == 404
    (tmp_path / "secret.txt").write_text("SECRET")
    assert "SECRET" not in c.get("/ui/..%2fsecret.txt").text
    assert "SECRET" not in c.get("/ui/../secret.txt").text
    assert "studio" in c.get("/ui/%00").text  # null byte falls back, never a 500
    r = c.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/ui/"


def test_ui_not_mounted_without_build(tmp_path):
    app = FastAPI()
    assert mount_ui(app, tmp_path / "missing") is False
    assert TestClient(app).get("/ui/").status_code == 404
