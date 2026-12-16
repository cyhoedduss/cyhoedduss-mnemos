import pytest
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.file_storage import FileStorageManager


def test_storage_phase1_subdirs_move_copy_search_and_trash(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    created = mgr.create_dir("proyek/src")
    assert created["path"] == "proyek/src"

    (mgr.root_dir / "proyek/src/app.py").write_text("print('halo cyhoedduss')\n", encoding="utf-8")
    files = mgr.list_files()
    assert [f["name"] for f in files] == ["proyek/src/app.py"]

    hits = mgr.search_text("cyhoedduss")
    assert len(hits) == 1
    assert hits[0]["file"] == "proyek/src/app.py"
    assert hits[0]["line"] == 1

    mgr.copy_file("proyek/src/app.py", "proyek/src/app_backup.py")
    mgr.move_item("proyek/src/app_backup.py", "proyek/app_moved.py")

    trashed = mgr.trash_file("proyek/app_moved.py")
    assert trashed["trashed"] is True
    assert len(mgr.list_trash()) == 1
    assert "proyek/app_moved.py" not in [f["name"] for f in mgr.list_files()]

    mgr.restore_trash(trashed["trash_id"])
    assert "proyek/app_moved.py" in [f["name"] for f in mgr.list_files()]

    trashed2 = mgr.trash_file("proyek/app_moved.py")
    assert mgr.empty_trash(trashed2["trash_id"]) == 1
    assert mgr.list_trash() == []


def test_storage_phase1_blocks_traversal_and_cyenc(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    (mgr.root_dir / "rahasia.txt.cyenc").write_bytes(b"CYENC1dummy")

    with pytest.raises(ValidationError):
        mgr.create_dir("../luar")

    with pytest.raises(ValidationError):
        mgr.trash_file("rahasia.txt.cyenc")


def test_storage_phase1_write_for_agent_subdir(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()
    res = mgr.write_for_agent("uji_sub/catatan.txt", "isi subfolder")
    assert (mgr.root_dir / "uji_sub/catatan.txt").read_text(encoding="utf-8") == "isi subfolder"
    assert "uji_sub/catatan.txt" in [f["name"] for f in mgr.list_files()]


def test_storage_phase1_polish_dirs_regex_and_folder_trash(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    mgr.create_dir("kosong/sub")
    assert "kosong" in mgr.list_dirs()
    assert "kosong/sub" in mgr.list_dirs()

    mgr.write_for_agent("paket/a.py", "def hitung_total():\n    return 42\n")
    hits = mgr.search_text(r"def\s+hitung_\w+", use_regex=True)
    assert any(h["file"] == "paket/a.py" and h["line"] == 1 for h in hits)

    fname_hits = mgr.search_text("a.py")
    assert any(h["file"] == "paket/a.py" and h["line"] == 0 for h in fname_hits)

    trashed = mgr.trash_file("paket")
    assert trashed["kind"] == "dir"
    assert "paket/a.py" not in [f["name"] for f in mgr.list_files()]

    mgr.restore_trash(trashed["trash_id"])
    assert "paket/a.py" in [f["name"] for f in mgr.list_files()]

    mgr.write_for_agent("terkunci/info.txt", "abc")
    (mgr.root_dir / "terkunci/secret.txt.cyenc").write_bytes(b"CYENC1x")
    with pytest.raises(ValidationError):
        mgr.trash_file("terkunci")
