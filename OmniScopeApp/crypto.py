"""Chiffrement symétrique des credentials sensibles (Fernet)."""
import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken

_fernet = None


def _get_fernet():
    global _fernet
    if _fernet is not None:
        return _fernet
    secret = os.environ.get("OMNI_ENCRYPTION_KEY", "")
    if not secret:
        try:
            from django.conf import settings
            secret = getattr(settings, "OMNI_ENCRYPTION_KEY", "") or \
                     getattr(settings, "SECRET_KEY", "omni-fallback")
        except Exception:
            secret = "omni-fallback"
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest())
    _fernet = Fernet(key)
    return _fernet


def encrypt(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode()).decode()
    except (InvalidToken, Exception):
        return ciphertext


def is_encrypted(value: str) -> bool:
    return bool(value) and value.startswith("gAAAAA")
