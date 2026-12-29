"""Local unencrypted file storage manager for CYHOEDDUSS NEXUS."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
import ast
import json
import hashlib
import os
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
from uuid import uuid4
import tarfile
import zipfile

from .. import error_log
from ..errors import ValidationError
from . import proot_sandbox as _proot_sb


MAX_STORAGE_FILE_BYTES = 50 * 1024 * 1024  # 50 MB
CHUNK_SIZE = 64 * 1024
MAX_ARCHIVE_ENTRIES = 10_000
MAX_ARCHIVE_LIST_ITEMS = 50
MAX_ARCHIVE_UNPACKED_BYTES = 512 * 1024 * 1024  # 512 MB
MAX_ARCHIVE_MEMBER_NAME_LEN = 512

TEXT_CODE_EXTENSIONS = frozenset(
    {
        ".txt", ".md", ".csv", ".json", ".yaml", ".yml", ".xml", ".log",
        ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".sh",
        ".sql", ".ini", ".toml", ".conf",
    }
)
PDF_EXTENSIONS = frozenset({".pdf"})
IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
ARCHIVE_EXTENSIONS = frozenset({".zip", ".tar.gz", ".tgz"})
ALLOWED_EXTENSIONS = (
    TEXT_CODE_EXTENSIONS | PDF_EXTENSIONS | IMAGE_EXTENSIONS | ARCHIVE_EXTENSIONS
)


def resolve_default_storage_dir() -> Path:
    """Resolve the default Android/Termux storage directory."""
    primary = Path("/sdcard/Download/cyhoedduss-storage")
    lowercase = Path("/sdcard/download/cyhoedduss-storage")
    if lowercase.exists() and not primary.exists():
        return lowercase
    if Path("/sdcard/download").exists() and not Path("/sdcard/Download").exists():
        return lowercase
    return primary


def format_size(size_bytes: int) -> str:
    """Format byte size into a compact human-readable string."""
    size = float(max(0, int(size_bytes)))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{int(size_bytes)} B"


def _split_name_and_ext(filename: str) -> tuple[str, str]:
    lower = filename.lower()
    if lower.endswith(".tar.gz") and len(filename) > 7:
        return filename[:-7], ".tar.gz"
    path = Path(filename)
    return path.stem, path.suffix.lower()


def _read_zip_eocd_entry_count(target: Path) -> int | None:
    """Read total central-directory entries from ZIP EOCD before infolist()."""
    file_size = target.stat().st_size
    tail_len = min(file_size, 0xFFFF + 22)
    if tail_len < 22:
        return None
    with target.open("rb") as handle:
        handle.seek(file_size - tail_len)
        tail = handle.read(tail_len)
    pos = tail.rfind(b"PK\x05\x06")
    while pos != -1:
        if pos + 22 <= len(tail):
            comment_len = struct.unpack_from("<H", tail, pos + 20)[0]
            if pos + 22 + comment_len == len(tail):
                total_entries = struct.unpack_from("<H", tail, pos + 10)[0]
                if total_entries == 0xFFFF:
                    return None
                return total_entries
        pos = tail.rfind(b"PK\x05\x06", 0, pos)
    return None


def _is_unsafe_archive_member_name(name: str) -> bool:
    """Flag excessively long, absolute, drive-prefixed, or traversal member names."""
    if not name or len(name) > MAX_ARCHIVE_MEMBER_NAME_LEN:
        return True
    if name.startswith(("/", "\\")):
        return True
    if re.match(r"^[A-Za-z]:", name):
        return True
    normalized = name.replace("\\", "/")
    return ".." in Path(normalized).parts


def _inspect_archive_safely(
    target: Path,
    ext: str,
    *,
    max_chars: int = 6000,
) -> str:
    """Inspect ZIP/TAR archive metadata safely with entry and size caps."""
    size = target.stat().st_size
    lines = [
        f"Arsip: {target.name} ({format_size(size)})",
        f"Daftar isi (maksimal {MAX_ARCHIVE_LIST_ITEMS} entri):",
    ]
    total_entries = 0
    total_unpacked = 0
    flagged_count = 0

    try:
        if ext == ".zip":
            eocd_count = _read_zip_eocd_entry_count(target)
            if eocd_count is not None and eocd_count > MAX_ARCHIVE_ENTRIES:
                raise ValidationError(
                    f"Arsip memiliki terlalu banyak entri (maksimal {MAX_ARCHIVE_ENTRIES})."
                )
            with zipfile.ZipFile(target, "r") as zf:
                all_infos = zf.infolist()
                total_entries = len(all_infos)
                if total_entries > MAX_ARCHIVE_ENTRIES:
                    raise ValidationError(
                        f"Arsip memiliki terlalu banyak entri (maksimal {MAX_ARCHIVE_ENTRIES})."
                    )
                for idx, info in enumerate(all_infos):
                    total_unpacked += max(0, int(info.file_size))
                    if total_unpacked > MAX_ARCHIVE_UNPACKED_BYTES:
                        raise ValidationError(
                            f"Ukuran isi arsip melebihi batas ({format_size(MAX_ARCHIVE_UNPACKED_BYTES)})."
                        )
                    is_symlink = ((info.external_attr >> 16) & 0o170000) == 0o120000
                    is_unsafe = is_symlink or _is_unsafe_archive_member_name(info.filename)
                    if is_unsafe:
                        flagged_count += 1
                    if idx < MAX_ARCHIVE_LIST_ITEMS:
                        suffix = " [ditandai: tautan/path tidak aman]" if is_unsafe else ""
                        lines.append(
                            f"- {info.filename} ({format_size(info.file_size)}){suffix}"
                        )
        else:
            with tarfile.open(target, "r:gz") as tf:
                for idx, member in enumerate(tf):
                    if idx >= MAX_ARCHIVE_ENTRIES:
                        raise ValidationError(
                            f"Arsip memiliki terlalu banyak entri (maksimal {MAX_ARCHIVE_ENTRIES})."
                        )
                    total_entries = idx + 1
                    total_unpacked += max(0, int(member.size))
                    if total_unpacked > MAX_ARCHIVE_UNPACKED_BYTES:
                        raise ValidationError(
                            f"Ukuran isi arsip melebihi batas ({format_size(MAX_ARCHIVE_UNPACKED_BYTES)})."
                        )
                    is_unsafe = (
                        member.issym()
                        or member.islnk()
                        or _is_unsafe_archive_member_name(member.name)
                    )
                    if is_unsafe:
                        flagged_count += 1
                    if idx < MAX_ARCHIVE_LIST_ITEMS:
                        suffix = " [ditandai: tautan/path tidak aman]" if is_unsafe else ""
                        lines.append(
                            f"- {member.name} ({format_size(member.size)}){suffix}"
                        )
    except ValidationError:
        raise
    except (zipfile.BadZipFile, tarfile.TarError, MemoryError, OSError, EOFError, ValueError) as exc:
        raise ValidationError(f"Gagal membaca arsip '{target.name}': {exc}") from exc

    if total_entries > MAX_ARCHIVE_LIST_ITEMS:
        lines.append(f"... (+{total_entries - MAX_ARCHIVE_LIST_ITEMS} entri lainnya)")
    if flagged_count > 0:
        lines.append(
            f"Peringatan: {flagged_count} entri memiliki tautan atau path tidak aman."
        )
    return "\n".join(lines)[:max_chars]


def _classify_kind(ext: str) -> str:
    if ext in TEXT_CODE_EXTENSIONS:
        return "text"
    if ext in PDF_EXTENSIONS:
        return "pdf"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in ARCHIVE_EXTENSIONS:
        return "archive"
    return "other"


class FileStorageManager:
    """Manage unencrypted user files in /sdcard/Download/cyhoedduss-storage."""

    def __init__(
        self,
        root_dir: Path | str | None = None,
        *,
        max_file_bytes: int = MAX_STORAGE_FILE_BYTES,
    ):
        self.root_dir = (
            Path(root_dir) if root_dir is not None else resolve_default_storage_dir()
        )
        self.max_file_bytes = int(max_file_bytes)
        self._io_lock = threading.Lock()

    def ensure_ready(self) -> Path:
        """Ensure the storage directory exists and is accessible."""
        try:
            self.root_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ValidationError(
                f"Gagal mengakses folder storage '{self.root_dir}': {exc}. "
                "Pastikan izin storage Termux aktif (jalankan: termux-setup-storage)."
            ) from exc

        if not self.root_dir.is_dir():
            raise ValidationError(
                f"Lokasi storage '{self.root_dir}' bukan direktori."
            )
        return self.root_dir

    def try_ensure_ready(self) -> bool:
        """Best-effort directory creation without raising on permission errors."""
        try:
            self.ensure_ready()
            return True
        except ValidationError:
            return False

    TRASH_DIR_NAME = ".trash"
    UNDO_LOG_FILENAME = "undo_log.jsonl"
    MAX_UNDO_ENTRIES = 50

    @staticmethod
    def _sha256_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @classmethod
    def _sha256_file(cls, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def _undo_log_path(self, root: Path) -> Path:
        return root / self.TRASH_DIR_NAME / self.UNDO_LOG_FILENAME

    def _read_undo_entries(self, root: Path) -> list[dict]:
        log_path = self._undo_log_path(root)
        if not log_path.is_file():
            return []
        entries: list[dict] = []
        try:
            with log_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        parsed = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(parsed, dict) and parsed.get("undo_id"):
                        entries.append(parsed)
        except OSError:
            return []
        return entries

    def _write_undo_entries(self, root: Path, entries: list[dict]) -> None:
        log_path = self._undo_log_path(root)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        payload = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(dir=log_path.parent, prefix=".undo_", suffix=".tmp")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass
            os.replace(tmp_path, log_path)
        except BaseException:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _remove_trash_bucket_quiet(self, root: Path, trash_id: str | None) -> None:
        tid = (trash_id or "").strip()
        if not tid or "/" in tid or "\\" in tid or tid in (".", ".."):
            return
        trash_root = (root / self.TRASH_DIR_NAME).resolve()
        bucket = (trash_root / tid).resolve()
        if bucket.is_dir() and trash_root in bucket.parents:
            shutil.rmtree(bucket, ignore_errors=True)

    def _record_undo_entry(
        self,
        root: Path,
        *,
        action: str,
        kind: str,
        rel_path: str,
        trash_id: str | None = None,
        sha256_after: str | None = None,
    ) -> dict:
        entry: dict = {
            "undo_id": uuid4().hex[:12],
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": str(action),
            "kind": str(kind),
            "path": str(rel_path),
        }
        if trash_id:
            entry["trash_id"] = str(trash_id)
        if sha256_after:
            entry["sha256_after"] = str(sha256_after)
        entries = self._read_undo_entries(root)
        entries.append(entry)
        evicted: list[dict] = []
        if len(entries) > self.MAX_UNDO_ENTRIES:
            overflow = len(entries) - self.MAX_UNDO_ENTRIES
            evicted = entries[:overflow]
            entries = entries[overflow:]
        self._write_undo_entries(root, entries)
        if evicted:
            still_used = {str(e.get("trash_id") or "") for e in entries if e.get("trash_id")}
            for old in evicted:
                old_tid = str(old.get("trash_id") or "")
                if old_tid and old_tid not in still_used:
                    self._remove_trash_bucket_quiet(root, old_tid)
        return entry

    def peek_last_undo(self) -> dict | None:
        with self._io_lock:
            root = self.ensure_ready().resolve()
            entries = self._read_undo_entries(root)
            return dict(entries[-1]) if entries else None

    def undo_last(self, expected_undo_id: str | None = None) -> dict:
        with self._io_lock:
            root = self.ensure_ready().resolve()
            entries = self._read_undo_entries(root)
            if not entries:
                return {"undone": False, "status": "empty", "message": "Tidak ada perubahan yang bisa dibatalkan."}
            entry = entries[-1]
            uid = str(entry.get("undo_id") or "")
            if expected_undo_id is not None and str(expected_undo_id).strip() != uid:
                return {
                    "undone": False,
                    "status": "stale",
                    "undo_id": uid,
                    "message": "Perubahan itu sudah dibatalkan atau bukan lagi yang terakhir.",
                }
            rel_str = str(entry.get("path") or "")
            kind = str(entry.get("kind") or "")
            action = str(entry.get("action") or "")
            expected_sha = str(entry.get("sha256_after") or "")

            if kind == "remove_created_dir":
                rel = self.sanitize_relative_path(rel_str, allow_dir=True)
                target = root / rel
                if target.exists():
                    if target.is_symlink() or not target.is_dir():
                        raise ValidationError(
                            f"Tidak bisa membatalkan '{rel.as_posix()}': target bukan folder yang aman."
                        )
                    self._verify_dir_inside_root(target, must_exist=True)
                    if any(target.iterdir()):
                        raise ValidationError(
                            f"Tidak bisa membatalkan pembuatan folder '{rel.as_posix()}' karena folder sudah berisi file."
                        )
                    target.rmdir()
            elif kind == "remove_created_file":
                rel = self.sanitize_relative_path(rel_str, allow_dir=False)
                target = root / rel
                if target.exists():
                    if target.is_symlink() or not target.is_file():
                        raise ValidationError(
                            f"Tidak bisa membatalkan '{rel.as_posix()}': target berubah dan tidak lagi berupa file biasa."
                        )
                    self._verify_no_symlink_chain(root, target)
                    if expected_sha and self._sha256_file(target) != expected_sha:
                        raise ValidationError(
                            f"Tidak bisa membatalkan '{rel.as_posix()}' karena file sudah diubah secara manual setelah aksi agent."
                        )
                    target.unlink()
            elif kind == "restore_trash":
                rel = self.sanitize_relative_path(rel_str, allow_dir=False)
                trash_id = str(entry.get("trash_id") or "").strip()
                trash_root = (root / self.TRASH_DIR_NAME).resolve()
                bucket = (trash_root / trash_id).resolve()
                backup_file = bucket / rel
                if not trash_id or trash_root not in bucket.parents or not backup_file.is_file() or backup_file.is_symlink():
                    raise ValidationError(
                        f"Cadangan untuk '{rel.as_posix()}' tidak ditemukan atau sudah dibersihkan."
                    )
                self._verify_no_symlink_chain(bucket, backup_file)
                target = root / rel
                if target.is_symlink():
                    raise ValidationError(
                        f"Tidak bisa membatalkan '{rel.as_posix()}': target adalah symlink yang tidak aman."
                    )
                self._verify_no_symlink_chain(root, target)
                if target.exists():
                    if not target.is_file():
                        raise ValidationError(
                            f"Tidak bisa membatalkan '{rel.as_posix()}': target berubah dan tidak lagi berupa file biasa."
                        )
                    if expected_sha and self._sha256_file(target) != expected_sha:
                        raise ValidationError(
                            f"Tidak bisa membatalkan '{rel.as_posix()}' karena file sudah diubah secara manual setelah aksi agent."
                        )
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(backup_file), str(target))
                try:
                    os.chmod(target, 0o600)
                except OSError:
                    pass
            else:
                raise ValidationError(f"Jenis entri undo tidak dikenal: '{kind}'.")

            remaining = entries[:-1]
            self._write_undo_entries(root, remaining)
            used_tids = {str(e.get("trash_id") or "") for e in remaining if e.get("trash_id")}
            tid = str(entry.get("trash_id") or "")
            if tid and tid not in used_tids:
                self._remove_trash_bucket_quiet(root, tid)
            return {
                "undone": True,
                "status": "ok",
                "undo_id": uid,
                "action": action,
                "kind": kind,
                "path": rel_str,
                "message": f"Perubahan terakhir ({action}: {rel_str}) berhasil dibatalkan.",
            }

    @staticmethod
    def _check_python_syntax(path: Path) -> dict:
        if path.suffix.lower() != ".py":
            return {}
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=path.name)
            return {"syntax_ok": True}
        except SyntaxError as exc:
            return {"syntax_ok": False, "syntax_error": f"baris {exc.lineno or '?'}, kolom {exc.offset or '?'}: {exc.msg}"}
        except Exception as exc:
            error_log.capture_error(exc, "storage.syntax_check_failed")
            return {}

    def _backup_to_trash(self, target: Path, root: Path) -> str:
        rel = target.relative_to(root)
        trash_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
        dst = root / self.TRASH_DIR_NAME / trash_id / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(target), str(dst))
        try:
            os.chmod(dst, 0o600)
        except OSError:
            pass
        return trash_id

    def sanitize_relative_path(
        self,
        rel_path: str,
        *,
        allow_dir: bool = False,
        max_depth: int = 6,
    ) -> Path:
        """Validate a safe relative path inside storage (no traversal/symlinks/hidden)."""
        raw = (rel_path or "").strip().replace("\\", "/")
        if not raw or "\x00" in raw:
            raise ValidationError("Path tidak valid.")
        if raw.startswith("/") or raw.startswith("~") or (len(raw) >= 2 and raw[1] == ":"):
            raise ValidationError("Path absolut tidak diizinkan di storage.")
        parts = [p for p in raw.split("/") if p != ""]
        if not parts or len(parts) > max_depth:
            raise ValidationError("Path tidak valid atau terlalu dalam.")
        for seg in parts:
            if seg in (".", "..") or seg.startswith("."):
                raise ValidationError("Segmen path tersembunyi atau '..' tidak diizinkan.")
            if any(ord(ch) < 32 for ch in seg):
                raise ValidationError("Path mengandung karakter tidak valid.")
        if not allow_dir:
            leaf = parts[-1]
            stem, ext = _split_name_and_ext(leaf)
            if not stem or not ext:
                raise ValidationError("File harus memiliki ekstensi yang valid.")
            if ext not in ALLOWED_EXTENSIONS:
                raise ValidationError(
                    f"Format '{ext}' tidak didukung. Gunakan teks/kode/PDF, "
                    "gambar (.png/.jpg/.webp/.gif), atau arsip (.zip/.tar.gz/.tgz)."
                )
        return Path(*parts)

    def _verify_no_symlink_chain(self, root: Path, target: Path) -> None:
        cur = root
        rel = target.relative_to(root) if root in target.parents else None
        if rel is None:
            raise ValidationError("Akses di luar folder storage ditolak.")
        for part in rel.parts:
            cur = cur / part
            if cur.is_symlink():
                raise ValidationError("Symlink tidak diizinkan di folder storage.")

    def _verify_dir_inside_root(self, target: Path, *, must_exist: bool = False) -> Path:
        root = self.ensure_ready().resolve()
        resolved = target.resolve()
        if resolved != root and root not in resolved.parents:
            raise ValidationError("Akses di luar folder storage ditolak.")
        if resolved != root:
            self._verify_no_symlink_chain(root, target)
        if must_exist and not resolved.is_dir():
            raise ValidationError(f"Folder tidak ditemukan: {target.name}")
        return resolved

    def sanitize_filename(self, filename: str) -> str:
        """Validate and normalize a file name (no paths, valid extension)."""
        raw = (filename or "").strip()
        if not raw or "\x00" in raw:
            raise ValidationError("Nama file tidak valid.")

        clean = raw.replace("\\", "/").split("/")[-1].strip()
        if not clean or clean in (".", ".."):
            raise ValidationError("Nama file tidak valid.")
        if any(ord(ch) < 32 for ch in clean):
            raise ValidationError("Nama file mengandung karakter tidak valid.")

        stem, ext = _split_name_and_ext(clean)
        if not stem or not ext:
            raise ValidationError("File harus memiliki ekstensi yang valid.")
        if ext not in ALLOWED_EXTENSIONS:
            raise ValidationError(
                f"Format '{ext}' tidak didukung. Gunakan teks/kode/PDF, "
                "gambar (.png/.jpg/.webp/.gif), atau arsip (.zip/.tar.gz/.tgz)."
            )
        return clean

    def _next_available_path(self, clean_name: str) -> Path:
        root = self.ensure_ready().resolve()
        candidate = root / clean_name
        if not candidate.exists():
            return candidate
        rel = Path(clean_name)
        parent = rel.parent
        stem, ext = _split_name_and_ext(rel.name)
        counter = 1
        while True:
            numbered = root / parent / f"{stem}_{counter}{ext}"
            if not numbered.exists():
                return numbered
            counter += 1

    def _verify_inside_root(self, target: Path) -> Path:
        root = self.ensure_ready().resolve()
        resolved = target.resolve()
        if resolved == root or root not in resolved.parents:
            raise ValidationError("Akses file di luar folder storage ditolak.")
        self._verify_no_symlink_chain(root, target)
        if not resolved.is_file():
            raise ValidationError(f"File tidak ditemukan: {target.name}")
        return resolved

    def list_dirs(self) -> list[str]:
        """List relative subfolder paths inside storage (excluding hidden/symlinks)."""
        root = self.ensure_ready().resolve()
        dirs: list[str] = []

        def _walk_dirs(cur: Path) -> None:
            try:
                children = sorted(cur.iterdir(), key=lambda item: item.name.lower())
            except OSError:
                return
            for child in children:
                if child.name.startswith(".") or child.is_symlink():
                    continue
                if child.is_dir():
                    dirs.append(child.relative_to(root).as_posix())
                    _walk_dirs(child)

        _walk_dirs(root)
        dirs.sort(key=str.lower)
        return dirs

    def list_files(self) -> list[dict]:
        """List supported files in the storage directory (including safe subfolders)."""
        root = self.ensure_ready().resolve()
        collected: list[tuple[str, Path]] = []

        def _walk(cur: Path) -> None:
            try:
                children = sorted(cur.iterdir(), key=lambda item: item.name.lower())
            except OSError:
                return
            for child in children:
                if child.name.startswith(".") or child.is_symlink():
                    continue
                if child.is_dir():
                    _walk(child)
                elif child.is_file():
                    rel_name = child.relative_to(root).as_posix()
                    collected.append((rel_name, child))

        _walk(root)
        collected.sort(key=lambda item: item[0].lower())
        entries = []
        for index, (rel_name, child) in enumerate(collected, 1):
            _, ext = _split_name_and_ext(child.name)
            try:
                stat_res = child.stat()
            except OSError:
                continue
            entries.append(
                {
                    "index": index,
                    "name": rel_name,
                    "size_bytes": stat_res.st_size,
                    "size_human": format_size(stat_res.st_size),
                    "kind": _classify_kind(ext),
                    "extension": ext,
                    "modified_at": datetime.fromtimestamp(
                        stat_res.st_mtime
                    ).isoformat(timespec="seconds"),
                }
            )
        return entries

    def list_upload_candidates(
        self,
        search_dirs: list[Path | str] | None = None,
        *,
        limit: int = 25,
    ) -> list[dict]:
        """List recent uploadable files from cwd and Download folders."""
        if search_dirs is None:
            dirs = [Path.cwd(), Path("/sdcard/Download"), Path("/sdcard/download")]
        else:
            dirs = [Path(d) for d in search_dirs]

        storage_resolved = self.root_dir.resolve()
        seen_dirs: set[Path] = set()
        found: list[tuple[float, dict]] = []

        for raw_dir in dirs:
            try:
                d = raw_dir.expanduser().resolve()
            except OSError:
                continue
            if d in seen_dirs or d == storage_resolved or not d.is_dir():
                continue
            seen_dirs.add(d)
            try:
                items = list(d.iterdir())
            except OSError:
                continue
            for child in items:
                if child.name.startswith(".") or child.is_symlink() or not child.is_file():
                    continue
                stem, ext = _split_name_and_ext(child.name)
                if not stem or ext not in ALLOWED_EXTENSIONS:
                    continue
                try:
                    st = child.stat()
                except OSError:
                    continue
                if st.st_size <= 0 or st.st_size > self.max_file_bytes:
                    continue
                found.append((
                    st.st_mtime,
                    {
                        "name": child.name,
                        "path": str(child),
                        "dir_name": d.name or str(d),
                        "size_bytes": st.st_size,
                        "size_human": format_size(st.st_size),
                        "kind": _classify_kind(ext),
                    },
                ))

        found.sort(key=lambda pair: pair[0], reverse=True)
        result = []
        for idx, (_mtime, item) in enumerate(found[:limit], 1):
            item["index"] = idx
            result.append(item)
        return result

    def resolve_file(self, name_or_index: str) -> Path:
        """Resolve a file in storage by 1-based index or exact filename."""
        query = (name_or_index or "").strip()
        if not query:
            raise ValidationError("Nama atau nomor file harus diisi.")

        files = self.list_files()
        if query.isdigit():
            idx = int(query)
            if 1 <= idx <= len(files):
                target = self.root_dir / files[idx - 1]["name"]
                return self._verify_inside_root(target)
            raise ValidationError(
                f"Nomor file '{idx}' tidak ditemukan di storage."
            )

        rel_path = self.sanitize_relative_path(query, allow_dir=False)
        target = self.ensure_ready().resolve() / rel_path
        if not target.exists():
            raise ValidationError(f"File '{query}' tidak ditemukan di storage.")
        return self._verify_inside_root(target)

    def upload_from_path(self, source_path: str) -> dict:
        """Copy a local file into the managed storage directory."""
        raw = (source_path or "").strip()
        if not raw:
            raise ValidationError("Path file sumber harus diisi.")

        src = Path(raw).expanduser()
        if src.is_symlink() or not src.exists() or not src.is_file():
            raise ValidationError(f"File sumber tidak ditemukan: {source_path}")

        clean_name = self.sanitize_filename(src.name)
        _nofollow = getattr(os, "O_NOFOLLOW", 0)
        try:
            _sfd = os.open(src, os.O_RDONLY | _nofollow)
        except OSError as exc:
            raise ValidationError(f"File sumber tidak dapat dibuka dengan aman: {source_path}") from exc
        try:
            size = os.fstat(_sfd).st_size
            if size > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran file ({format_size(size)}) melebihi batas maksimal "
                    f"{format_size(self.max_file_bytes)}."
                )
            with os.fdopen(_sfd, "rb") as handle:
                _sfd = -1
                return self.save_stream(clean_name, handle, content_length=size)
        finally:
            if _sfd >= 0:
                os.close(_sfd)

    def save_stream(
        self,
        filename: str,
        stream,
        *,
        content_length: int | None = None,
    ) -> dict:
        """Stream bytes into a new file in storage up to max_file_bytes."""
        if content_length is not None and content_length > self.max_file_bytes:
            raise ValidationError(
                f"Ukuran file ({format_size(content_length)}) melebihi batas maksimal "
                f"{format_size(self.max_file_bytes)}."
            )

        root = self.ensure_ready().resolve()
        rel_path = self.sanitize_relative_path(filename, allow_dir=False)
        clean_name = rel_path.as_posix()
        dest = self._next_available_path(clean_name)
        self._verify_no_symlink_chain(root, dest)
        resolved_dest = dest.resolve()
        if resolved_dest == root or root not in resolved_dest.parents:
            raise ValidationError("Akses file di luar folder storage ditolak.")
        total = 0
        remaining = content_length

        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            self._verify_no_symlink_chain(root, dest)
            with dest.open("wb") as out:
                while True:
                    to_read = CHUNK_SIZE
                    if remaining is not None:
                        if remaining <= 0:
                            break
                        to_read = min(CHUNK_SIZE, remaining)
                    chunk = stream.read(to_read)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > self.max_file_bytes:
                        raise ValidationError(
                            "Ukuran file melebihi batas maksimal "
                            f"{format_size(self.max_file_bytes)}."
                        )
                    out.write(chunk)
                    if remaining is not None:
                        remaining -= len(chunk)
        except Exception:
            try:
                if dest.exists():
                    dest.unlink()
            except OSError:
                pass
            raise

        return {
            "name": dest.name,
            "size_bytes": total,
            "size_human": format_size(total),
            "path": str(dest),
        }

    def download_to_path(
        self,
        name_or_index: str,
        destination: str | None = None,
    ) -> dict:
        """Copy a file from storage to a local destination path."""
        src = self.resolve_file(name_or_index)

        if destination is None or not str(destination).strip():
            dest = Path.cwd() / src.name
        else:
            candidate = Path(str(destination).strip()).expanduser()
            if candidate.exists() and candidate.is_dir():
                dest = candidate / src.name
            elif str(destination).strip().endswith(("/", os.sep)):
                candidate.mkdir(parents=True, exist_ok=True)
                dest = candidate / src.name
            else:
                candidate.parent.mkdir(parents=True, exist_ok=True)
                dest = candidate

        total = 0
        with src.open("rb") as inp, dest.open("wb") as out:
            while True:
                chunk = inp.read(CHUNK_SIZE)
                if not chunk:
                    break
                out.write(chunk)
                total += len(chunk)

        return {
            "name": src.name,
            "size_bytes": total,
            "size_human": format_size(total),
            "destination": str(dest),
        }

    def read_for_agent(self, name_or_index: str, *, max_chars: int = 6000) -> str:
        """Read file contents or safe metadata for the agent tool loop."""
        target = self.resolve_file(name_or_index)
        _, ext = _split_name_and_ext(target.name)
        kind = _classify_kind(ext)
        size = target.stat().st_size

        if kind == "text":
            with target.open("rb") as handle:
                raw = handle.read(max_chars * 4 + 1)
            text = raw.decode("utf-8", errors="replace")
            truncated = len(text) > max_chars or len(raw) > max_chars * 4
            if len(text) > max_chars:
                text = text[:max_chars]
            if truncated:
                text += "\n... [isi file dipotong]"
            return text

        if kind == "archive":
            return _inspect_archive_safely(target, ext, max_chars=max_chars)

        if kind == "image":
            return (
                f"File gambar: {target.name}\n"
                f"Format: {ext}\n"
                f"Ukuran: {format_size(size)}"
            )

        if kind == "pdf":
            try:
                import pypdf  # type: ignore

                reader = pypdf.PdfReader(str(target))
                chunks = []
                for idx, page in enumerate(reader.pages[:10], 1):
                    page_text = (page.extract_text() or "").strip()
                    if page_text:
                        chunks.append(f"[Halaman {idx}]\n{page_text}")
                joined = "\n\n".join(chunks).strip()
                if joined:
                    if len(joined) > max_chars:
                        return joined[:max_chars] + "\n... [isi PDF dipotong]"
                    return joined
            except Exception as exc:
                error_log.capture_error(exc, "storage.pdf_extract_failed")
            return (
                f"File PDF: {target.name} ({format_size(size)}). "
                "Ekstraksi teks PDF tidak tersedia atau PDF berupa gambar."
            )

        return f"File: {target.name} ({format_size(size)})"

    def write_for_agent(
        self,
        filename: str,
        content: str,
        *,
        mode: str = "overwrite",
    ) -> dict:
        """Create, overwrite, or append a UTF-8 text/code file in storage."""
        if not isinstance(content, str):
            raise ValidationError("Isi file harus berupa teks.")
        norm_mode = (mode or "overwrite").strip().lower()
        if norm_mode not in ("create", "overwrite", "append"):
            raise ValidationError("Mode tulis tidak valid. Gunakan create, overwrite, atau append.")

        clean_name = self.sanitize_relative_path(filename, allow_dir=False).as_posix()
        _, ext = _split_name_and_ext(clean_name)
        if ext not in TEXT_CODE_EXTENSIONS:
            raise ValidationError(
                f"Penulisan hanya diizinkan untuk file teks/kode ({ext} tidak didukung)."
            )

        with self._io_lock:
            return self._write_for_agent_locked(clean_name, content, norm_mode)

    def _write_for_agent_locked(self, clean_name: str, content: str, norm_mode: str) -> dict:
        root = self.ensure_ready().resolve()
        dest = root / clean_name
        self._verify_no_symlink_chain(root, dest)
        resolved_dest = dest.resolve()
        if resolved_dest == root or root not in resolved_dest.parents:
            raise ValidationError("Akses file di luar folder storage ditolak.")

        if norm_mode == "create" and dest.exists():
            raise ValidationError(
                f"File '{clean_name}' sudah ada. Gunakan mode 'overwrite' atau 'append'."
            )
        if dest.exists() and not dest.is_file():
            raise ValidationError(f"Target '{clean_name}' bukan file.")

        backup_trash_id: str | None = None
        existed_before = dest.exists()
        payload = content.encode("utf-8")
        if norm_mode == "append" and existed_before:
            existing_bytes = dest.stat().st_size
            if existing_bytes + len(payload) > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran akhir melebihi batas maksimal {format_size(self.max_file_bytes)}."
                )
            backup_trash_id = self._backup_to_trash(dest, root)
            with dest.open("ab") as handle:
                handle.write(payload)
        else:
            if len(payload) > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran file ({format_size(len(payload))}) melebihi batas maksimal "
                    f"{format_size(self.max_file_bytes)}."
                )
            if norm_mode == "overwrite" and existed_before:
                backup_trash_id = self._backup_to_trash(dest, root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass

        undo_entry = self._record_undo_entry(
            root,
            action="write_storage_file",
            kind="restore_trash" if backup_trash_id is not None else "remove_created_file",
            rel_path=clean_name,
            trash_id=backup_trash_id,
            sha256_after=self._sha256_file(dest),
        )

        final_size = dest.stat().st_size
        result = {
            "name": clean_name,
            "mode": norm_mode,
            "size_bytes": final_size,
            "size_human": format_size(final_size),
            "path": str(dest),
            "undo_id": undo_entry["undo_id"],
        }
        if backup_trash_id is not None:
            result["backup_trash_id"] = backup_trash_id
        result.update(self._check_python_syntax(dest))
        return result

    def edit_for_agent(
        self,
        name_or_index: str,
        old_text: str,
        new_text: str,
        *,
        replace_all: bool = False,
    ) -> dict:
        """Edit an existing UTF-8 text/code file in storage by replacing target text."""
        if not isinstance(old_text, str) or not old_text:
            raise ValidationError("Parameter 'old_text' tidak boleh kosong.")
        if not isinstance(new_text, str):
            raise ValidationError("Parameter 'new_text' harus berupa teks.")

        with self._io_lock:
            target = self.resolve_file(name_or_index)
            _, ext = _split_name_and_ext(target.name)
            if ext not in TEXT_CODE_EXTENSIONS:
                raise ValidationError(
                    f"Edit hanya diizinkan untuk file teks/kode ({ext} tidak didukung)."
                )

            root = self.ensure_ready().resolve()
            self._verify_no_symlink_chain(root, target)

            try:
                current = target.read_bytes().decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValidationError(f"File '{target.name}' bukan teks UTF-8 yang valid.") from exc

            match_old = old_text
            match_new = new_text
            if "\r\n" in current and "\r\n" not in old_text and "\n" in old_text:
                cand_old = old_text.replace("\n", "\r\n")
                if cand_old in current:
                    match_old = cand_old
                    if "\r\n" not in new_text and "\n" in new_text:
                        match_new = new_text.replace("\n", "\r\n")
            elif "\r\n" in current and "\r\n" not in new_text and "\n" in new_text and old_text in current:
                match_new = new_text.replace("\n", "\r\n")

            count = current.count(match_old)
            if count == 0:
                raise ValidationError(f"Teks target tidak ditemukan di '{target.name}'.")
            if count > 1 and not replace_all:
                raise ValidationError(
                    f"Teks target ditemukan {count} kali di '{target.name}'. "
                    "Perjelas old_text agar unik atau aktifkan replace_all."
                )

            if replace_all:
                updated = current.replace(match_old, match_new)
                replacements = count
            else:
                updated = current.replace(match_old, match_new, 1)
                replacements = 1

            payload = updated.encode("utf-8")
            if len(payload) > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran file hasil edit melebihi batas maksimal {format_size(self.max_file_bytes)}."
                )

            backup_trash_id = self._backup_to_trash(target, root)
            fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".edit_", suffix=".tmp")
            tmp_path = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(payload)
                    handle.flush()
                    os.fsync(handle.fileno())
                try:
                    os.chmod(tmp_path, 0o600)
                except OSError:
                    pass
                os.replace(tmp_path, target)
            except BaseException:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            rel_target = target.relative_to(root).as_posix()
            undo_entry = self._record_undo_entry(
                root,
                action="edit_storage_file",
                kind="restore_trash",
                rel_path=rel_target,
                trash_id=backup_trash_id,
                sha256_after=self._sha256_bytes(payload),
            )
            return {
                "name": target.name,
                "replacements": replacements,
                "size_bytes": len(payload),
                "size_human": format_size(len(payload)),
                "backup_trash_id": backup_trash_id,
                "undo_id": undo_entry["undo_id"],
                **self._check_python_syntax(target),
            }

    def create_dir(self, rel_dir: str) -> dict:
        root = self.ensure_ready().resolve()
        rel = self.sanitize_relative_path(rel_dir, allow_dir=True)
        target = root / rel
        if target.exists() and not target.is_dir():
            raise ValidationError(f"Sudah ada file dengan nama '{rel.as_posix()}'.")
        existed = target.exists()
        target.mkdir(parents=True, exist_ok=True)
        self._verify_dir_inside_root(target, must_exist=True)
        result = {"created": True, "path": rel.as_posix()}
        if not existed:
            undo_entry = self._record_undo_entry(
                root,
                action="create_storage_dir",
                kind="remove_created_dir",
                rel_path=rel.as_posix(),
            )
            result["undo_id"] = undo_entry["undo_id"]
        return result

    def move_item(self, source: str, destination: str) -> dict:
        root = self.ensure_ready().resolve()
        src_rel = self.sanitize_relative_path(source, allow_dir=True)
        dst_rel = self.sanitize_relative_path(destination, allow_dir=True)
        src = root / src_rel
        dst = root / dst_rel
        if not src.exists():
            raise ValidationError(f"Sumber tidak ditemukan: {src_rel.as_posix()}")
        if src.suffix.lower() == ".cyenc" or dst.suffix.lower() == ".cyenc":
            raise ValidationError("File terenkripsi .cyenc tidak dapat dipindahkan oleh agent.")
        self._verify_no_symlink_chain(root, src)
        if src.is_dir():
            for child in src.rglob("*"):
                if child.is_symlink():
                    raise ValidationError("Folder mengandung symlink dan tidak dapat dipindahkan.")
                if child.is_file() and child.suffix.lower() == ".cyenc":
                    raise ValidationError("Folder mengandung file terenkripsi .cyenc dan tidak dapat dipindahkan oleh agent.")
        if src.is_file():
            self.sanitize_relative_path(dst_rel.as_posix(), allow_dir=False)
        if dst.is_symlink():
            raise ValidationError("Symlink tidak diizinkan di folder storage.")
        if dst.exists():
            raise ValidationError(f"Tujuan sudah ada: {dst_rel.as_posix()}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        self._verify_dir_inside_root(dst.parent, must_exist=True)
        shutil.move(str(src), str(dst))
        return {"moved": True, "source": src_rel.as_posix(), "destination": dst_rel.as_posix()}

    def copy_file(self, source: str, destination: str) -> dict:
        root = self.ensure_ready().resolve()
        src = self.resolve_file(source)
        if src.suffix.lower() == ".cyenc":
            raise ValidationError("File terenkripsi .cyenc tidak dapat disalin oleh agent.")
        dst_rel = self.sanitize_relative_path(destination, allow_dir=False)
        if dst_rel.suffix.lower() == ".cyenc":
            raise ValidationError("Ekstensi .cyenc tidak dapat dibuat oleh agent.")
        dst = root / dst_rel
        if dst.exists():
            raise ValidationError(f"Tujuan sudah ada: {dst_rel.as_posix()}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        self._verify_dir_inside_root(dst.parent, must_exist=True)
        shutil.copy2(str(src), str(dst))
        undo_entry = self._record_undo_entry(
            root,
            action="copy_storage_file",
            kind="remove_created_file",
            rel_path=dst_rel.as_posix(),
            sha256_after=self._sha256_file(dst),
        )
        return {
            "copied": True,
            "source": src.relative_to(root).as_posix(),
            "destination": dst_rel.as_posix(),
            "undo_id": undo_entry["undo_id"],
        }

    def search_text(
        self,
        query: str,
        *,
        rel_path: str = "",
        max_results: int = 30,
        use_regex: bool = False,
        include_filenames: bool = True,
    ) -> list[dict]:
        needle = (query or "").strip()
        if not needle:
            raise ValidationError("Kata kunci pencarian wajib diisi.")
        pattern = None
        if use_regex:
            if len(needle) > 200 or re.search(r"\([^()]*[+*{][^()]*\)\s*[+*{]", needle):
                raise ValidationError("Pola regex terlalu rumit.")
            try:
                pattern = re.compile(needle, re.IGNORECASE)
            except re.error as exc:
                raise ValidationError(f"Pola regex tidak valid: {exc}") from exc

        root = self.ensure_ready().resolve()
        base = root
        if rel_path.strip():
            sub = self.sanitize_relative_path(rel_path, allow_dir=True)
            candidate = root / sub
            if not candidate.exists():
                raise ValidationError(f"Path tidak ditemukan: {sub.as_posix()}")
            base = candidate
        results: list[dict] = []
        needle_low = needle.lower()

        def _match(text: str) -> bool:
            if pattern is not None:
                return pattern.search(text[:2000]) is not None
            return needle_low in text.lower()

        for item in self.list_files():
            fpath = (root / item["name"]).resolve()
            if base != root and base not in fpath.parents and fpath != base:
                continue
            if include_filenames and _match(item["name"]):
                results.append({
                    "file": item["name"],
                    "line": 0,
                    "snippet": "[nama file cocok]",
                })
                if len(results) >= max_results:
                    return results
            if item["extension"] not in TEXT_CODE_EXTENSIONS:
                continue
            try:
                content = fpath.read_text(encoding="utf-8")
            except Exception as exc:
                error_log.capture_error(exc, "storage.search_read_failed")
                continue
            for lineno, line in enumerate(content.splitlines(), 1):
                if _match(line):
                    results.append({
                        "file": item["name"],
                        "line": lineno,
                        "snippet": line.strip()[:160],
                    })
                    if len(results) >= max_results:
                        return results
        return results

    def trash_file(self, name_or_index: str) -> dict:
        root = self.ensure_ready().resolve()
        query = (name_or_index or "").strip()
        if not query:
            raise ValidationError("Nama file atau folder wajib diisi.")

        if query.isdigit():
            src = self.resolve_file(query)
        else:
            rel_p = self.sanitize_relative_path(query, allow_dir=True)
            src = root / rel_p
            if not src.exists():
                raise ValidationError(f"Item '{rel_p.as_posix()}' tidak ditemukan di storage.")
            self._verify_no_symlink_chain(root, src)

        if src.is_dir():
            for child in src.rglob("*"):
                if child.is_symlink():
                    raise ValidationError("Folder mengandung symlink dan tidak dapat dipindahkan.")
                if child.is_file() and child.suffix.lower() == ".cyenc":
                    raise ValidationError("Folder mengandung file terenkripsi .cyenc dan tidak dapat dipindahkan oleh agent.")
            rel = src.relative_to(root)
            trash_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
            dst = root / self.TRASH_DIR_NAME / trash_id / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            return {"trashed": True, "trash_id": trash_id, "name": rel.as_posix(), "kind": "dir"}

        if src.suffix.lower() == ".cyenc":
            raise ValidationError("File terenkripsi .cyenc tidak dapat dipindahkan ke sampah oleh agent.")
        rel = src.relative_to(root)
        trash_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
        dst = root / self.TRASH_DIR_NAME / trash_id / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return {"trashed": True, "trash_id": trash_id, "name": rel.as_posix(), "kind": "file"}

    def list_trash(self) -> list[dict]:
        root = self.ensure_ready().resolve()
        trash_root = root / self.TRASH_DIR_NAME
        if not trash_root.is_dir():
            return []
        items: list[dict] = []
        for bucket in sorted(trash_root.iterdir(), key=lambda p: p.name, reverse=True):
            if not bucket.is_dir() or bucket.is_symlink():
                continue
            for f in bucket.rglob("*"):
                if f.is_file() and not f.is_symlink():
                    rel = f.relative_to(bucket).as_posix()
                    try:
                        st = f.stat()
                    except OSError:
                        continue
                    items.append({
                        "trash_id": bucket.name,
                        "name": rel,
                        "size_human": format_size(st.st_size),
                    })
        return items

    def restore_trash(self, trash_id: str) -> dict:
        root = self.ensure_ready().resolve()
        tid = (trash_id or "").strip()
        if not tid or "/" in tid or "\\" in tid or tid in (".", ".."):
            raise ValidationError("ID sampah tidak valid.")
        bucket = (root / self.TRASH_DIR_NAME / tid).resolve()
        if not bucket.is_dir() or (root / self.TRASH_DIR_NAME).resolve() not in bucket.parents:
            raise ValidationError("Item sampah tidak ditemukan.")
        restored: list[str] = []
        for f in list(bucket.rglob("*")):
            if f.is_file() and not f.is_symlink():
                rel = f.relative_to(bucket)
                dst = root / rel
                self._verify_no_symlink_chain(root, dst)
                if dst.exists():
                    raise ValidationError(f"File '{rel.as_posix()}' sudah ada di storage.")
                dst.parent.mkdir(parents=True, exist_ok=True)
                self._verify_no_symlink_chain(root, dst)
                shutil.move(str(f), str(dst))
                restored.append(rel.as_posix())
        shutil.rmtree(bucket, ignore_errors=True)
        return {"restored": restored}

    def empty_trash(self, trash_id: str | None = None) -> int:
        root = self.ensure_ready().resolve()
        trash_root = (root / self.TRASH_DIR_NAME).resolve()
        if not trash_root.is_dir():
            return 0
        if trash_id:
            tid = trash_id.strip()
            if not tid or "/" in tid or "\\" in tid or tid in (".", ".."):
                raise ValidationError("ID sampah tidak valid.")
            bucket = (trash_root / tid).resolve()
            if not bucket.is_dir() or trash_root not in bucket.parents:
                raise ValidationError("Item sampah tidak ditemukan.")
            shutil.rmtree(bucket)
            return 1
        count = 0
        for child in list(trash_root.iterdir()):
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
                count += 1
        return count

    @staticmethod
    def _guard_python_source(code: str) -> None:
        lowered = code.lower()
        for bad in ("/data/data/com.termux", ".cyenc", "../", "..\\"):
            if bad in lowered:
                raise ValidationError(f"Script ditolak karena mereferensikan path terlarang: '{bad}'.")
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            raise ValidationError(f"Syntax error di script Python: {exc}") from exc

        blocked_modules = {"subprocess", "_posixsubprocess", "pty", "ctypes"}
        blocked_os_attrs = {
            "system", "popen", "fork", "forkpty",
            "spawnl", "spawnle", "spawnlp", "spawnlpe",
            "spawnv", "spawnve", "spawnvp", "spawnvpe",
            "execl", "execle", "execlp", "execlpe",
            "execv", "execve", "execvp", "execvpe",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in blocked_modules:
                        raise ValidationError(f"Modul '{top}' tidak diizinkan di sandbox storage.")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                if top in blocked_modules:
                    raise ValidationError(f"Modul '{top}' tidak diizinkan di sandbox storage.")
                if node.module == "os":
                    for alias in node.names:
                        if alias.name in blocked_os_attrs:
                            raise ValidationError(f"Impor 'os.{alias.name}' tidak diizinkan di sandbox storage.")
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                if node.value.id == "os" and node.attr in blocked_os_attrs:
                    raise ValidationError(f"Pemanggilan 'os.{node.attr}' tidak diizinkan di sandbox storage.")

    @staticmethod
    def _proot_distro_name() -> str:
        return (os.environ.get("CYHOEDDUSS_PROOT_DISTRO") or "debian").strip() or "debian"

    @staticmethod
    def _run_subprocess_with_pgkill(
        cmd: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        timeout: int,
    ) -> tuple[int, str, str, bool]:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            out, err = proc.communicate(timeout=timeout)
            return proc.returncode, (out or ""), (err or ""), False
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                out, err = proc.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                out, err = "", ""
            return -1, (out or ""), (err or ""), True

    def _proot_workspace(self) -> _proot_sb.HostProotWorkspace:
        return _proot_sb.HostProotWorkspace()

    def rebaseline_proot_rootfs(self) -> dict:
        distro = self._proot_distro_name()
        try:
            rootfs = _proot_sb.resolve_proot_rootfs(distro)
        except RuntimeError as exc:
            raise ValidationError(str(exc)) from exc
        ws = self._proot_workspace()
        ws.ensure_ready()
        with ws.execution_lock():
            old_fp = _proot_sb.load_rootfs_fingerprint(ws.root)
            fp = _proot_sb.compute_rootfs_fingerprint(rootfs)
            diff_summary = _proot_sb.diff_rootfs_special_entries(old_fp, fp)
            _proot_sb.save_rootfs_fingerprint(ws.root, fp)
        out = dict(fp)
        if diff_summary:
            out["diff_summary"] = diff_summary
        return out

    def _probe_proot_python(self, distro: str) -> tuple[bool, str]:
        if not shutil.which("proot"):
            return False, "proot tidak ditemukan di PATH"
        try:
            rootfs = _proot_sb.resolve_proot_rootfs(distro)
        except RuntimeError as exc:
            return False, str(exc)
        bootstrap = _proot_sb.build_seccomp_bootstrap(audit_wrapper_code="print('ok')\n", cpu_limit_sec=5)
        with tempfile.TemporaryDirectory(prefix="mnemos_probe_") as td:
            jdir = Path(td)
            tmpd = jdir / ".sandbox_tmp"
            tmpd.mkdir(parents=True, exist_ok=True)
            cmd, env = _proot_sb.build_raw_proot_command(
                rootfs=rootfs, job_dir=jdir, sandbox_tmp=tmpd, guest_script_argv=["-c", bootstrap],
            )
            try:
                rc, _out, err, timed_out = _proot_sb.run_streaming_capped(cmd, cwd=str(jdir), env=env, timeout=8)
            except OSError as exc:
                return False, str(exc)
        if timed_out:
            return False, "probe proot+seccomp timeout (8s)"
        if rc != 0:
            detail = (err or "").strip().splitlines()
            return False, (detail[-1] if detail else f"exit code {rc}")
        return True, ""

    def resolve_python_backend(self) -> str:
        mode = (os.environ.get("CYHOEDDUSS_PY_BACKEND") or "auto").strip().lower()
        if mode == "native":
            return "termux-native"
        if mode not in ("auto", "proot"):
            raise ValidationError(
                f"Nilai CYHOEDDUSS_PY_BACKEND tidak valid: '{mode}' (gunakan auto, native, atau proot)."
            )
        distro = self._proot_distro_name()
        ok, reason = self._probe_proot_python(distro)
        if ok:
            return "proot-debian"
        if mode == "proot":
            raise ValidationError(
                f"Backend proot wajib tidak tersedia untuk distro '{distro}': {reason}"
            )
        raise ValidationError(
            f"Backend proot tidak tersedia untuk distro '{distro}': {reason}. "
            "Set CYHOEDDUSS_PY_BACKEND=native jika memang ingin memakai termux-native."
        )

    @staticmethod
    def _build_python_audit_wrapper(*, force_home_tmp: bool = False) -> str:
        home_override = (
            "_SANDBOX_TMP = os.path.join(_ROOT, '.sandbox_tmp')\n"
            "os.environ['HOME'] = _SANDBOX_TMP\n"
            "os.environ['TMPDIR'] = _SANDBOX_TMP\n"
            if force_home_tmp
            else ""
        )
        return (
            "import os, runpy, sys\n"
            "_ROOT = os.path.realpath(sys.argv[1])\n"
            "_TARGET = os.path.realpath(sys.argv[2])\n"
            + home_override
            + ("if os.path.isdir('/workspace/inbox'):\n"
               "    import shutil\n"
               "    shutil.copytree('/workspace/inbox', os.path.join(_ROOT, 'inbox'), dirs_exist_ok=True)\n"
               if force_home_tmp else "")
            + "_READ_ALLOW = tuple(os.path.realpath(os.path.join(p, 'lib')) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix) if p)\n"
            "_SITE_ALLOW = tuple(os.path.realpath(p) for p in sys.path if p and ('site-packages' in p or 'dist-packages' in p or 'lib/python' in p))\n"
            "_SAFE_PREFIXES = _READ_ALLOW + _SITE_ALLOW\n"
            "def _in_dir(path_val, base):\n"
            "    return path_val == base or path_val.startswith(base + os.sep)\n"
            "def _check_path(raw_p, write=False):\n"
            "    if not isinstance(raw_p, (str, bytes, os.PathLike)):\n"
            "        return\n"
            "    p_str = os.fsdecode(raw_p)\n"
            "    if not p_str:\n"
            "        return\n"
            "    rp = os.path.realpath(p_str)\n"
            "    if rp == '/dev/null':\n"
            "        return\n"
            "    if rp.lower().endswith('.cyenc'):\n"
            "        raise PermissionError('Akses ke file .cyenc dilarang di sandbox')\n"
            "    if _in_dir(rp, _ROOT):\n"
            "        return\n"
            "    if not write and any(_in_dir(rp, pref) for pref in _SAFE_PREFIXES):\n"
            "        return\n"
            "    raise PermissionError(f'Akses di luar folder storage ditolak: {p_str}')\n"
            "def _audit(event, args):\n"
            "    if event == 'open' and args:\n"
            "        path_arg = args[0]\n"
            "        if len(args) > 1 and args[1] is None and isinstance(path_arg, (str, bytes, os.PathLike)) and os.path.isdir(path_arg):\n"
            "            raise PermissionError('Membuka folder lewat os.open dilarang di sandbox')\n"
            "        mode_arg = str(args[1]) if len(args) > 1 and args[1] else 'r'\n"
            "        flags_arg = args[2] if len(args) > 2 and isinstance(args[2], int) else 0\n"
            "        is_w = any(c in mode_arg for c in ('w', 'a', 'x', '+')) or bool(flags_arg & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC))\n"
            "        _check_path(path_arg, write=is_w)\n"
            "    elif event in ('os.remove', 'os.unlink', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.truncate', 'os.utime', 'os.chown') and args:\n"
            "        _check_path(args[0], write=True)\n"
            "    elif event == 'os.rename' and len(args) >= 2:\n"
            "        _check_path(args[0], write=True)\n"
            "        _check_path(args[1], write=True)\n"
            "    elif event in ('os.chdir', 'os.scandir', 'os.listdir') and args:\n"
            "        _check_path(args[0], write=False)\n"
            "    elif event in ('os.symlink', 'os.link', 'os.mkfifo', 'os.mknod', 'subprocess.Popen', 'os.system', 'os.popen', 'os.exec', 'os.fork', 'os.forkpty', 'os.posix_spawn', 'pty.spawn', 'ctypes.dlopen', 'ctypes.dlsym'):\n"
            "        raise PermissionError(f'Operasi sistem {event} dilarang di sandbox')\n"
            "    elif event == 'sqlite3.connect' and args:\n"
            "        db = os.fsdecode(args[0])\n"
            "        if db.startswith('file:'):\n"
            "            raise PermissionError('URI sqlite dilarang di sandbox')\n"
            "        if db not in ('', ':memory:'):\n"
            "            _check_path(db, write=True)\n"
            "    elif event in ('socket.connect', 'socket.sendto', 'socket.sendmsg', 'socket.bind', 'socket.getaddrinfo'):\n"
            "        raise PermissionError('Operasi jaringan dilarang di sandbox storage')\n"
            "import shutil\n"
            "shutil._use_fd_functions = False\n"
            "if hasattr(shutil, '_rmtree_unsafe'):\n"
            "    shutil._rmtree_impl = shutil._rmtree_unsafe\n"
            "sys.argv = [_TARGET] + sys.argv[3:]\n"
            "sys.addaudithook(_audit)\n"
            "runpy.run_path(_TARGET, run_name='__main__')\n"
        )

    PROOT_WORKSPACE_ROOT = "/workspace/jobs"
    PROOT_MAX_EXPORT_BYTES = 20 * 1024 * 1024
    PROOT_INBOX = "/workspace/inbox"
    PROOT_AUTO_MAX_FILES = 10
    PROOT_AUTO_MAX_BYTES = 20 * 1024 * 1024

    def _detect_proot_inputs(self, root: Path, target: Path, code: str, args: list[str]) -> list[list[str]]:
        """File storage yang disebut skrip (string literal, argumen, modul lokal)."""
        wanted: list[tuple[Path, str]] = []
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return []
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                wanted.append((root / node.value, node.value))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
                for name in names:
                    mod = name.split(".")[0] + ".py"
                    wanted.append((target.parent / mod, mod))
        wanted += [(root / a, a) for a in args]

        found: dict[str, str] = {}
        total = 0
        for path, rel in wanted:
            try:
                rel = self._validate_proot_rel_path(rel)
                if not path.is_file() or path.is_symlink():
                    continue
                real = path.resolve()
                if any(p.startswith(".") for p in real.relative_to(root).parts):
                    continue
            except (ValidationError, OSError, ValueError):
                continue
            if real == target or rel == target.name or rel in found:
                continue
            total += real.stat().st_size
            found[rel] = str(real)
            if len(found) > self.PROOT_AUTO_MAX_FILES or total > self.PROOT_AUTO_MAX_BYTES:
                raise ValidationError("Terlalu banyak/besar file yang dirujuk skrip untuk disalin ke proot.")
        return [
            [rel, Path(real).relative_to(root).as_posix(), hashlib.sha256(Path(real).read_bytes()).hexdigest()]
            for rel, real in found.items()
        ]

    def _export_proot_outputs(self, root: Path, res: dict, inputs: list) -> None:
        """Salin hasil job ke proot_out/; input yang tidak berubah dilewati."""
        unchanged = {rel: digest for rel, _src, digest in inputs}
        jid = res.get("job_id")
        exported, errors = [], []
        names = res.get("artifacts") or []
        for name in names[: self.PROOT_AUTO_MAX_FILES]:
            try:
                dest = self.export_from_proot_job(jid, name)["dest"]
                out = root / dest
                _h = hashlib.sha256()
                with out.open("rb") as _fh:
                    for _chunk in iter(lambda: _fh.read(65536), b""):
                        _h.update(_chunk)
                if unchanged.get(name) == _h.hexdigest():
                    out.unlink()
                    if not any(out.parent.iterdir()):
                        out.parent.rmdir()
                else:
                    exported.append(dest)
            except (ValidationError, OSError) as exc:
                errors.append(f"{name}: {exc}")
        res["exported"], res["export_errors"] = exported, errors
        res["artifacts"] = [n for n in names if n not in unchanged] if (errors or len(names) > 10) else []
        if names and not exported and not errors and len(names) <= 10:
            try:
                self.clean_proot_job(jid)
                res["job_id"] = ""
            except ValidationError:
                pass

    def list_proot_inbox(self) -> list[str]:
        return self._proot_workspace().list_inbox()

    def clean_proot_inbox(self) -> list[str]:
        return self._proot_workspace().clean_inbox()

    @staticmethod
    def _validate_proot_job_id(job_id: str) -> str:
        jid = (job_id or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", jid):
            raise ValidationError("job_id tidak valid (gunakan huruf, angka, '-', '_').")
        return jid

    @staticmethod
    def _validate_proot_rel_path(rel_path: str) -> str:
        raw = (rel_path or "").strip().replace("\\", "/")
        if not raw or raw.startswith("/") or "\x00" in raw:
            raise ValidationError("Path file di workspace proot tidak valid.")
        parts = [p for p in raw.split("/") if p]
        if not parts:
            raise ValidationError("Path file di workspace proot kosong.")
        for part in parts:
            if part in (".", "..") or part.startswith("."):
                raise ValidationError(f"Bagian path terlarang di workspace proot: '{part}'.")
        joined = "/".join(parts)
        if joined.lower().endswith(".cyenc"):
            raise ValidationError("File '.cyenc' tidak diizinkan untuk transfer proot.")
        return joined

    def _stage_bytes_into_proot(self, data: bytes, rel_dest: str, job_id: str) -> str:
        jid = self._validate_proot_job_id(job_id)
        safe_rel = self._validate_proot_rel_path(rel_dest)
        ws = self._proot_workspace()
        ws.ensure_ready()
        try:
            ws.stage_bytes(jid, safe_rel, data)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return f"/workspace/job/{safe_rel}"

    def _stage_file_into_proot(self, src_file: Path, rel_dest: str, job_id: str, distro: str, *, timeout: int = 15) -> str:
        del distro, timeout
        return self._stage_bytes_into_proot(Path(src_file).read_bytes(), rel_dest, job_id)

    def _list_proot_job_files(self, distro: str, job_id: str, *, timeout: int = 10) -> list[str]:
        del distro, timeout
        return self._proot_workspace().list_job_files(self._validate_proot_job_id(job_id))

    def list_proot_jobs(self) -> list[dict]:
        return self._proot_workspace().list_jobs()

    def import_to_proot_inbox(self, rel_path: str) -> dict:
        src_file = self.resolve_file(rel_path)
        name = self._validate_proot_rel_path(src_file.name)
        if src_file.stat().st_size > self.PROOT_MAX_EXPORT_BYTES:
            raise ValidationError("Ukuran file melebihi batas impor (20 MB).")
        ws = self._proot_workspace()
        ws.ensure_ready()
        dst = ws.inbox_dir / name
        if dst.is_symlink():
            raise ValidationError("Target inbox tidak boleh berupa symlink.")
        existing_files = [ws.inbox_dir / n for n in ws.list_inbox() if n != name]
        if len(existing_files) + 1 > _proot_sb.MAX_JOB_FILES:
            raise ValidationError(f"Jumlah file inbox melebihi batas kuota ({_proot_sb.MAX_JOB_FILES} file).")
        existing_bytes = sum(p.stat().st_size for p in existing_files)
        if existing_bytes + src_file.stat().st_size > _proot_sb.MAX_JOB_DISK_BYTES:
            raise ValidationError("Ukuran total inbox melebihi batas kuota.")
        _nofollow = getattr(os, "O_NOFOLLOW", 0)
        _sfd = os.open(src_file, os.O_RDONLY | _nofollow)
        try:
            _dfd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _nofollow, 0o600)
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(_dfd, 0o600)
                with os.fdopen(_sfd, "rb") as _sf:
                    _sfd = -1
                    with os.fdopen(_dfd, "wb") as _df:
                        _dfd = -1
                        shutil.copyfileobj(_sf, _df, length=65536)
            finally:
                if _dfd >= 0:
                    os.close(_dfd)
        finally:
            if _sfd >= 0:
                os.close(_sfd)
        return {"name": name, "script_path": f"inbox/{name}", "distro": self._proot_distro_name()}

    def export_from_proot_job(self, job_id: str, rel_file: str, dest_name: str | None = None) -> dict:
        jid = self._validate_proot_job_id(job_id)
        safe_rel = self._validate_proot_rel_path(rel_file)
        out_name = self._validate_proot_rel_path(dest_name or Path(safe_rel).name).split("/")[-1]
        ws = self._proot_workspace()
        jdir = ws.job_path(jid)
        src_path = jdir / safe_rel
        if not src_path.exists() or src_path.is_symlink() or not src_path.is_file():
            raise ValidationError("File tidak ditemukan atau bukan file reguler.")
        resolved_src = src_path.resolve()
        try:
            resolved_src.relative_to(jdir)
        except ValueError as exc:
            raise ValidationError("Path file keluar dari direktori job.") from exc
        if resolved_src.stat().st_size > self.PROOT_MAX_EXPORT_BYTES:
            raise ValidationError("Ukuran file melebihi batas ekspor (20 MB).")
        root = self.ensure_ready().resolve()
        out_dir = root / "proot_out" / jid
        out_dir.mkdir(parents=True, exist_ok=True)
        final_path = out_dir / out_name
        stem, suffix = Path(out_name).stem, Path(out_name).suffix
        n = 1
        _nofollow = getattr(os, "O_NOFOLLOW", 0)
        _sfd = os.open(resolved_src, os.O_RDONLY | _nofollow)
        try:
            while True:
                try:
                    _dfd = os.open(final_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _nofollow, 0o600)
                    break
                except FileExistsError:
                    final_path = out_dir / f"{stem}_{n}{suffix}"
                    n += 1
            try:
                if hasattr(os, "fchmod"):
                    os.fchmod(_dfd, 0o600)
                with os.fdopen(_sfd, "rb") as _sf:
                    _sfd = -1
                    with os.fdopen(_dfd, "wb") as _df:
                        _dfd = -1
                        shutil.copyfileobj(_sf, _df, length=65536)
            finally:
                if _dfd >= 0:
                    os.close(_dfd)
        finally:
            if _sfd >= 0:
                os.close(_sfd)
        return {"job_id": jid, "source": f"/workspace/job/{safe_rel}", "dest": final_path.relative_to(root).as_posix(), "bytes": final_path.stat().st_size}

    def clean_proot_job(self, job_id: str | None = None, *, remove_all: bool = False) -> dict:
        if not remove_all and not job_id:
            raise ValidationError("Tentukan job_id atau gunakan --all.")
        jid = None if remove_all else self._validate_proot_job_id(job_id or "")
        return {"removed": self._proot_workspace().clean_job(jid, remove_all=remove_all), "distro": self._proot_distro_name()}

    def _execute_in_proot(self, root: Path, target: Path, args: list[str], timeout: int, distro: str, job_id: str | None = None, script_bytes: bytes | None = None) -> dict:
        rel_script = target.relative_to(root).as_posix()
        jid = self._validate_proot_job_id(job_id or f"run_{uuid4().hex[:8]}")
        ws = self._proot_workspace()
        ws.ensure_ready()
        with ws.execution_lock():
            try:
                rootfs = _proot_sb.resolve_proot_rootfs(distro)
            except RuntimeError as exc:
                raise ValidationError(str(exc)) from exc
            fp_ok, fp_msg, _fp = _proot_sb.verify_or_init_rootfs_fingerprint(rootfs, ws.root)
            if not fp_ok:
                raise ValidationError(fp_msg)
            data = script_bytes if script_bytes is not None else target.read_bytes()
            container_target = self._stage_bytes_into_proot(data, Path(rel_script).name, jid)
            ws.copy_inbox_to_job(jid)
            jdir = ws.job_path(jid)
            sandbox_tmp = jdir / ".sandbox_tmp"
            sandbox_tmp.mkdir(parents=True, exist_ok=True)
            audit_wrapper = self._build_python_audit_wrapper(force_home_tmp=False)
            bootstrap = _proot_sb.build_seccomp_bootstrap(audit_wrapper_code=audit_wrapper, cpu_limit_sec=timeout)
            cmd, clean_env = _proot_sb.build_raw_proot_command(
                rootfs=rootfs, job_dir=jdir, sandbox_tmp=sandbox_tmp,
                guest_script_argv=["-c", bootstrap, "/workspace/job", container_target, *args],
            )
            rc, out, err, timed_out = _proot_sb.run_streaming_capped(cmd, cwd=str(ws.root), env=clean_env, timeout=timeout, watch_dir=jdir)
            listed = [f for f in ws.list_job_files(jid) if not f.startswith("inbox/")]
            script_name = Path(rel_script).name
            artifacts = [f for f in listed if f != script_name]
            container_root = f"{self.PROOT_WORKSPACE_ROOT}/{jid}"
            if listed == [script_name]:
                try:
                    ws.clean_job(jid)
                    jid, container_root = "", ""
                except Exception as exc:
                    error_log.capture_error(exc, "storage.proot_cleanup_failed")
            return {
                "script": rel_script, "backend": "proot-debian", "job_id": jid,
                "proot_job_dir": container_root, "artifacts": artifacts,
                "returncode": -1 if timed_out else rc, "stdout": out,
                "stderr": (err + f"\n[Timeout setelah {timeout} detik]").strip() if timed_out else err,
                "timed_out": timed_out,
            }

    def prepare_python_run(
        self,
        script_path: str,
        *,
        args: str | list[str] = "",
        timeout_sec: int = 15,
    ) -> dict:
        root = self.ensure_ready().resolve()
        target = self.resolve_file(script_path)
        if target.suffix.lower() != ".py":
            raise ValidationError("Hanya file berekstensi '.py' yang dapat dijalankan.")
        try:
            code = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError("File script harus berupa teks UTF-8.") from exc

        self._guard_python_source(code)
        if len(code) > 12_000:
            raise ValidationError("Script terlalu panjang untuk ditinjau penuh (maksimal 12000 karakter).")
        sha256 = hashlib.sha256(code.encode("utf-8")).hexdigest()

        if isinstance(args, str):
            raw_args = shlex.split(args) if args.strip() else []
        elif isinstance(args, list):
            raw_args = [str(a) for a in args]
        else:
            raise ValidationError("Format argumen script tidak valid.")
        for item in raw_args:
            if "\x00" in item:
                raise ValidationError("Argumen mengandung karakter tidak valid.")

        try:
            timeout = int(timeout_sec)
        except (TypeError, ValueError):
            timeout = 15
        timeout = max(1, min(30, timeout))

        backend = self.resolve_python_backend()
        result = {
            "script": target.relative_to(root).as_posix(),
            "args": raw_args,
            "timeout_sec": timeout,
            "sha256": sha256,
            "preview": code,
            "backend": backend,
        }
        if backend == "proot-debian":
            result["proot_distro"] = self._proot_distro_name()
            result["inputs"] = self._detect_proot_inputs(root, target, code, raw_args)
            try:
                result["inbox"] = self.list_proot_inbox()
            except (ValidationError, OSError):
                result["inbox"] = []
        return result

    def execute_prepared_python(self, pending: dict) -> dict:
        if not isinstance(pending, dict) or not pending.get("script"):
            raise ValidationError("Permintaan eksekusi Python tidak valid.")
        if os.environ.get("CYHOEDDUSS_ALLOW_PY") != "1":
            raise ValidationError(
                "Eksekusi Python nonaktif. Sandbox bukan batas keamanan; "
                "ketik /python on (atau export CYHOEDDUSS_ALLOW_PY=1)"
            )
        root = self.ensure_ready().resolve()
        target = self.resolve_file(str(pending["script"]))
        if target.suffix.lower() != ".py":
            raise ValidationError("Hanya file '.py' yang dapat dijalankan.")

        code = target.read_text(encoding="utf-8")
        self._guard_python_source(code)
        current_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
        if current_hash != pending.get("sha256"):
            raise ValidationError(
                "Isi script berubah setelah permintaan konfirmasi; silakan minta ulang eksekusi."
            )

        sandbox_tmp = root / ".sandbox_tmp"
        sandbox_tmp.mkdir(parents=True, exist_ok=True)
        timeout = max(1, min(30, int(pending.get("timeout_sec") or 15)))
        args = list(pending.get("args") or [])
        backend = str(pending.get("backend") or "termux-native")

        if backend == "proot-debian":
            distro = str(pending.get("proot_distro") or self._proot_distro_name())
            inputs = list(pending.get("inputs") or [])
            sources = []
            for rel, src, digest in inputs:
                path = (root / src).resolve()
                path.relative_to(root)
                if not path.is_file():
                    raise ValidationError(f"File '{src}' tidak ditemukan setelah permintaan konfirmasi.")
                raw_bytes = path.read_bytes()
                if hashlib.sha256(raw_bytes).hexdigest() != digest:
                    raise ValidationError(
                        f"File '{src}' berubah setelah permintaan konfirmasi; silakan minta ulang eksekusi."
                    )
                sources.append((raw_bytes, rel))
            jid = f"run_{uuid4().hex[:8]}"
            try:
                for raw_bytes, rel in sources:
                    self._stage_bytes_into_proot(raw_bytes, rel, jid)
                res = self._execute_in_proot(root, target, args, timeout, distro, job_id=jid, script_bytes=code.encode("utf-8"))
            except Exception:
                try:
                    self._proot_workspace().clean_job(jid)
                except Exception as clean_exc:
                    error_log.capture_error(clean_exc, "storage.proot_cleanup_failed")
                raise
            if res.get("returncode") == 0:
                self._export_proot_outputs(root, res, inputs)
            return res

        clean_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
            "HOME": str(sandbox_tmp),
            "TMPDIR": str(sandbox_tmp),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        audit_wrapper = self._build_python_audit_wrapper(force_home_tmp=False)
        cmd = [sys.executable, "-I", "-c", audit_wrapper, str(root), str(target), *args]
        rc, out, err, timed_out = self._run_subprocess_with_pgkill(
            cmd, cwd=str(root), env=clean_env, timeout=timeout,
        )
        if timed_out:
            return {
                "script": target.relative_to(root).as_posix(),
                "backend": "termux-native",
                "returncode": -1,
                "stdout": out[:8000],
                "stderr": (err + f"\n[Timeout setelah {timeout} detik]").strip()[:8000],
                "timed_out": True,
            }
        return {
            "script": target.relative_to(root).as_posix(),
            "backend": "termux-native",
            "returncode": rc,
            "stdout": out[:8000],
            "stderr": err[:8000],
            "timed_out": False,
        }
