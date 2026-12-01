from flask import Flask, url_for
from app.asset_cache import configure_asset_cache


def test_versioned_assets_and_dynamic_responses(tmp_path):
    (tmp_path / "sample.css").write_text("body{color:red}", encoding="utf-8")
    app = Flask(__name__, static_folder=str(tmp_path), static_url_path="/static")
    configure_asset_cache(app)

    @app.get("/private")
    def private():
        return "private", 200, {"Cache-Control": "no-store"}

    with app.test_request_context():
        first = url_for("static", filename="sample.css")
    assert "?v=" in first
    client = app.test_client()
    response = client.get(first)
    assert response.status_code == 200
    assert response.cache_control.max_age == 86400
    assert response.cache_control.public
    assert client.get("/static/sample.css").cache_control.max_age is None
    assert client.get("/private").cache_control.no_store
    assert not client.get("/static/missing.css?v=wrong").cache_control.public
    (tmp_path / "sample.css").write_text("body{color:blue}", encoding="utf-8")
    with app.test_request_context():
        second = url_for("static", filename="sample.css")
    assert second != first
    assert client.get(first).cache_control.max_age is None
    assert client.get(second).cache_control.max_age == 86400


def test_non_asset_paths_do_not_get_versions(tmp_path):
    (tmp_path / "private.txt").write_text("example", encoding="utf-8")
    app = Flask(__name__, static_folder=str(tmp_path), static_url_path="/static")
    configure_asset_cache(app)
    with app.test_request_context():
        assert "?v=" not in url_for("static", filename="private.txt")
        assert "?v=" not in url_for("static", filename="missing.css")
