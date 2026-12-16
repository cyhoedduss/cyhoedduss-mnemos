import hashlib
import io
import os
import stat
from pathlib import Path

from cyhoedduss.scheduler import ScheduleManager
from cyhoedduss.skills import SkillManager
from cyhoedduss.storage.file_storage import FileStorageManager


def test_sandbox_blocks_os_truncate_and_utime_outside_root(tmp_path: Path) -> None:
    storage_dir = tmp_path / "storage"
    outside_file = tmp_path / "outside.txt"
    outside_file.write_text("rahasia", encoding="utf-8")

    mgr = FileStorageManager(root_dir=storage_dir)
    mgr.ensure_ready()
    script_path = storage_dir / "probe.py"

    code_truncate = (
        "import os\n"
        "p = os.path.join(os.path.dirname(os.getcwd()), 'outside.txt')\n"
        "os.truncate(p, 0)\n"
    )
    script_path.write_text(code_truncate, encoding="utf-8")
    res = mgr.execute_prepared_python({
        "script": "probe.py",
        "sha256": hashlib.sha256(code_truncate.encode("utf-8")).hexdigest(),
    })
    assert res["returncode"] != 0
    assert "PermissionError" in res["stderr"]
    assert outside_file.read_text(encoding="utf-8") == "rahasia"

    code_utime = (
        "import os\n"
        "p = os.path.join(os.path.dirname(os.getcwd()), 'outside.txt')\n"
        "os.utime(p, None)\n"
    )
    script_path.write_text(code_utime, encoding="utf-8")
    res_utime = mgr.execute_prepared_python({
        "script": "probe.py",
        "sha256": hashlib.sha256(code_utime.encode("utf-8")).hexdigest(),
    })
    assert res_utime["returncode"] != 0
    assert "PermissionError" in res_utime["stderr"]


def test_save_stream_preserves_subfolder_on_collision(tmp_path: Path) -> None:
    storage_dir = (tmp_path / "storage").resolve()
    mgr = FileStorageManager(root_dir=storage_dir)
    first = mgr.save_stream("sub/data.txt", io.BytesIO(b"satu"))
    second = mgr.save_stream("sub/data.txt", io.BytesIO(b"dua"))
    assert Path(first["path"]).resolve() == storage_dir / "sub" / "data.txt"
    assert Path(second["path"]).resolve() == storage_dir / "sub" / "data_1.txt"
    assert (storage_dir / "sub" / "data_1.txt").read_bytes() == b"dua"


def test_scheduler_and_skills_write_with_0600_mode(tmp_path: Path) -> None:
    sched_path = tmp_path / "schedules.json"
    sched = ScheduleManager(sched_path)
    sched._save_raw([])
    if os.name == "posix":
        assert stat.S_IMODE(sched_path.stat().st_mode) == 0o600

    skills = SkillManager(tmp_path / "skills")
    spec = skills.create("uji-aman", "Deskripsi singkat", "Langkah 1")
    if os.name == "posix":
        assert stat.S_IMODE(spec.path.stat().st_mode) == 0o600
