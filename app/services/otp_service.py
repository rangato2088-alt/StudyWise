import os
import secrets
import hashlib
import hmac
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def generate_otp() -> str:
    return f"{secrets.randbelow(1000000):06d}"


def hash_otp(otp: str, context: str) -> str:
    secret_key = bytes.fromhex(
        os.environ["OTP_SECRET_KEY"]
    )

    message = f"{context}:{otp}".encode("utf-8")

    return hmac.new(
        secret_key,
        message,
        hashlib.sha256
    ).hexdigest()


def verify_otp(otp: str, stored_hash: str, context: str) -> bool:
    return hmac.compare_digest(
        hash_otp(otp, context),
        stored_hash
    )