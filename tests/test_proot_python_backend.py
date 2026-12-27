import ast
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cyhoedduss.storage import proot_sandbox as ps
from cyhoedduss.storage.file_storage import FileStorageManager, ValidationError


def _make_storage(tmp_path, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setenv("CYHOEDDUSS_PROOT_WORKSPACE", str(tmp_path / "ws"))
    mgr = FileStorageManager(tmp_path / "storage")
    root = mgr.ensure_ready()
    script = root / "hello.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    return mgr


def test_allow_py_default_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("CYHOEDDUSS_ALLOW_PY", raising=False)
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "native")
    mgr = _make_storage(tmp_path, monkeypatch)
    pending = mgr.prepare_python_run("hello.py")
    with pytest.raises(ValidationError, match="CYHOEDDUSS_ALLOW_PY=1"):
        mgr.execute_prepared_python(pending)


def test_backend_auto_uses_proot_when_probe_ok(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "auto")
    mgr = _make_storage(tmp_path, monkeypatch)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    pending = mgr.prepare_python_run("hello.py")
    assert pending["backend"] == "proot-debian"
    assert pending["proot_distro"] == "debian"


def test_backend_auto_rejects_when_probe_fails(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "auto")
    mgr = _make_storage(tmp_path, monkeypatch)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (False, "missing"))
    with pytest.raises(ValidationError, match="Backend proot tidak tersedia"):
        mgr.prepare_python_run("hello.py")


def test_backend_proot_required_raises_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    mgr = _make_storage(tmp_path, monkeypatch)
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (False, "missing"))
    with pytest.raises(ValidationError, match="Backend proot wajib"):
        mgr.prepare_python_run("hello.py")


def test_backend_native_skips_probe(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "native")
    mgr = _make_storage(tmp_path, monkeypatch)
    called = []
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda d: (called.append(d) or (True, "")))
    pending = mgr.prepare_python_run("hello.py")
    assert pending["backend"] == "termux-native"
    assert called == []


def test_execute_in_proot_raw_minimal_and_no_native_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_ALLOW_PY", "1")
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    mgr = _make_storage(tmp_path, monkeypatch)
    fake_rootfs = tmp_path / "rootfs"
    fake_rootfs.mkdir()
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    monkeypatch.setattr(ps, "resolve_proot_rootfs", lambda distro="debian": fake_rootfs)
    monkeypatch.setattr(ps, "verify_or_init_rootfs_fingerprint", lambda rootfs, ws_root, auto_init=True: (True, "ok", {}))
    pending = mgr.prepare_python_run("hello.py", args="a b")

    captured = {}

    def fake_run(cmd, *, cwd, env, timeout, watch_dir=None, **_kw):
        captured["cmd"] = cmd
        captured["env"] = env
        for child in mgr._proot_workspace().jobs_dir.iterdir():
            if child.is_dir():
                (child / "hasil.csv").write_text("ok\n", encoding="utf-8")
        return 2, "", "proot boom", False

    monkeypatch.setattr(ps, "run_streaming_capped", fake_run)
    res = mgr.execute_prepared_python(pending)
    assert res["backend"] == "proot-debian"
    assert res["returncode"] == 2
    assert res["stderr"] == "proot boom"
    assert res["artifacts"] == ["hasil.csv"]
    assert res["proot_job_dir"].startswith("/workspace/jobs/")

    cmd = captured["cmd"]
    assert cmd[0] == "proot"
    assert "-0" not in cmd
    assert "-B" in cmd and "-I" in cmd
    assert not any("/proc" in c for c in cmd)
    assert not any("/sys" in c for c in cmd)
    assert "/dev:/dev" not in cmd
    assert any(c.endswith(":/workspace/job") for c in cmd)
    assert any(c.endswith(":/tmp") for c in cmd)
    assert "PREFIX" not in captured["env"]
    assert captured["env"]["HOME"] == "/workspace/job/.sandbox_tmp"
    assert captured["env"]["TMPDIR"] == "/workspace/job/.sandbox_tmp"
    bootstrap = cmd[cmd.index("-c") + 1]
    assert "RLIMIT_AS" in bootstrap and "prctl(38, 1" in bootstrap and "prctl(22, 2" in bootstrap
    ast.parse(bootstrap)


