"""Credentials that travel with a library. Their encryption key stays beside the encrypted file."""
import os
from pathlib import Path
import sys

from jmfolio.library.library_store import atomic

HEADER = b"JMFolio-LibrarySecret/1\n"
MAX_FILE = 65536
NONCE_SIZE = 12
TAG_SIZE = 16


def legacy_keyring():
    """Access previously saved OS entries only for migration or deletion."""
    from keyring.core import load_keyring
    if sys.platform == "win32":
        return load_keyring("keyring.backends.Windows.WinVaultKeyring")
    if sys.platform == "darwin":
        return load_keyring("keyring.backends.macOS.Keyring")
    return load_keyring("keyring.backends.SecretService.Keyring")


def read_bytes(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Saved credential file is too large")
    return data


def cipher(key, nonce, context):
    from Crypto.Cipher import AES
    result = AES.new(key, AES.MODE_GCM, nonce=nonce, mac_len=TAG_SIZE)
    result.update(context)
    return result


def decrypt(raw, key, header, context):
    start = len(header)
    tag = start + NONCE_SIZE
    body = tag + TAG_SIZE
    if len(key) != 32 or not raw.startswith(header) or len(raw) <= body:
        raise ValueError("Invalid saved credential file")
    return cipher(key, raw[start:tag], header + context).decrypt_and_verify(raw[body:], raw[tag:body])


class LibrarySecret:
    """One private key per entry. The open library's lock serializes writes and deletions."""

    def __init__(self, base):
        base = Path(base)
        self.file = base.with_name(base.name + ".enc")
        self.key_file = base.with_name(base.name + ".key")
        self.context = base.name.encode("utf-8")  # Stable when a library changes drives or devices.

    def read(self):
        try:
            raw = read_bytes(self.file, MAX_FILE)
        except FileNotFoundError:
            return None
        return decrypt(raw, read_bytes(self.key_file, 32), HEADER, self.context)

    def save(self, clear):
        if not clear or len(HEADER) + NONCE_SIZE + TAG_SIZE + len(clear) > MAX_FILE:
            raise ValueError("Invalid credential length")
        try:
            key = read_bytes(self.key_file, 32)
        except (FileNotFoundError, ValueError):
            key = b""
        new_key = len(key) != 32
        if new_key:
            key = os.urandom(32)
        nonce = os.urandom(NONCE_SIZE)
        data, tag = cipher(key, nonce, HEADER + self.context).encrypt_and_digest(clear)
        if new_key:
            atomic(self.key_file, key)
        try:
            atomic(self.file, HEADER + nonce + tag + data)
        except OSError:
            if new_key:
                self.key_file.unlink(missing_ok=True)
            raise

    def forget(self):
        self.file.unlink(missing_ok=True)
        self.key_file.unlink(missing_ok=True)
