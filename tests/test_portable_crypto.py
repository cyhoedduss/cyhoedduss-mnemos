import tempfile
import unittest
from pathlib import Path

from cyhoedduss.commands import CommandProcessor
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.portable_crypto import (
    decrypt_file_to_bytes,
    decrypt_file_to_text,
    encrypt_file_to_file,
    encrypt_text_to_file,
    normalize_cyenc_name,
)


class TestPortableCrypto(unittest.TestCase):
    def test_encrypt_and_decrypt_text_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / normalize_cyenc_name("kredensial")
            self.assertEqual(dest.name, "kredensial.cyenc")

            secret = "github-recovery: 1111-2222\napi_key=secret-xyz"
            res = encrypt_text_to_file(secret, dest, "passphrase-kuat-123")
            self.assertTrue(dest.is_file())
            self.assertGreater(res["size_bytes"], 34)
            self.assertNotIn(b"1111-2222", dest.read_bytes())

            plain = decrypt_file_to_text(dest, "passphrase-kuat-123")
            self.assertEqual(plain, secret)

            with self.assertRaises(ValidationError):
                decrypt_file_to_text(dest, "passphrase-salah")

    def test_encrypt_file_and_corrupt_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "note.txt"
            src.write_bytes(b"rahasia penting\nbaris 2")
            dest = Path(tmp) / "note.txt.cyenc"

            encrypt_file_to_file(src, dest, "sandi-aman-999")
            self.assertEqual(decrypt_file_to_bytes(dest, "sandi-aman-999"), b"rahasia penting\nbaris 2")

            corrupt = bytearray(dest.read_bytes())
            corrupt[-1] ^= 0xFF
            dest.write_bytes(bytes(corrupt))
            with self.assertRaises(ValidationError):
                decrypt_file_to_bytes(dest, "sandi-aman-999")

    def test_brankas_command_parsing(self):
        proc = CommandProcessor()
        self.assertEqual(proc.parse("/brankas").args, ("list",))
        self.assertEqual(proc.parse("/brankas list").args, ("list",))
        self.assertEqual(proc.parse("/brankas encrypt").args, ("encrypt",))
        self.assertEqual(proc.parse("/brankas decrypt").args, ("decrypt",))


if __name__ == "__main__":
    unittest.main()
