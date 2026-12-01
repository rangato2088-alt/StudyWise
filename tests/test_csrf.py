
from app import create_app
from flask_wtf.csrf import generate_csrf


def create_test_app():
    app = create_app()

    @app.get("/test-csrf")
    def get_token():
        return {"csrf_token": generate_csrf()}

    @app.post("/test-csrf")
    def submit_form():
        return {"message": "Form accepted"}

    return app


def test_missing_csrf_token():
    app = create_test_app()

    with app.test_client() as client:
        response = client.post("/test-csrf")

        assert response.status_code == 400


def test_invalid_csrf_token():
    app = create_test_app()

    with app.test_client() as client:
        client.get("/test-csrf")

        response = client.post(
            "/test-csrf",
            data={"csrf_token": "invalid-token"}
        )

        assert response.status_code == 400


def test_valid_csrf_token():
    app = create_test_app()

    with app.test_client() as client:
        response = client.get("/test-csrf")
        token = response.get_json()["csrf_token"]

        response = client.post(
            "/test-csrf",
            data={"csrf_token": token}
        )

        assert response.status_code == 200
