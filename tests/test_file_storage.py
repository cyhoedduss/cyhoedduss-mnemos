import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
import zipfile

from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.file_storage import FileStorageManager, MAX_STORAGE_FILE_BYTES
from cyhoedduss.web_chat.handlers import create_handler
from cyhoedduss.web_chat.server import LocalWebChatServer


class TestFileStorage(unittest.TestCase):
    def test_upload_list_download_and_duplicate_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
            src_dir = Path(tmp) / "src"
            dl_dir = Path(tmp) / "dl"
            src_dir.mkdir()
            dl_dir.mkdir()

            sample = src_dir / "catatan.txt"
            sample.write_text("Halo CYHOEDDUSS", encoding="utf-8")

            mgr = FileStorageManager(root)
            res1 = mgr.upload_from_path(str(sample))
            res2 = mgr.upload_from_path(str(sample))

            self.assertEqual(res1["name"], "catatan.txt")
            self.assertEqual(res2["name"], "catatan_1.txt")

            files = mgr.list_files()
            self.assertEqual(len(files), 2)
            self.assertEqual(files[0]["name"], "catatan.txt")

            dl = mgr.download_to_path("1", str(dl_dir))
            self.assertEqual((dl_dir / "catatan.txt").read_text(encoding="utf-8"), "Halo CYHOEDDUSS")
            self.assertEqual(dl["name"], "catatan.txt")

    def test_rejects_unsupported_extension_and_oversize_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
            mgr = FileStorageManager(root, max_file_bytes=100)

            with self.assertRaises(ValidationError):
                mgr.save_stream("malware.exe", io.BytesIO(b"abc"), content_length=3)

            with self.assertRaises(ValidationError):
                mgr.save_stream("besar.txt", io.BytesIO(b"x" * 101), content_length=101)

            with self.assertRaises(ValidationError):
                mgr.save_stream("besar_stream.txt", io.BytesIO(b"x" * 150))

            with self.assertRaises(ValidationError):
                mgr.resolve_file("../rahasia.txt")

            self.assertEqual(MAX_STORAGE_FILE_BYTES, 50 * 1024 * 1024)

    def test_read_for_agent_text_zip_targz_and_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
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
        with self.assertRaises(ValidationError):
            proc.parse("/storage upload 1")

        with self.assertRaises(ValidationError):
            proc.parse("/storage access maybe")

    def test_agent_storage_tools_respect_user_permission(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
            mgr = FileStorageManager(root)
            mgr.ensure_ready()
            (root / "catatan.md").write_text("Rahasia penting", encoding="utf-8")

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
            self.assertEqual(ok_read, "Rahasia penting")

    def test_web_chat_storage_upload_list_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
            static_dir = Path(tmp) / "static"
            static_dir.mkdir()
            (static_dir / "index.html").write_text("<html>__SESSION_TOKEN__ __PROVIDER_LABEL__</html>", encoding="utf-8")

            mgr = FileStorageManager(root)
            token = "test-token-123"
            handler = create_handler(token, static_dir, file_storage=mgr)

            with LocalWebChatServer(handler, token=token) as server:
                host, port = server.address
                base = f"http://{host}:{port}"

                req = Request(
                    f"{base}/api/storage/upload?token={token}",
                    data=b"hello web storage",
                    headers={"X-Filename": "halo.txt", "Origin": base},
                    method="POST",
                )
                with urlopen(req) as resp:
                    up_data = json.loads(resp.read().decode("utf-8"))
                self.assertTrue(up_data["ok"])
                self.assertEqual(up_data["file"]["name"], "halo.txt")

                with urlopen(f"{base}/api/storage?token={token}") as resp:
                    list_data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(list_data["files"]), 1)
                self.assertEqual(list_data["files"][0]["name"], "halo.txt")

                with urlopen(f"{base}/api/storage/download/halo.txt?token={token}") as resp:
                    body = resp.read()
                    disp = resp.headers.get("Content-Disposition", "")
                self.assertEqual(body, b"hello web storage")
                self.assertIn("attachment;", disp)


    def test_list_upload_candidates_skips_storage_and_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "storage"
            dl = Path(tmp) / "Download"
            dl.mkdir()
            (dl / "baru.txt").write_text("abc", encoding="utf-8")
            (dl / ".rahasia.txt").write_text("hid", encoding="utf-8")
            (dl / "skip.exe").write_text("bin", encoding="utf-8")
            mgr = FileStorageManager(root)
            mgr.ensure_ready()
            cands = mgr.list_upload_candidates(search_dirs=[root, dl])
            self.assertEqual([c["name"] for c in cands], ["baru.txt"])

if __name__ == "__main__":
    unittest.main()
