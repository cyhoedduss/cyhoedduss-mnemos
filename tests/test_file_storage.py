import io
import tarfile
import tempfile
import unittest
from pathlib import Path
import zipfile

from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.file_storage import FileStorageManager


class TestFileStorage(unittest.TestCase):
    def test_list_and_resolve_files_with_traversal_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cyhoedduss-storage"
            mgr = FileStorageManager(root)
            mgr.ensure_ready()

            (root / "catatan.txt").write_text("Halo CYHOEDDUSS", encoding="utf-8")
            (root / "laporan.md").write_text("# Laporan", encoding="utf-8")

            files = mgr.list_files()
            self.assertEqual([f["name"] for f in files], ["catatan.txt", "laporan.md"])
            self.assertEqual(mgr.resolve_file("1").name, "catatan.txt")
            self.assertEqual(mgr.resolve_file("laporan.md").name, "laporan.md")

            with self.assertRaises(ValidationError):
                mgr.resolve_file("../rahasia.txt")

    def test_read_for_agent_text_zip_targz_and_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cyhoedduss-storage"
            mgr = FileStorageManager(root)
            mgr.ensure_ready()

            (root / "kode.py").write_text("print('ok')\n", encoding="utf-8")
            (root / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n")

            zpath = root / "paket.zip"
            with zipfile.ZipFile(zpath, "w") as zf:
                zf.writestr("a.txt", "hello")

            tpath = root / "arsip.tar.gz"
            with tarfile.open(tpath, "w:gz") as tf:
                data = b"tar content"
                info = tarfile.TarInfo("readme.md")
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))

            self.assertIn("print('ok')", mgr.read_for_agent("kode.py"))
            self.assertIn("a.txt", mgr.read_for_agent("paket.zip"))
            self.assertIn("readme.md", mgr.read_for_agent("arsip.tar.gz"))
            self.assertIn("File gambar", mgr.read_for_agent("foto.png"))

    def test_storage_commands_parsing(self):
        proc = CommandProcessor()
        self.assertEqual(proc.parse("/storage").args, ("list",))
        self.assertEqual(proc.parse("/storage list").args, ("list",))
        self.assertEqual(proc.parse("/storage info").args, ("info",))
        self.assertEqual(proc.parse("/storage access on").args, ("access", "on"))
        self.assertEqual(proc.parse("/storage access off").args, ("access", "off"))
        self.assertEqual(proc.parse("/storage access status").args, ("access", "status"))

        with self.assertRaises(ValidationError):
            proc.parse("/storage access maybe")
        with self.assertRaises(ValidationError):
            proc.parse("/storage upload 1")

    def test_agent_storage_tools_respect_user_permission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cyhoedduss-storage"
            mgr = FileStorageManager(root)
            mgr.ensure_ready()
            (root / "catatan.md").write_text("Dokumen kerja", encoding="utf-8")

            allowed = {"flag": False}
            reg = build_readonly_agent_registry(
                file_storage=mgr,
                storage_access_checker=lambda: allowed["flag"],
            )

            denied_list = reg.get("list_storage_files").handler({})
            self.assertIn("belum aktif", denied_list)
            denied_read = reg.get("read_storage_file").handler({"name": "catatan.md"})
            self.assertIn("belum aktif", denied_read)

            allowed["flag"] = True
            ok_list = reg.get("list_storage_files").handler({})
            self.assertEqual(ok_list["count"], 1)
            ok_read = reg.get("read_storage_file").handler({"name": "catatan.md"})
            self.assertEqual(ok_read, "Dokumen kerja")


if __name__ == "__main__":
    unittest.main()
