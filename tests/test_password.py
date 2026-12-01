from app.services.password_service import (
    hash_password,
    verify_password
)


def test_password_hashing():
    password = "ExamplePassword123!"
    hashed = hash_password(password)

    assert hashed != password
    assert len(hashed) <= 255


def test_correct_password():
    password = "ExamplePassword123!"
    hashed = hash_password(password)

    assert verify_password(hashed, password)


def test_incorrect_password():
    hashed = hash_password("ExamplePassword123!")

    assert not verify_password(hashed, "WrongPassword")


def test_unique_hashes():
    password = "ExamplePassword123!"

    assert hash_password(password) != hash_password(password)