
from app import create_app
from app.extensions import limiter


def test_rate_limit():
    app = create_app()

    @app.get("/test-rate-limit")
    @limiter.limit("3 per minute")
    def test_endpoint():
        return {"message": "Request accepted"}

    with app.test_client() as client:

        for _ in range(3):
            response = client.get("/test-rate-limit")
            assert response.status_code == 200

        response = client.get("/test-rate-limit")

        assert response.status_code == 429
