import os
import pytest
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.file_storage import FileStorageManager


def test_phase2_python_sandbox_exec_and_clean_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "SECRET_SHOULD_NOT_LEAK")
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    script = mgr.root_dir / "cek_env.py"
    script.write_text(
        "import os\n"
        "print('KEY=' + os.environ.get('GEMINI_API_KEY', 'NONE'))\n"
        "with open('hasil.txt', 'w', encoding='utf-8') as f:\n"
        "    f.write('ok')\n",
        encoding="utf-8",
    )

    pending = mgr.prepare_python_run("cek_env.py")
    res = mgr.execute_prepared_python(pending)
    assert res["returncode"] == 0
    assert "KEY=NONE" in res["stdout"]
    assert (mgr.root_dir / "hasil.txt").read_text(encoding="utf-8") == "ok"


def test_phase2_blocks_tampering_and_dangerous_imports(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    bad = mgr.root_dir / "bahaya.py"
    bad.write_text("import subprocess\nprint('x')\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        mgr.prepare_python_run("bahaya.py")

    good = mgr.root_dir / "ubah.py"
    good.write_text("print('awal')\n", encoding="utf-8")
    pending = mgr.prepare_python_run("ubah.py")
    good.write_text("print('diubah diam-diam')\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        mgr.execute_prepared_python(pending)