def test_execute_in_proot_rejects_tampered_rootfs(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_ALLOW_PY", "1")
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "proot")
    mgr = _make_storage(tmp_path, monkeypatch)
    fake_rootfs = tmp_path / "rootfs"
    fake_rootfs.mkdir()
    monkeypatch.setattr(mgr, "_probe_proot_python", lambda distro: (True, ""))
    monkeypatch.setattr(ps, "resolve_proot_rootfs", lambda distro="debian": fake_rootfs)
    monkeypatch.setattr(ps, "verify_or_init_rootfs_fingerprint", lambda rootfs, ws_root, auto_init=True: (False, "Rootfs Debian berubah", {}))
    pending = mgr.prepare_python_run("hello.py")
    with pytest.raises(ValidationError, match="Rootfs Debian berubah"):
        mgr.execute_prepared_python(pending)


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
    mgr = _make_storage(tmp_path, monkeypatch)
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
    assert timed_out is True and rc == -1
    assert out == "partial" and err == "err"
    assert killed == [(42424, 9)]


def test_clean_proot_job_validation(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path, monkeypatch)
    with pytest.raises(ValidationError):
        mgr.clean_proot_job()
    with pytest.raises(ValidationError):
        mgr.clean_proot_job("../escape")
    mgr._stage_bytes_into_proot(b"print(1)\n", "a.py", "job_1")
    mgr._stage_bytes_into_proot(b"print(2)\n", "b.py", "job_2")
    assert mgr.clean_proot_job("job_1")["removed"] == ["job_1"]
    assert mgr.clean_proot_job(remove_all=True)["removed"] == ["job_2"]


def test_job_without_output_is_removed(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path, monkeypatch)
    fake_rootfs = tmp_path / "rootfs"
    fake_rootfs.mkdir()
    monkeypatch.setattr(ps, "resolve_proot_rootfs", lambda distro="debian": fake_rootfs)
    monkeypatch.setattr(ps, "verify_or_init_rootfs_fingerprint", lambda rootfs, ws_root, auto_init=True: (True, "ok", {}))
    monkeypatch.setattr(ps, "run_streaming_capped", lambda *a, **kw: (0, "", "", False))
    root = mgr.ensure_ready().resolve()
    res = mgr._execute_in_proot(root, root / "hello.py", [], 5, "debian", job_id="no_out")
    assert res["job_id"] == ""
    assert mgr.list_proot_jobs() == []


def test_host_workspace_import_list_export_clean(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path, monkeypatch)
    root = mgr.ensure_ready()
    (root / "data.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    imp = mgr.import_to_proot_inbox("data.csv")
    assert imp["script_path"] == "inbox/data.csv"
    assert mgr.list_proot_inbox() == ["data.csv"]
    assert mgr.clean_proot_inbox() == ["data.csv"]
    assert mgr.list_proot_inbox() == []

    mgr._stage_bytes_into_proot(b"hasil_ok", "out.txt", "job_9")
    assert mgr.list_proot_jobs() == [{"job_id": "job_9", "files": ["out.txt"]}]
    exp = mgr.export_from_proot_job("job_9", "out.txt")
    assert (root / exp["dest"]).read_bytes() == b"hasil_ok"
    assert mgr.clean_proot_job("job_9")["removed"] == ["job_9"]


def test_guard_blocks_posixsubprocess(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path, monkeypatch)
    with pytest.raises(ValidationError, match="_posixsubprocess"):
        mgr._guard_python_source("import _posixsubprocess\n")


def test_rootfs_ctime_fingerprint_detects_changes_and_skips_tmp(tmp_path):
    rootfs = tmp_path / "rootfs"
    ws_root = tmp_path / "ws"
    for d in ("usr/lib/python3", "etc", "dev", "proc", "sys", "tmp", "workspace"):
        (rootfs / d).mkdir(parents=True)
    target = rootfs / "usr/lib/python3/os.py"
    target.write_text("AAAA", encoding="utf-8")
    (rootfs / "tmp/ignore").write_text("1", encoding="utf-8")

    ok, status, _ = ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)
    assert ok and status == "baseline_created"

    (rootfs / "tmp/ignore").write_text("2222", encoding="utf-8")
    ok, status, _ = ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)
    assert ok and status == "ok"

    st_before = target.stat()
    time.sleep(0.02)
    target.write_text("BBBB", encoding="utf-8")
    os.utime(target, ns=(st_before.st_atime_ns, st_before.st_mtime_ns))
    ok, reason, _ = ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)
    assert not ok and "ctime" in reason

    ps.save_rootfs_fingerprint(ws_root, ps.compute_rootfs_fingerprint(rootfs))
    new_f = rootfs / "etc/evil.conf"
    new_f.write_text("1", encoding="utf-8")
    assert not ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)[0]

    ps.save_rootfs_fingerprint(ws_root, ps.compute_rootfs_fingerprint(rootfs))
    new_f.unlink()
    assert not ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)[0]

    ps.save_rootfs_fingerprint(ws_root, ps.compute_rootfs_fingerprint(rootfs))
    os.chmod(target, 0o755)
    assert not ps.verify_or_init_rootfs_fingerprint(rootfs, ws_root)[0]


