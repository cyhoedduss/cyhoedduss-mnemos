"""Standalone portable file/text encryption (.cyenc) for CYHOEDDUSS-MNEMOS.

Completely isolated from CredentialVault, Smart Memory, History, and Agent AI.
Format: MAGIC (6 bytes: b"CYENC1") + SALT (16 bytes) + NONCE (12 bytes) + AES-256-GCM ciphertext.
"""

from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from ..errors import ValidationError


MAGIC = b"CYENC1"
SALT_SIZE = 16
NONCE_SIZE = 12
KEY_SIZE = 32
SCRYPT_N = 2**15
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSPHRASE_LEN = 8
MAX_PORTABLE_BYTES = 50 * 1024 * 1024  # 50 MB


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    kdf = Scrypt(
        salt=salt,
        length=KEY_SIZE,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def normalize_cyenc_name(filename: str) -> str:
    raw = (filename or "").strip()
    if not raw or "\x00" in raw:
        raise ValidationError("Nama file tidak valid.")
    clean = raw.replace("\\", "/").split("/")[-1].strip()
    if not clean or clean in (".", ".."):
        raise ValidationError("Nama file tidak valid.")
    if any(ord(ch) < 32 for ch in clean):
        raise ValidationError("Nama file mengandung karakter tidak valid.")
    if not clean.lower().endswith(".cyenc"):
        clean = f"{clean}.cyenc"
    return clean


def encrypt_bytes_to_file(
    data: bytes,
    dest_path: Path,
    passphrase: str,
) -> dict:
    if not isinstance(data, (bytes, bytearray)):
        raise ValidationError("Data enkripsi harus berupa bytes.")
    if len(data) > MAX_PORTABLE_BYTES:
        raise ValidationError("Ukuran data melebihi batas maksimal 50 MB.")
    if not isinstance(passphrase, str) or len(passphrase) < MIN_PASSPHRASE_LEN:
        raise ValidationError(
            f"Passphrase minimal {MIN_PASSPHRASE_LEN} karakter."
        )
    if dest_path.is_symlink():
        raise ValidationError("Symlink tidak diizinkan.")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    salt = os.urandom(SALT_SIZE)
    nonce = os.urandom(NONCE_SIZE)
    key = _derive_key(passphrase, salt)
    ciphertext = AESGCM(key).encrypt(nonce, bytes(data), MAGIC)
    payload = MAGIC + salt + nonce + ciphertext
    tmp_path = dest_path.with_name(f".{dest_path.name}.{secrets.token_hex(8)}.tmp")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp_path, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, dest_path)
    except Exception:
        if fd >= 0:
            os.close(fd)
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return {
        "name": dest_path.name,
        "path": str(dest_path),
        "size_bytes": len(payload),
    }


def encrypt_text_to_file(
    text: str,
    dest_path: Path,
    passphrase: str,
) -> dict:
    if not isinstance(text, str) or not text:
        raise ValidationError("Teks yang akan dienkripsi tidak boleh kosong.")
    return encrypt_bytes_to_file(text.encode("utf-8"), dest_path, passphrase)


def encrypt_file_to_file(
    source_path: Path,
    dest_path: Path,
    passphrase: str,
) -> dict:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(source_path, flags)
    except OSError as exc:
        raise ValidationError(f"File sumber tidak ditemukan: {source_path.name}") from exc
    with os.fdopen(fd, "rb") as handle:
        st = os.fstat(handle.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ValidationError(f"File sumber tidak ditemukan: {source_path.name}")
        if st.st_size > MAX_PORTABLE_BYTES:
            raise ValidationError("Ukuran file melebihi batas maksimal 50 MB.")
        raw = handle.read(MAX_PORTABLE_BYTES + 1)
    if len(raw) > MAX_PORTABLE_BYTES:
        raise ValidationError("Ukuran file melebihi batas maksimal 50 MB.")
    return encrypt_bytes_to_file(raw, dest_path, passphrase)


def decrypt_file_to_bytes(source_path: Path, passphrase: str) -> bytes:
    if not isinstance(passphrase, str) or not passphrase:
        raise ValidationError("Passphrase wajib diisi.")
    header_len = len(MAGIC) + SALT_SIZE + NONCE_SIZE
    max_enc_bytes = MAX_PORTABLE_BYTES + header_len + 16  # 16-byte GCM tag
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(source_path, flags)
    except OSError as exc:
        raise ValidationError(f"File tidak ditemukan: {source_path.name}") from exc
    with os.fdopen(fd, "rb") as handle:
        st = os.fstat(handle.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ValidationError(f"File tidak ditemukan: {source_path.name}")
        if st.st_size > max_enc_bytes:
            raise ValidationError("Ukuran file .cyenc melebihi batas maksimal.")
        raw = handle.read(max_enc_bytes + 1)
    if len(raw) > max_enc_bytes:
        raise ValidationError("Ukuran file .cyenc melebihi batas maksimal.")
    if len(raw) <= header_len or not raw.startswith(MAGIC):
        raise ValidationError("Format file .cyenc tidak valid atau rusak.")

    salt = raw[len(MAGIC) : len(MAGIC) + SALT_SIZE]
    nonce = raw[len(MAGIC) + SALT_SIZE : header_len]
    ciphertext = raw[header_len:]
    key = _derive_key(passphrase, salt)
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, MAGIC)
    except InvalidTag as exc:
        raise ValidationError("Passphrase salah atau file .cyenc rusak.") from exc


def decrypt_file_to_text(source_path: Path, passphrase: str) -> str:
    raw = decrypt_file_to_bytes(source_path, passphrase)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("Isi file bukan teks UTF-8 yang valid.") from exc
