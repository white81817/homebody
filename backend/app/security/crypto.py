"""Envelope encryption for stored files (optional; ``HOMEBODY_DATA_KEY``).

Each file gets a fresh 256-bit data key (DEK). The file is sealed with
AES-256-GCM under the DEK, and the DEK is wrapped with AES-256-GCM under the key
encryption key (KEK) from the environment. Both seals use the storage path
(``<project>/<name>``) as associated data, so ciphertexts cannot be swapped
between projects or files undetected.

Layout::

    b"HBENC1\\0" | kek_id (8) | wrap_nonce (12) | wrapped_dek (48) | nonce (12) | ciphertext+tag

``kek_id`` = first 8 bytes of SHA-256(KEK) selects the current or previous key
(``HOMEBODY_DATA_KEY_PREVIOUS``) during rotation; ``python -m app.maintenance
reencrypt`` rewrites every file under the current key.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"HBENC1\0"
_HEADER = len(MAGIC) + 8 + 12 + 48 + 12


class DecryptionError(Exception):
    pass


def parse_key(value: str) -> bytes:
    try:
        key = base64.b64decode(value.strip(), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("HOMEBODY_DATA_KEY must be base64") from e
    if len(key) != 32:
        raise ValueError("HOMEBODY_DATA_KEY must decode to 32 bytes")
    return key


def _kid(kek: bytes) -> bytes:
    return hashlib.sha256(kek).digest()[:8]


class EnvelopeCipher:
    def __init__(self, current: bytes, previous: bytes | None = None):
        self.current = current
        self.kid = _kid(current)
        self.keys = {self.kid: current}
        if previous:
            self.keys.setdefault(_kid(previous), previous)

    @classmethod
    def from_settings(cls, settings) -> EnvelopeCipher | None:
        if settings.homebody_data_key is None:
            return None
        prev = settings.homebody_data_key_previous
        return cls(
            parse_key(settings.homebody_data_key.get_secret_value()),
            parse_key(prev.get_secret_value()) if prev else None,
        )

    def encrypt(self, data: bytes, aad: bytes) -> bytes:
        dek = AESGCM.generate_key(bit_length=256)
        wrap_nonce, nonce = os.urandom(12), os.urandom(12)
        wrapped = AESGCM(self.current).encrypt(wrap_nonce, dek, self.kid + aad)
        return MAGIC + self.kid + wrap_nonce + wrapped + nonce + AESGCM(dek).encrypt(nonce, data, aad)

    def decrypt(self, blob: bytes, aad: bytes) -> bytes:
        if not is_encrypted(blob) or len(blob) < _HEADER + 16:
            raise DecryptionError("not an encrypted file")
        p = len(MAGIC)
        kid = blob[p : p + 8]
        kek = self.keys.get(kid)
        if kek is None:
            raise DecryptionError("unknown key id")
        wrap_nonce, wrapped = blob[p + 8 : p + 20], blob[p + 20 : p + 68]
        nonce, sealed = blob[p + 68 : p + 80], blob[p + 80 :]
        try:
            dek = AESGCM(kek).decrypt(wrap_nonce, wrapped, kid + aad)
            return AESGCM(dek).decrypt(nonce, sealed, aad)
        except InvalidTag as e:
            raise DecryptionError("authentication failed") from e

    def needs_rewrap(self, blob: bytes) -> bool:
        return not is_encrypted(blob) or blob[len(MAGIC) : len(MAGIC) + 8] != self.kid


def is_encrypted(blob: bytes) -> bool:
    return blob.startswith(MAGIC)
