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


def test_backend_auto_falls_back_when_probe_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "auto")
    mgr = _make_storage(tmp_path)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (False, "missing"))
    pending = mgr.prepare_python_run("hello.py")
    assert pending["backend"] == "termux-native"
    assert "proot_distro" not in pending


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
    assert res["artifacts"] == ["hello.py", "hasil.csv"]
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
