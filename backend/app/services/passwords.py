"""Хранение пароля: версия формата, индивидуальная соль, библиотечный PBKDF2."""
import hashlib
import secrets

ROUNDS = 600_000


def encode(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ROUNDS)
    return f"pbkdf2_sha256${ROUNDS}${salt.hex()}${digest.hex()}"


def matches(password: str, encoded: str) -> bool:
    try:
        method, rounds, salt, stored = encoded.split("$")
        if method != "pbkdf2_sha256" or int(rounds) != ROUNDS:
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ROUNDS)
        return secrets.compare_digest(digest, bytes.fromhex(stored))
    except ValueError:
        return False


def recovery_digest(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()
