"""Isolated raw-proot Python sandbox helper for CYHOEDDUSS-MNEMOS v3.7.0."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable


MAX_OUTPUT_CHARS = 16_000
MAX_FSIZE_BYTES = 20 * 1024 * 1024
MAX_JOB_DISK_BYTES = 64 * 1024 * 1024
MAX_JOB_FILES = 256
DEFAULT_MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
DEFAULT_KILL_WAIT_SEC = 3.0

ROOTFS_SKIP_TOP_DIRS = frozenset({"tmp"})
ROOTFS_SPECIAL_TOP_DIRS = frozenset({"dev", "proc", "sys"})
MAX_REBASELINE_DIFF_ITEMS = 20
MINIMAL_DEV_NODES = ("null", "zero", "urandom", "random")

SAFE_ENV_BASE = {
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "LC_ALL": "C.UTF-8",
    "PYTHONNOUSERSITE": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
}

BLOCKED_AARCH64_SYSCALLS: dict[str, int] = {
    "socket": 198, "bind": 200, "listen": 201, "accept": 202,
    "connect": 203, "sendto": 206, "sendmsg": 211, "accept4": 242, "sendmmsg": 269,
    "ptrace": 117, "kill": 129, "tkill": 130, "tgkill": 131,
    "process_vm_readv": 270, "process_vm_writev": 271,
    "rt_sigqueueinfo": 138, "rt_tgsigqueueinfo": 240,
    "pidfd_send_signal": 424, "pidfd_open": 434, "pidfd_getfd": 438,
    "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
    "umount2": 39, "mount": 40, "pivot_root": 41, "unshare": 97, "setns": 268,
}
AARCH64_SYS_PRLIMIT64 = 261

_JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")


def default_workspace_root() -> Path:
    override = (os.environ.get("CYHOEDDUSS_PROOT_WORKSPACE") or "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".local" / "share" / "cyhoedduss" / "proot_workspace"


def parse_rootfs_from_proot_cmd(cmd_text: str) -> str | None:
    if not cmd_text:
        return None
    tokens = cmd_text.split()
    for i, tok in enumerate(tokens):
        if tok.startswith("--rootfs="):
            val = tok[len("--rootfs="):].strip()
            if val:
                return val
        if tok == "-r" and i + 1 < len(tokens):
            val = tokens[i + 1].strip()
            if val:
                return val
    return None


def resolve_proot_rootfs(distro: str = "debian") -> Path:
    override = (os.environ.get("CYHOEDDUSS_PROOT_ROOTFS") or "").strip()
    if override:
        p = Path(override)
        if p.is_dir():
            return p
        raise RuntimeError(f"CYHOEDDUSS_PROOT_ROOTFS tidak ditemukan: {p}")

    # Check direct paths first so we avoid invoking `proot-distro login --get-proot-cmd`
    # (which rewrites etc/profile.d/termux-profile.sh and triggers ctime false alarms).
    prefix = os.environ.get("PREFIX") or ""
    if prefix:
        for rel in (
            f"var/lib/proot-distro/containers/{distro}/rootfs",
            f"var/lib/proot-distro/installed-rootfs/{distro}",
        ):
            cand = Path(prefix) / rel
            if cand.is_dir():
                return cand

    if shutil.which("proot-distro"):
        try:
            proc = subprocess.run(
                [
                    "proot-distro", "login", "--isolated", distro,
                    "--get-proot-cmd", "--", "python3", "-I", "-c", "pass",
                ],
                capture_output=True, text=True, timeout=8,
                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(Path.home())},
            )
            parsed = parse_rootfs_from_proot_cmd((proc.stdout or "").strip())
            if parsed and Path(parsed).is_dir():
                return Path(parsed)
        except (OSError, subprocess.TimeoutExpired):
            pass

    raise RuntimeError(f"Rootfs proot-distro untuk '{distro}' tidak ditemukan.")


def compute_rootfs_fingerprint(rootfs: Path) -> dict[str, object]:
    rootfs = Path(rootfs)
    if not rootfs.is_dir():
        raise FileNotFoundError(f"Rootfs tidak ditemukan: {rootfs}")
    h = hashlib.sha256()
    file_count = 0
    stack: list[tuple[Path, str, bool]] = [(rootfs, "", True)]
    while stack:
        cur_dir, rel_prefix, is_top = stack.pop()
        try:
            entries = sorted(os.scandir(cur_dir), key=lambda e: e.name)
        except OSError:
            continue
        for entry in entries:
            name = entry.name
            if is_top and name in ROOTFS_SKIP_TOP_DIRS:
                continue
            rel = f"{rel_prefix}/{name}" if rel_prefix else name
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            # Track unexpected entries inside dev/proc/sys (skip only bind-mounted minimal dev nodes).
            if rel_prefix == "dev" and name in MINIMAL_DEV_NODES:
                continue
            row = f"{rel}|{st.st_mode}|{st.st_ino}|{st.st_size}|{st.st_ctime_ns}|{st.st_mtime_ns}\n"
            h.update(row.encode("utf-8", errors="surrogateescape"))
            file_count += 1
            if entry.is_dir(follow_symlinks=False):
                stack.append((Path(entry.path), rel, False))
    special_entries: dict[str, str] = {}
    for top in sorted(ROOTFS_SPECIAL_TOP_DIRS):
        top_dir = rootfs / top
        if not top_dir.is_dir() or top_dir.is_symlink():
            continue
        try:
            for entry in sorted(os.scandir(top_dir), key=lambda e: e.name):
                if top == "dev" and entry.name in MINIMAL_DEV_NODES:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                special_entries[f"{top}/{entry.name}"] = f"{st.st_mode}:{st.st_size}:{st.st_ctime_ns}"
        except OSError:
            continue
    return {
        "rootfs": str(rootfs),
        "sha256": h.hexdigest(),
        "entries": file_count,
        "recorded_at": int(time.time()),
        "special_entries": special_entries,
    }


def diff_rootfs_special_entries(
    old_fp: dict[str, object] | None,
    new_fp: dict[str, object],
    *,
    limit: int = MAX_REBASELINE_DIFF_ITEMS,
) -> list[str]:
    if not isinstance(old_fp, dict):
        return []
    old_sp = old_fp.get("special_entries")
    new_sp = new_fp.get("special_entries")
    if not isinstance(old_sp, dict):
        old_sp = {}
    if not isinstance(new_sp, dict):
        new_sp = {}
    changes: list[str] = []
    for key in sorted(set(old_sp) | set(new_sp)):
        if key not in old_sp:
            changes.append(f"+ {key}")
        elif key not in new_sp:
            changes.append(f"- {key}")
        elif old_sp[key] != new_sp[key]:
            changes.append(f"~ {key}")
        if len(changes) >= limit:
            break
    if not changes and old_fp.get("sha256") != new_fp.get("sha256"):
        changes.append(
            f"sha256: {str(old_fp.get('sha256') or '')[:12]} -> {str(new_fp.get('sha256') or '')[:12]} "
            f"(entries: {old_fp.get('entries', '?')} -> {new_fp.get('entries', '?')})"
        )
    return changes


def _fingerprint_path(workspace_root: Path) -> Path:
    return workspace_root / ".rootfs_fingerprint.json"


def save_rootfs_fingerprint(workspace_root: Path, fp: dict[str, object]) -> Path:
    import secrets
    workspace_root.mkdir(parents=True, exist_ok=True)
    path = _fingerprint_path(workspace_root)
    tmp = path.with_name(f".rootfs_fingerprint-{secrets.token_hex(8)}.tmp")
    payload = json.dumps(fp, indent=2, sort_keys=True).encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fd = -1
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except Exception:
        if fd >= 0:
            os.close(fd)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return path


def load_rootfs_fingerprint(workspace_root: Path) -> dict[str, object] | None:
    import stat
    path = _fingerprint_path(workspace_root)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                return None
            with os.fdopen(fd, "r", encoding="utf-8") as fh:
                fd = -1
                data = json.load(fh)
        finally:
            if fd >= 0:
                os.close(fd)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def verify_or_init_rootfs_fingerprint(
    rootfs: Path,
    workspace_root: Path,
    *,
    auto_init: bool = True,
) -> tuple[bool, str, dict[str, object]]:
    current = compute_rootfs_fingerprint(rootfs)
    saved = load_rootfs_fingerprint(workspace_root)
    if saved is None:
        if auto_init:
            save_rootfs_fingerprint(workspace_root, current)
            return True, "baseline_created", current
        return False, "Baseline sidik rootfs belum dibuat. Jalankan /proot rebaseline.", current
    if str(saved.get("rootfs") or "") != str(current["rootfs"]):
        return (
            False,
            f"Path rootfs berubah ({saved.get('rootfs')} -> {current['rootfs']}). "
            "Jalankan /proot rebaseline jika disengaja.",
            current,
        )
    if saved.get("sha256") != current["sha256"]:
        return (
            False,
            "Rootfs Debian berubah sejak sidik awal (ctime/mode/inode/jumlah file berbeda). "
            "Eksekusi ditolak; jalankan /proot rebaseline hanya setelah apt upgrade yang disengaja.",
            current,
        )
    return True, "ok", current


def build_raw_proot_command(
    *,
    rootfs: Path,
    job_dir: Path,
    sandbox_tmp: Path,
    guest_script_argv: list[str],
    dev_nodes: tuple[str, ...] = MINIMAL_DEV_NODES,
) -> tuple[list[str], dict[str, str]]:
    cmd = ["proot", "--kill-on-exit", "--link2symlink", "-r", str(rootfs)]
    for node in dev_nodes:
        host_dev = f"/dev/{node}"
        if os.path.exists(host_dev):
            cmd.extend(["-b", f"{host_dev}:{host_dev}"])
    cmd.extend([
        "-b", f"{job_dir}:/workspace/job",
        "-b", f"{sandbox_tmp}:/tmp",
        "-b", f"{sandbox_tmp}:/var/tmp",
        "-w", "/workspace/job",
        "/usr/bin/python3", "-I", "-B",
        *guest_script_argv,
    ])
    env = dict(SAFE_ENV_BASE)
    env["HOME"] = "/workspace/job/.sandbox_tmp"
    env["TMPDIR"] = "/workspace/job/.sandbox_tmp"
    return cmd, env


def build_seccomp_bootstrap(
    *,
    audit_wrapper_code: str,
    memory_limit_bytes: int = DEFAULT_MEMORY_LIMIT_BYTES,
    cpu_limit_sec: int = 15,
    fsize_limit_bytes: int = MAX_FSIZE_BYTES,
    blocked_syscalls: dict[str, int] | None = None,
) -> str:
    syscalls = sorted((blocked_syscalls or BLOCKED_AARCH64_SYSCALLS).values())
    return (
        "import ctypes, errno, os, platform, resource, sys\n"
        f"_MEM = {int(memory_limit_bytes)}\n"
        f"_CPU = {int(max(1, cpu_limit_sec))}\n"
        f"_FSIZE = {int(fsize_limit_bytes)}\n"
        f"_BLOCKED = {syscalls!r}\n"
        "if platform.machine().lower() not in ('aarch64', 'arm64'):\n"
        "    print('seccomp sandbox hanya terverifikasi untuk aarch64', file=sys.stderr)\n"
        "    sys.exit(97)\n"
        "resource.setrlimit(resource.RLIMIT_AS, (_MEM, _MEM))\n"
        "resource.setrlimit(resource.RLIMIT_CPU, (_CPU, _CPU))\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (_FSIZE, _FSIZE))\n"
        "try:\n"
        "    _nf_soft, _nf_hard = resource.getrlimit(resource.RLIMIT_NOFILE)\n"
        "    _nf_cap = 128 if _nf_hard == resource.RLIM_INFINITY else min(128, _nf_hard)\n"
        "    if _nf_cap >= 16:\n"
        "        resource.setrlimit(resource.RLIMIT_NOFILE, (_nf_cap, _nf_cap))\n"
        "except (OSError, ValueError):\n"
        "    pass\n"
        "class _SockFilter(ctypes.Structure):\n"
        "    _fields_ = [('code', ctypes.c_ushort), ('jt', ctypes.c_ubyte), ('jf', ctypes.c_ubyte), ('k', ctypes.c_uint)]\n"
        "class _SockFprog(ctypes.Structure):\n"
        "    _fields_ = [('len', ctypes.c_ushort), ('filter', ctypes.POINTER(_SockFilter))]\n"
        "_insns = [\n"
        "    _SockFilter(0x20, 0, 0, 4),\n"
        "    _SockFilter(0x15, 1, 0, 0xC00000B7),\n"
        "    _SockFilter(0x06, 0, 0, 0x80000000),\n"
        "    _SockFilter(0x20, 0, 0, 0),\n"
        "]\n"
        "for _nr in _BLOCKED:\n"
        "    _insns.append(_SockFilter(0x15, 0, 1, _nr))\n"
        "    _insns.append(_SockFilter(0x06, 0, 0, 0x00050000 | errno.EPERM))\n"
        f"_insns.append(_SockFilter(0x15, 0, 3, {AARCH64_SYS_PRLIMIT64}))\n"
        "_insns.append(_SockFilter(0x20, 0, 0, 16))\n"
        "_insns.append(_SockFilter(0x15, 1, 0, 0))\n"
        "_insns.append(_SockFilter(0x06, 0, 0, 0x00050000 | errno.EPERM))\n"
        "_insns.append(_SockFilter(0x06, 0, 0, 0x7FFF0000))\n"
        "_arr = (_SockFilter * len(_insns))(*_insns)\n"
        "_prog = _SockFprog(len(_insns), _arr)\n"
        "_libc = ctypes.CDLL('libc.so.6', use_errno=True)\n"
        "if _libc.prctl(38, 1, 0, 0, 0) != 0:\n"
        "    print(f'prctl(NO_NEW_PRIVS) gagal: errno={ctypes.get_errno()}', file=sys.stderr)\n"
        "    sys.exit(98)\n"
        "if _libc.prctl(22, 2, ctypes.byref(_prog), 0, 0) != 0:\n"
        "    print(f'prctl(SECCOMP) gagal: errno={ctypes.get_errno()}', file=sys.stderr)\n"
        "    sys.exit(99)\n"
        + audit_wrapper_code
    )


def _check_job_quota(watch_dir: Path, max_bytes: int, max_files: int) -> str | None:
    total_bytes = 0
    total_files = 0
    stack = [watch_dir]
    while stack:
        cur = stack.pop()
        try:
            entries = list(os.scandir(cur))
        except OSError:
            continue
        for entry in entries:
            try:
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if entry.is_dir(follow_symlinks=False):
                stack.append(Path(entry.path))
                continue
            total_files += 1
            total_bytes += st.st_size
            if total_files > max_files:
                return f"batas disk job terlampaui (>{max_files} file)"
            if total_bytes > max_bytes:
                return f"batas disk job terlampaui (>{max_bytes // (1024 * 1024)} MB)"
    return None


def run_streaming_capped(
    cmd: list[str],
    *,
    cwd: str,
    env: dict[str, str],
    timeout: int,
    max_output_chars: int = MAX_OUTPUT_CHARS,
    fsize_limit_bytes: int | None = MAX_FSIZE_BYTES,
    kill_wait_sec: float = DEFAULT_KILL_WAIT_SEC,
    watch_dir: Path | None = None,
    max_job_disk_bytes: int = MAX_JOB_DISK_BYTES,
    max_job_files: int = MAX_JOB_FILES,
) -> tuple[int, str, str, bool]:
    preexec: Callable[[], None] | None = None
    if fsize_limit_bytes is not None and os.name == "posix":
        import resource

        def _set_host_fsize() -> None:
            resource.setrlimit(resource.RLIMIT_FSIZE, (fsize_limit_bytes, fsize_limit_bytes))

        preexec = _set_host_fsize

    proc = subprocess.Popen(
        cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        bufsize=0, start_new_session=True, preexec_fn=preexec,
    )
    sel = selectors.DefaultSelector()
    buffers: dict[str, bytearray] = {"out": bytearray(), "err": bytearray()}
    truncated: dict[str, bool] = {"out": False, "err": False}
    max_bytes = max_output_chars * 4
    assert proc.stdout is not None and proc.stderr is not None
    os.set_blocking(proc.stdout.fileno(), False)
    os.set_blocking(proc.stderr.fileno(), False)
    sel.register(proc.stdout, selectors.EVENT_READ, data="out")
    sel.register(proc.stderr, selectors.EVENT_READ, data="err")
    deadline = time.monotonic() + max(1, timeout)
    timed_out = False
    quota_err: str | None = None
    next_quota_check = 0.0

    def _maybe_check_quota() -> bool:
        nonlocal quota_err, next_quota_check
        if watch_dir is None:
            return False
        now = time.monotonic()
        if now < next_quota_check:
            return False
        next_quota_check = now + 0.2
        reason = _check_job_quota(watch_dir, max_job_disk_bytes, max_job_files)
        if reason:
            quota_err = reason
            return True
        return False

    try:
        while sel.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            if _maybe_check_quota():
                break
            events = sel.select(timeout=min(remaining, 0.2))
            for key, _mask in events:
                stream_name = key.data
                fd = key.fileobj.fileno()
                try:
                    chunk = os.read(fd, 4096)
                except BlockingIOError:
                    continue
                except OSError:
                    chunk = b""
                if not chunk:
                    sel.unregister(key.fileobj)
                    key.fileobj.close()
                    continue
                buf = buffers[stream_name]
                if len(buf) < max_bytes:
                    buf.extend(chunk[: max_bytes - len(buf)])
                if len(buf) >= max_output_chars and len(buf.decode("utf-8", errors="replace")) >= max_output_chars:
                    truncated[stream_name] = True
                    sel.unregister(key.fileobj)
                    key.fileobj.close()
    finally:
        for key in list(sel.get_map().values()):
            try: sel.unregister(key.fileobj)
            except Exception: pass
            try: key.fileobj.close()
            except Exception: pass
        sel.close()

    if timed_out or quota_err:
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        try: proc.wait(timeout=kill_wait_sec)
        except subprocess.TimeoutExpired: pass
    else:
        while proc.poll() is None:
            if time.monotonic() >= deadline:
                timed_out = True
                break
            if _maybe_check_quota():
                break
            time.sleep(0.05)
        if timed_out or quota_err:
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            try: proc.wait(timeout=kill_wait_sec)
            except subprocess.TimeoutExpired: pass

    def _finalize(name: str) -> str:
        out_text = buffers[name].decode("utf-8", errors="replace")
        if len(out_text) > max_output_chars or truncated[name]:
            out_text = out_text[:max_output_chars] + "\n[output dipotong]"
        return out_text

    err_text = _finalize("err")
    if quota_err:
        err_text = (err_text + f"\n[{quota_err}]").strip()
    rc = -1 if (timed_out or quota_err) else (proc.returncode if proc.returncode is not None else -1)
    return rc, _finalize("out"), err_text, timed_out


_MODULE_EXEC_LOCK = threading.Lock()


class HostProotWorkspace:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or default_workspace_root()).resolve()
        self.jobs_dir = self.root / "jobs"
        self.inbox_dir = self.root / "inbox"
        self.lock = _MODULE_EXEC_LOCK

    @contextlib.contextmanager
    def execution_lock(self):
        self.ensure_ready()
        lock_file = self.root / ".exec.lock"
        with _MODULE_EXEC_LOCK:
            with open(lock_file, "a+", encoding="utf-8") as fh:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)

    def ensure_ready(self) -> Path:
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        return self.root

    @staticmethod
    def validate_job_id(job_id: str) -> str:
        jid = (job_id or "").strip()
        if not _JOB_ID_RE.fullmatch(jid):
            raise ValueError("job_id tidak valid (gunakan huruf, angka, '-', '_').")
        return jid

    def job_path(self, job_id: str) -> Path:
        jid = self.validate_job_id(job_id)
        base = self.jobs_dir.resolve()
        cand = (base / jid).resolve()
        cand.relative_to(base)
        return cand

    def list_inbox(self) -> list[str]:
        if not self.inbox_dir.is_dir():
            return []
        return sorted(
            p.name for p in self.inbox_dir.iterdir()
            if not p.name.startswith(".") and p.is_file() and not p.is_symlink()
        )

    def clean_inbox(self) -> list[str]:
        removed: list[str] = []
        if not self.inbox_dir.is_dir():
            return removed
        for p in sorted(self.inbox_dir.iterdir()):
            if p.name.startswith("."):
                continue
            if p.is_symlink() or p.is_file():
                p.unlink(missing_ok=True)
                removed.append(p.name)
            elif p.is_dir():
                shutil.rmtree(p)
                removed.append(p.name)
        return removed

    def list_job_files(self, job_id: str) -> list[str]:
        jdir = self.job_path(job_id)
        if not jdir.is_dir() or jdir.is_symlink():
            return []
        out: list[str] = []
        for cur, dirs, files in os.walk(jdir):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            for name in sorted(files):
                if name.startswith("."):
                    continue
                fp = Path(cur) / name
                if fp.is_symlink() or not fp.is_file():
                    continue
                out.append(fp.relative_to(jdir).as_posix())
        return out

    def list_jobs(self) -> list[dict]:
        if not self.jobs_dir.is_dir():
            return []
        return [
            {"job_id": child.name, "files": self.list_job_files(child.name)}
            for child in sorted(self.jobs_dir.iterdir())
            if not child.name.startswith(".") and not child.is_symlink() and child.is_dir()
        ]

    def clean_job(self, job_id: str | None = None, *, remove_all: bool = False) -> list[str]:
        if not self.jobs_dir.is_dir():
            return []
        removed: list[str] = []
        targets = (
            [p.name for p in sorted(self.jobs_dir.iterdir()) if not p.name.startswith(".") and p.is_dir() and not p.is_symlink()]
            if remove_all
            else [self.validate_job_id(job_id or "")]
        )
        for name in targets:
            cand = self.job_path(name)
            if cand.is_dir() and not cand.is_symlink():
                shutil.rmtree(cand)
                removed.append(name)
        return removed

    def stage_bytes(self, job_id: str, rel_dest: str, data: bytes) -> Path:
        jdir = self.job_path(job_id)
        jdir.mkdir(parents=True, exist_ok=True)
        (jdir / ".sandbox_tmp").mkdir(parents=True, exist_ok=True)
        raw_dst = jdir / rel_dest
        if raw_dst.is_symlink():
            raise ValueError("Target stage tidak boleh berupa symlink.")
        dst = raw_dst.resolve()
        dst.relative_to(jdir)
        dst.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(dst, flags, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return dst

    def copy_inbox_to_job(self, job_id: str) -> None:
        jdir = self.job_path(job_id)
        if not self.inbox_dir.is_dir():
            return
        names = self.list_inbox()
        if not names:
            return
        dst_inbox = jdir / "inbox"
        if dst_inbox.is_symlink():
            raise ValueError("Direktori inbox job tidak boleh berupa symlink.")
        dst_inbox.mkdir(parents=True, exist_ok=True)
        dst_inbox_resolved = dst_inbox.resolve()
        dst_inbox_resolved.relative_to(jdir)
        total_bytes = 0
        total_files = 0
        for name in names:
            src = self.inbox_dir / name
            if not (src.is_file() and not src.is_symlink()):
                continue
            dst = dst_inbox / name
            if dst.is_symlink():
                raise ValueError(f"Target inbox '{name}' tidak boleh berupa symlink.")
            dst_resolved = dst.resolve()
            dst_resolved.relative_to(dst_inbox_resolved)
            total_files += 1
            total_bytes += src.stat().st_size
            if total_files > MAX_JOB_FILES:
                raise ValueError(f"Jumlah file inbox melebihi batas kuota ({MAX_JOB_FILES} file).")
            if total_bytes > MAX_JOB_DISK_BYTES:
                raise ValueError(f"Ukuran file inbox melebihi batas kuota ({MAX_JOB_DISK_BYTES // (1024 * 1024)} MB).")
            shutil.copyfile(src, dst_resolved)
