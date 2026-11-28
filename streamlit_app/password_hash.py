# -*- coding: utf-8 -*-
"""暗証キー / パスワードの PBKDF2-HMAC-SHA256 ハッシュ。"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets

ALGORITHM = "pbkdf2_sha256"
PBKDF2_ROUNDS = 390_000
LEGACY_PBKDF2_ROUNDS = 120_000
SALT_BYTES = 16
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")


def hash_passcode(passcode, salt_hex=None, rounds=None):
    """salt と `pbkdf2_sha256$rounds$salt$hash` 形式の文字列を返す。"""
    rounds = int(rounds or PBKDF2_ROUNDS)
    if rounds < 1:
        raise ValueError("invalid pbkdf2 rounds")
    if salt_hex:
        salt = bytes.fromhex(str(salt_hex))
    else:
        salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        str(passcode or "").encode("utf-8"),
        salt,
        rounds,
    )
    encoded = f"{ALGORITHM}${rounds}${salt.hex()}${digest.hex()}"
    return salt.hex(), encoded


def _digest_equals(left, right):
    a = str(left or "").encode("utf-8")
    b = str(right or "").encode("utf-8")
    if len(a) != len(b):
        hmac.compare_digest(a, a)
        return False
    return hmac.compare_digest(a, b)


def _split_encoded(stored):
    text = str(stored or "")
    parts = text.split("$")
    if len(parts) != 4 or parts[0] != ALGORITHM:
        return None
    try:
        rounds = int(parts[1])
    except (TypeError, ValueError):
        return None
    salt_hex, digest_hex = parts[2], parts[3]
    if rounds < 1 or not _HEX_RE.fullmatch(salt_hex) or not _HEX_RE.fullmatch(digest_hex):
        return None
    return rounds, salt_hex, digest_hex.lower()


def _legacy_hex_pair(stored_hash, salt_hex):
    digest_hex = str(stored_hash or "")
    salt = str(salt_hex or "")
    if not (_HEX_RE.fullmatch(digest_hex) and _HEX_RE.fullmatch(salt)):
        return None
    if len(digest_hex) != 64:
        return None
    return LEGACY_PBKDF2_ROUNDS, salt, digest_hex.lower()


def verify_passcode(passcode, stored_hash, salt_hex=None):
    """照合する。戻り値は (一致したか, 再ハッシュが必要か)。"""
    parsed = _split_encoded(stored_hash)
    needs_rehash = False
    if parsed is None:
        parsed = _legacy_hex_pair(stored_hash, salt_hex)
        if parsed is None:
            return False, False
        needs_rehash = True
    rounds, salt, digest = parsed
    if rounds < PBKDF2_ROUNDS:
        needs_rehash = True
    try:
        _salt_out, encoded = hash_passcode(passcode, salt, rounds)
    except (ValueError, TypeError):
        return False, False
    check_digest = encoded.rsplit("$", 1)[-1]
    if not _digest_equals(digest, check_digest.lower()):
        return False, False
    return True, needs_rehash
