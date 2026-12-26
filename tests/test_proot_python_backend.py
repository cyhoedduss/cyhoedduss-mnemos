import signal
import subprocess
from unittest.mock import MagicMock

import pytest

from cyhoedduss.storage.file_storage import FileStorageManager, ValidationError


def _make_storage(tmp_path):
    mgr = FileStorageManager(tmp_path / "storage")
    root = mgr.ensure_ready()
    script = root / "hello.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    return mgr


def test_allow_py_default_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("CYHOEDDUSS_ALLOW_PY", raising=False)
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "native")
    mgr = _make_storage(tmp_path)
    pending = mgr.prepare_python_run("hello.py")
    with pytest.raises(ValidationError, match="CYHOEDDUSS_ALLOW_PY=1"):
        mgr.execute_prepared_python(pending)


def test_backend_auto_uses_proot_when_probe_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "auto")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    pending = mgr.prepare_python_run("hello.py")
    assert pending["backend"] == "proot-debian"
    assert pending["proot_distro"] == "debian"


def test_backend_auto_rejects_when_probe_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "auto")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (False, "missing"))
    with pytest.raises(ValidationError, match="Backend proot tidak tersedia"):
        mgr.prepare_python_run("hello.py")


def test_backend_proot_required_raises_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (False, "missing"))
    with pytest.raises(ValidationError, match="Backend proot wajib"):
        mgr.prepare_python_run("hello.py")


def test_backend_native_skips_probe(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "native")
    mgr = _make_storage(tmp_path)
    called = []
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda d: (called.append(d) or (True, "")))
    pending = mgr.prepare_python_run("hello.py")
    assert pending["backend"] == "termux-native"
    assert called == []


def test_execute_in_proot_zero_bind_and_no_native_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_ALLOW_PY", "1")
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    monkeypatch.setattr(
        mgr,
        "_stage_file_into_proot",
        lambda src, rel, jid, distro, timeout=15: f"/workspace/jobs/{jid}/{rel}",
    )
    monkeypatch.setattr(
        mgr,
        "_list_proot_job_files",
        lambda distro, jid, timeout=10: ["hello.py", "hasil.csv"],
    )
    pending = mgr.prepare_python_run("hello.py", args="a b")

    captured = {}

    def fake_run(cmd, *, cwd, env, timeout):
        captured["cmd"] = cmd
        captured["cwd"] = cwd
        captured["env"] = env
        captured["timeout"] = timeout
        return 2, "", "proot boom", False

    monkeypatch.setattr(mgr, "_run_subprocess_with_pgkill", fake_run)
    res = mgr.execute_prepared_python(pending)
    assert res["backend"] == "proot-debian"
    assert res["returncode"] == 2
    assert res["stderr"] == "proot boom"
    assert res["artifacts"] == ["hasil.csv"]
    assert res["proot_job_dir"].startswith("/workspace/jobs/")

    cmd = captured["cmd"]
    assert cmd[:3] == ["proot-distro", "login", "--isolated"]
    assert "--bind" not in cmd
    assert "--shared-tmp" not in cmd
    assert "--shared-tmp=no" not in cmd
    assert "--work-dir" in cmd
    assert captured["env"]["PREFIX"] == "/data/data/com.termux/files/usr"
    wrapper = cmd[cmd.index("-c") + 1]
    assert "os.environ['HOME'] = _SANDBOX_TMP" in wrapper
    assert "dist-packages" in wrapper


def test_proot_path_and_job_validation():
    assert FileStorageManager._validate_proot_job_id("job_12-ab") == "job_12-ab"
    with pytest.raises(ValidationError):
        FileStorageManager._validate_proot_job_id("../escape")
    with pytest.raises(ValidationError):
        FileStorageManager._validate_proot_rel_path("../secret.txt")
    with pytest.raises(ValidationError):
        FileStorageManager._validate_proot_rel_path(".env")
    with pytest.raises(ValidationError):
        FileStorageManager._validate_proot_rel_path("vault.cyenc")
    assert FileStorageManager._validate_proot_rel_path("out/hasil.csv") == "out/hasil.csv"


def test_timeout_kills_process_group(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path)
    fake_proc = MagicMock()
    fake_proc.pid = 42424
    fake_proc.communicate.side_effect = [
        subprocess.TimeoutExpired(cmd=["x"], timeout=1),
        ("partial", "err"),
    ]
    killed = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: fake_proc)
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr("os.killpg", lambda pid, sig: killed.append((pid, sig)))

    rc, out, err, timed_out = mgr._run_subprocess_with_pgkill(
        ["x"], cwd=str(mgr.ensure_ready()), env={}, timeout=1
    )
    assert timed_out is True
    assert rc == -1
    assert out == "partial"
    assert err == "err"
    assert killed == [(42424, 9)]


