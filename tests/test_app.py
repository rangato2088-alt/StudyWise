from app import create_app


def test_home():
    app = create_app()

    with app.test_client() as client:
        response = client.get("/")

        assert response.status_code == 200
        assert b"Welcome to StudyWise!" in response.data


def test_database_connection():
    app = create_app()

    with app.test_client() as client:
        response = client.get("/health")

        assert response.status_code == 200
        assert response.get_json()["database"] == "connected"