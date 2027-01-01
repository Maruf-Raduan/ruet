"""Password hashes with scrypt from the standard library: salt$hash, both in hex."""

import asyncio
import hashlib
import secrets

# About a quarter of a second per guess. Tests lower it.
WORK_FACTOR = 2**14


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=WORK_FACTOR, r=8, p=5)


def _hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def _matches(password: str, stored: str) -> bool:
    salt, expected = stored.split("$")
    found = _scrypt(password, bytes.fromhex(salt))
    return secrets.compare_digest(found, bytes.fromhex(expected))


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hash, password)


async def password_matches(password: str, stored: str | None) -> bool:
    """An unknown email costs the same time, so the answer doesn't show who has an account."""
    if stored is None:
        await asyncio.to_thread(_hash, password)
        return False
    return await asyncio.to_thread(_matches, password, stored)