def test_clean_proot_job_validation(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    with pytest.raises(ValidationError):
        mgr.clean_proot_job()
    with pytest.raises(ValidationError):
        mgr.clean_proot_job("../escape")
    monkeypatch.setattr(mgr, "_run_proot_internal_py", lambda *a, **kw: (0, '["job_1"]', "", False))
    assert mgr.clean_proot_job("job_1")["removed"] == ["job_1"]
    assert mgr.clean_proot_job(remove_all=True)["removed"] == ["job_1"]


def test_job_without_output_is_removed(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_stage_file_into_proot", lambda *a, **kw: "/workspace/jobs/x/hello.py")
    monkeypatch.setattr(mgr, "_run_subprocess_with_pgkill", lambda *a, **kw: (0, "", "", False))
    removed = []
    monkeypatch.setattr(mgr, "clean_proot_job", lambda jid: removed.append(jid))
    root = mgr.ensure_ready().resolve()
    for listed, expected in ((["hello.py", "inbox/a.csv"], 1), ([], 1), (["hello.py", "out.txt"], 1)):
        monkeypatch.setattr(mgr, "_list_proot_job_files", lambda *a, _l=listed, **kw: _l)
        mgr._execute_in_proot(root, root / "hello.py", [], 5, "debian", job_id="x")
        assert len(removed) == expected


def test_inbox_copy_only_for_proot():
    assert "/workspace/inbox" in FileStorageManager._build_python_audit_wrapper(force_home_tmp=True)
    assert "/workspace/inbox" not in FileStorageManager._build_python_audit_wrapper()


def _run_sandboxed(tmp_path, code):
    import sys
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "s.py").write_text(code.replace("OUT", str(outside)), encoding="utf-8")
    wrapper = FileStorageManager._build_python_audit_wrapper()
    proc = subprocess.run(
        [sys.executable, "-I", "-c", wrapper, str(root), str(root / "s.py")],
        cwd=root, capture_output=True, text=True, timeout=30,
    )
    return proc, list(outside.iterdir())


def test_sandbox_blocks_directory_fd(tmp_path):
    proc, leaked = _run_sandboxed(
        tmp_path,
        "import os\nfd = os.open('.', os.O_RDONLY)\nos.open('x', os.O_WRONLY | os.O_CREAT, dir_fd=fd)\n",
    )
    assert proc.returncode != 0 and "os.open dilarang" in proc.stderr
    assert leaked == []


def test_sandbox_blocks_sqlite_outside(tmp_path):
    proc, leaked = _run_sandboxed(tmp_path, "import sqlite3\nsqlite3.connect('OUT/x.db')\n")
    assert proc.returncode != 0
    assert leaked == []


def test_sandbox_still_allows_normal_files(tmp_path):
    proc, _ = _run_sandboxed(
        tmp_path,
        "import os, shutil, sqlite3, tempfile\n"
        "os.mkdir('d'); open('d/a', 'w').close(); shutil.rmtree('d')\n"
        "with tempfile.TemporaryDirectory(dir='.') as t: open(t + '/b', 'w').close()\n"
        "tempfile.TemporaryFile(dir='.').close()\n"
        "sqlite3.connect(':memory:'); sqlite3.connect('ok.db'); print('ok')\n",
    )
    assert proc.returncode == 0, proc.stderr


def test_session_if_idle(tmp_path):
    from cyhoedduss.web_chat.session import WebChatSession

    session = WebChatSession(lambda m: None)
    with session.if_idle() as idle:
        assert idle is True
    session._outstanding = 1
    with session.if_idle() as idle:
        assert idle is False


def test_detect_inputs_only_referenced_storage_files(tmp_path):
    mgr = _make_storage(tmp_path)
    root = mgr.ensure_ready().resolve()
    (root / "data.csv").write_text("1", encoding="utf-8")
    (root / "rahasia.txt").write_text("x", encoding="utf-8")
    (root / "bantu.py").write_text("", encoding="utf-8")
    (root / "a.py").write_text("", encoding="utf-8")
    code = "import bantu\nopen('data.csv'); open('tidak_ada'); open('../x'); open('a.py')"
    got = mgr._detect_proot_inputs(root, root / "a.py", code, [])
    assert sorted(item[0] for item in got) == ["bantu.py", "data.csv"]


def test_reminder_only_while_script_pending():
    from types import SimpleNamespace

    from cyhoedduss.app import NexusApplication

    out = []
    app = SimpleNamespace(output=out.append, _pending_python_exec=None)
    NexusApplication._remind_pending_python(app)
    assert out == []
    app._pending_python_exec = {"script": "total.py"}
    NexusApplication._remind_pending_python(app)
    assert "BELUM dijalankan" in out[0]


def test_prepare_python_run_includes_proot_inbox(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    monkeypatch.setattr(mgr, "list_proot_inbox", lambda: ["catatan.txt", "data.csv"])
    pending = mgr.prepare_python_run("hello.py")
    assert pending["inbox"] == ["catatan.txt", "data.csv"]


def test_queue_python_exec_shows_inbox_only_when_nonempty():
    from cyhoedduss.app import NexusApplication

    outputs = []
    app = NexusApplication.__new__(NexusApplication)
    app.output = outputs.append

    app._queue_python_exec({
        "script": "total.py",
        "backend": "proot-debian",
        "preview": "print(60)",
        "inputs": [],
        "inbox": ["lama.txt"],
    })
    assert "📥 File inbox yang ikut disalin: lama.txt" in outputs[-1]
    assert "/proot clean --inbox" in outputs[-1]

    outputs.clear()
    app._queue_python_exec({
        "script": "total.py",
        "backend": "proot-debian",
        "preview": "print(60)",
        "inputs": [],
        "inbox": [],
    })
    assert "File inbox" not in outputs[-1]


def test_write_and_edit_for_agent_chmod_0600(tmp_path):
    import stat
    from pathlib import Path as _P

    mgr = _make_storage(tmp_path)
    res = mgr.write_for_agent("secret.txt", "halo", mode="create")
    assert stat.S_IMODE(_P(res["path"]).stat().st_mode) == 0o600
    mgr.edit_for_agent("secret.txt", "halo", "halo2")
    assert stat.S_IMODE(_P(res["path"]).stat().st_mode) == 0o600