def test_parse_rootfs_from_proot_cmd():
    parsed = ps.parse_rootfs_from_proot_cmd(
        "proot --rootfs=/data/data/com.termux/files/usr/var/lib/proot-distro/containers/debian/rootfs --bind=/dev"
    )
    assert parsed == "/data/data/com.termux/files/usr/var/lib/proot-distro/containers/debian/rootfs"
    assert ps.parse_rootfs_from_proot_cmd("proot -r /tmp/myroot -w /") == "/tmp/myroot"


def test_streaming_output_capped_at_16000(tmp_path):
    rc, out, _err, timed_out = ps.run_streaming_capped(
        [sys.executable, "-c", "print('A' * 50000)"],
        cwd=str(tmp_path),
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        timeout=5,
    )
    assert not timed_out
    assert out.endswith("[output dipotong]")
    assert len(out) <= ps.MAX_OUTPUT_CHARS + 32


def test_streaming_timeout_kills_without_hang(tmp_path):
    t0 = time.monotonic()
    rc, _out, _err, timed_out = ps.run_streaming_capped(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        cwd=str(tmp_path),
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        timeout=1,
    )
    assert timed_out and rc == -1
    assert time.monotonic() - t0 < 4.5


def test_proot_rebaseline_command(tmp_path, monkeypatch):
    mgr = _make_storage(tmp_path, monkeypatch)
    rootfs = tmp_path / "fake_rootfs"
    (rootfs / "usr/bin").mkdir(parents=True)
    (rootfs / "usr/bin/python3").write_text("bin", encoding="utf-8")
    monkeypatch.setenv("CYHOEDDUSS_PROOT_ROOTFS", str(rootfs))
    fp_info = mgr.rebaseline_proot_rootfs()
    assert fp_info["entries"] >= 3
    ok, msg, _ = ps.verify_or_init_rootfs_fingerprint(rootfs, mgr._proot_workspace().root)
    assert ok and msg == "ok"


def test_inbox_copy_only_for_proot():
    assert "/workspace/inbox" in FileStorageManager._build_python_audit_wrapper(force_home_tmp=True)
    assert "/workspace/inbox" not in FileStorageManager._build_python_audit_wrapper()


def _run_sandboxed(tmp_path, code):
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
    mgr = _make_storage(tmp_path, monkeypatch)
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

    mgr = _make_storage(tmp_path, monkeypatch=None)
    res = mgr.write_for_agent("secret.txt", "halo", mode="create")
    assert stat.S_IMODE(Path(res["path"]).stat().st_mode) == 0o600
    mgr.edit_for_agent("secret.txt", "halo", "halo2")
    assert stat.S_IMODE(Path(res["path"]).stat().st_mode) == 0o600


def test_streaming_kills_on_job_file_count_quota(tmp_path):
    rc, _out, err, _to = ps.run_streaming_capped(
        [sys.executable, "-c", "import time; [open(f'f{i}','w').write('x') for i in range(30)]; time.sleep(5)"],
        cwd=str(tmp_path), env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        timeout=5, watch_dir=tmp_path, max_job_files=10,
    )
    assert rc == -1 and "batas disk job terlampaui" in err and "10 file" in err


def test_streaming_kills_on_job_disk_bytes_quota(tmp_path):
    rc, _out, err, _to = ps.run_streaming_capped(
        [sys.executable, "-c", "import time; open('big.bin','wb').write(b'A'*(2*1024*1024)); time.sleep(5)"],
        cwd=str(tmp_path), env={"PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        timeout=5, watch_dir=tmp_path, max_job_disk_bytes=1024 * 1024,
    )
    assert rc == -1 and "batas disk job terlampaui" in err and "1 MB" in err
