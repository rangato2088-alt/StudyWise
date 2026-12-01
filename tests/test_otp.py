from app.services.otp_service import (
    generate_otp,
    hash_otp,
    verify_otp
)


def test_otp_format():
    otp = generate_otp()

    assert len(otp) == 6
    assert otp.isdigit()


def test_otp_hashing():
    otp = generate_otp()
    hashed = hash_otp(otp, "test-context")

    assert hashed != otp
    assert len(hashed) == 64


def test_correct_otp():
    hashed = hash_otp("123456", "test-context")

    assert verify_otp("123456", hashed, "test-context")


def test_incorrect_otp():
    hashed = hash_otp("123456", "test-context")

    assert not verify_otp("654321", hashed, "test-context")


def test_different_context():
    hashed = hash_otp("123456", "user-1")

    assert not verify_otp("123456", hashed, "user-2")