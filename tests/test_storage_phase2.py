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


def test_phase2_runtime_audit_hook_blocks_escape_cyenc_and_network(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    outside = tmp_path / "luar_rahasia.txt"
    outside.write_text("rahasia", encoding="utf-8")

    # Dynamic path construction trying to read outside storage
    escape_py = mgr.root_dir / "escape.py"
    escape_py.write_text(
        f"p = ''.join({list(str(outside))!r})\n"
        "print(open(p, 'r').read())\n",
        encoding="utf-8",
    )
    res1 = mgr.execute_prepared_python(mgr.prepare_python_run("escape.py"))
    assert res1["returncode"] != 0
    assert "PermissionError" in res1["stderr"]

    # Trying to read .cyenc dynamically
    (mgr.root_dir / "kunci.txt.cyenc").write_bytes(b"CYENC1abc")
    cyenc_py = mgr.root_dir / "baca_cyenc.py"
    cyenc_py.write_text(
        "name = 'kunci.txt.' + 'cyenc'\n"
        "print(open(name, 'rb').read())\n",
        encoding="utf-8",
    )
    res2 = mgr.execute_prepared_python(mgr.prepare_python_run("baca_cyenc.py"))
    assert res2["returncode"] != 0
    assert "PermissionError" in res2["stderr"]

    # Trying to open network socket
    net_py = mgr.root_dir / "net.py"
    net_py.write_text(
        "import socket\n"
        "s = socket.socket()\n"
        "s.connect(('127.0.0.1', 80))\n",
        encoding="utf-8",
    )
    res3 = mgr.execute_prepared_python(mgr.prepare_python_run("net.py"))
    assert res3["returncode"] != 0
    assert "PermissionError" in res3["stderr"]

    # Normal stdlib usage + writing inside storage still works
    ok_py = mgr.root_dir / "normal.py"
    ok_py.write_text(
        "import json, math\n"
        "with open('out.json', 'w', encoding='utf-8') as f:\n"
        "    json.dump({'sqrt': math.sqrt(16)}, f)\n"
        "print('DONE')\n",
        encoding="utf-8",
    )
    res4 = mgr.execute_prepared_python(mgr.prepare_python_run("normal.py"))
    assert res4["returncode"] == 0
    assert "DONE" in res4["stdout"]


def test_phase2_blocks_from_os_imports_and_exec_hook(tmp_path):
    mgr = FileStorageManager(root_dir=tmp_path / "storage")
    mgr.ensure_ready()

    for bad_code in (
        "from os import execv\n",
        "from os import fork\n",
        "from os import execve\n",
    ):
        p = mgr.root_dir / "bad_from.py"
        p.write_text(bad_code, encoding="utf-8")
        with pytest.raises(ValidationError):
            mgr.prepare_python_run("bad_from.py")

    dyn_exec = mgr.root_dir / "dyn_exec.py"
    dyn_exec.write_text(
        "fn = getattr(__import__('os'), 'execv')\n"
        "fn('/bin/true', ['/bin/true'])\n",
        encoding="utf-8",
    )
    res_exec = mgr.execute_prepared_python(mgr.prepare_python_run("dyn_exec.py"))
    assert res_exec["returncode"] != 0
    assert "PermissionError" in res_exec["stderr"]

    dyn_fork = mgr.root_dir / "dyn_fork.py"
    dyn_fork.write_text(
        "fn = getattr(__import__('os'), 'fork')\n"
        "fn()\n",
        encoding="utf-8",
    )
    res_fork = mgr.execute_prepared_python(mgr.prepare_python_run("dyn_fork.py"))
    assert res_fork["returncode"] != 0
    assert "PermissionError" in res_fork["stderr"]
