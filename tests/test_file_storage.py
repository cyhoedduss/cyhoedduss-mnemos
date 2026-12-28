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


    def test_write_and_edit_for_agent_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "cyhoedduss-storage"
            mgr = FileStorageManager(root)
            mgr.ensure_ready()

            created = mgr.write_for_agent("catatan.md", "Baris 1\n", mode="create")
            self.assertEqual(created["name"], "catatan.md")
            with self.assertRaises(ValidationError):
                mgr.write_for_agent("catatan.md", "Baru", mode="create")

            mgr.write_for_agent("catatan.md", "Baris 2\n", mode="append")
            self.assertEqual(mgr.read_for_agent("catatan.md"), "Baris 1\nBaris 2\n")

            edited = mgr.edit_for_agent("catatan.md", "Baris 2", "Baris Dua")
            self.assertEqual(edited["replacements"], 1)
            self.assertIn("Baris Dua", mgr.read_for_agent("catatan.md"))

            with self.assertRaises(ValidationError):
                mgr.write_for_agent("foto.png", "not-png")
            with self.assertRaises(ValidationError):
                mgr.edit_for_agent("catatan.md", "TidakAda", "X")

            allowed = {"flag": False}
            reg = build_readonly_agent_registry(
                file_storage=mgr,
                storage_access_checker=lambda: allowed["flag"],
            )
            self.assertIn("belum aktif", reg.get("write_storage_file").handler({"name": "a.txt", "content": "hi"}))
            self.assertIn("belum aktif", reg.get("edit_storage_file").handler({"name": "catatan.md", "old_text": "Baris 1", "new_text": "B1"}))

            allowed["flag"] = True
            w_res = reg.get("write_storage_file").handler({"name": "a.txt", "content": "Halo Dunia", "mode": "create"})
            self.assertEqual(w_res["name"], "a.txt")
            e_res = reg.get("edit_storage_file").handler({"name": "a.txt", "old_text": "Dunia", "new_text": "MNEMOS"})
            self.assertEqual(e_res["replacements"], 1)
            self.assertEqual(mgr.read_for_agent("a.txt"), "Halo MNEMOS")
            mismatch = reg.get("edit_storage_file").handler({"name": "a.txt", "old_text": "Salah", "new_text": "X"})
            self.assertIn("Teks target tidak ditemukan", mismatch)
            self.assertIn("Halo MNEMOS", mismatch)

    def test_storage_read_and_write_slash_commands(self):
        proc = CommandProcessor()
        self.assertEqual(proc.parse("/storage read 1").args, ("read", "1"))
        self.assertEqual(proc.parse("/storage read catatan.md").args, ("read", "catatan.md"))
        self.assertEqual(proc.parse("/storage write catatan.md|Halo semua").args, ("write", "catatan.md", "Halo semua"))

        with self.assertRaises(ValidationError):
            proc.parse("/storage read")
        with self.assertRaises(ValidationError):
            proc.parse("/storage write catatan.md")


if __name__ == "__main__":
    unittest.main()


def test_save_stream_blocks_symlink_directory(tmp_path):
    import io
    import pytest
    from cyhoedduss.errors import ValidationError
    from cyhoedduss.storage.file_storage import FileStorageManager

    outside = tmp_path / "outside"
    outside.mkdir()
    storage_dir = tmp_path / "storage"
    mgr = FileStorageManager(root_dir=storage_dir)
    mgr.ensure_ready()
    (storage_dir / "uploads").symlink_to(outside)

    with pytest.raises(ValidationError):
        mgr.save_stream("uploads/evil.txt", io.BytesIO(b"boom"), content_length=4)
    assert not (outside / "evil.txt").exists()


def test_edit_for_agent_preserves_crlf_line_endings(tmp_path):
    from cyhoedduss.storage.file_storage import FileStorageManager

    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    target = tmp_path / "storage" / "win.txt"
    target.write_bytes(b"satu\r\ndua\r\ntiga\r\n")

    mgr.edit_for_agent("win.txt", "dua\ntiga", "DUA\nTIGA")
    assert target.read_bytes() == b"satu\r\nDUA\r\nTIGA\r\n"


def test_read_for_agent_archive_zip_truncates_over_50_entries(tmp_path):
    import zipfile
    from cyhoedduss.storage.file_storage import FileStorageManager

    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    zpath = tmp_path / "storage" / "banyak.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for i in range(65):
            zf.writestr(f"file_{i}.txt", "ok")

    out = mgr.read_for_agent("banyak.zip")
    assert "Arsip: banyak.zip" in out
    assert "... (+15 entri lainnya)" in out


def test_read_for_agent_archive_tar_truncates_and_flags_symlink(tmp_path):
    import io
    import tarfile
    from cyhoedduss.storage.file_storage import FileStorageManager

    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    tpath = tmp_path / "storage" / "banyak.tar.gz"
    with tarfile.open(tpath, "w:gz") as tf:
        sym = tarfile.TarInfo(name="link_luar")
        sym.type = tarfile.SYMTYPE
        sym.linkname = "/etc/passwd"
        tf.addfile(sym)
        for i in range(55):
            data = b"hi"
            info = tarfile.TarInfo(name=f"f_{i}.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))

    out = mgr.read_for_agent("banyak.tar.gz")
    assert "ditandai: tautan/path tidak aman" in out
    assert "... (+6 entri lainnya)" in out
    assert "Peringatan: 1 entri" in out


def test_read_for_agent_archive_rejects_too_many_entries(tmp_path, monkeypatch):
    import io
    import tarfile
    import zipfile
    import pytest
    from cyhoedduss.errors import ValidationError
    from cyhoedduss.storage import file_storage

    mgr = file_storage.FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    monkeypatch.setattr(file_storage, "MAX_ARCHIVE_ENTRIES", 5)

    zpath = tmp_path / "storage" / "penuh.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        for i in range(6):
            zf.writestr(f"a_{i}.txt", "x")
    with pytest.raises(ValidationError, match="terlalu banyak entri"):
        mgr.read_for_agent("penuh.zip")

    tpath = tmp_path / "storage" / "penuh.tar.gz"
    with tarfile.open(tpath, "w:gz") as tf:
        for i in range(6):
            data = b"x"
            info = tarfile.TarInfo(name=f"a_{i}.txt")
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    with pytest.raises(ValidationError, match="terlalu banyak entri"):
        mgr.read_for_agent("penuh.tar.gz")


def test_read_for_agent_archive_rejects_malformed_and_oversized(tmp_path, monkeypatch):
    import zipfile
    import pytest
    from cyhoedduss.errors import ValidationError
    from cyhoedduss.storage import file_storage

    mgr = file_storage.FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    bad = tmp_path / "storage" / "rusak.zip"
    bad.write_bytes(b"bukan zip valid sama sekali")
    with pytest.raises(ValidationError, match="Gagal membaca arsip"):
        mgr.read_for_agent("rusak.zip")

    monkeypatch.setattr(file_storage, "MAX_ARCHIVE_UNPACKED_BYTES", 10)
    big = tmp_path / "storage" / "besar.zip"
    with zipfile.ZipFile(big, "w") as zf:
        zf.writestr("isi.txt", "0123456789ABCDEF")
    with pytest.raises(ValidationError, match="melebihi batas"):
        mgr.read_for_agent("besar.zip")
