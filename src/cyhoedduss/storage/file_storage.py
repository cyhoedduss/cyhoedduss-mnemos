"""Local unencrypted file storage manager for CYHOEDDUSS NEXUS."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re
import ast
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import threading
from uuid import uuid4
import tarfile
import zipfile

from ..errors import ValidationError


MAX_STORAGE_FILE_BYTES = 50 * 1024 * 1024  # 50 MB
CHUNK_SIZE = 64 * 1024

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

    @staticmethod
    def _check_python_syntax(path: Path) -> dict:
        if path.suffix.lower() != ".py":
            return {}
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=path.name)
            return {"syntax_ok": True}
        except SyntaxError as exc:
            return {"syntax_ok": False, "syntax_error": f"baris {exc.lineno or '?'}, kolom {exc.offset or '?'}: {exc.msg}"}
        except Exception:
            return {}

    def _backup_to_trash(self, target: Path, root: Path) -> str:
        rel = target.relative_to(root)
        trash_id = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex[:6]}"
        dst = root / self.TRASH_DIR_NAME / trash_id / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(target), str(dst))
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
        if not src.exists() or not src.is_file():
            raise ValidationError(f"File sumber tidak ditemukan: {source_path}")

        size = src.stat().st_size
        if size > self.max_file_bytes:
            raise ValidationError(
                f"Ukuran file ({format_size(size)}) melebihi batas maksimal "
                f"{format_size(self.max_file_bytes)}."
            )

        clean_name = self.sanitize_filename(src.name)
        with src.open("rb") as handle:
            return self.save_stream(clean_name, handle, content_length=size)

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
            lines = [
                f"Arsip: {target.name} ({format_size(size)})",
                "Daftar isi (maksimal 50 entri):",
            ]
            if ext == ".zip":
                with zipfile.ZipFile(target, "r") as zf:
                    infos = zf.infolist()[:50]
                    for info in infos:
                        lines.append(
                            f"- {info.filename} ({format_size(info.file_size)})"
                        )
                    if len(zf.infolist()) > 50:
                        lines.append(
                            f"... (+{len(zf.infolist()) - 50} entri lainnya)"
                        )
            else:
                with tarfile.open(target, "r:gz") as tf:
                    members = tf.getmembers()[:50]
                    for member in members:
                        lines.append(
                            f"- {member.name} ({format_size(member.size)})"
                        )
            return "\n".join(lines)[:max_chars]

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
            except Exception:
                pass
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
        payload = content.encode("utf-8")
        if norm_mode == "append" and dest.exists():
            existing_bytes = dest.stat().st_size
            if existing_bytes + len(payload) > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran akhir melebihi batas maksimal {format_size(self.max_file_bytes)}."
                )
            with dest.open("ab") as handle:
                handle.write(payload)
        else:
            if len(payload) > self.max_file_bytes:
                raise ValidationError(
                    f"Ukuran file ({format_size(len(payload))}) melebihi batas maksimal "
                    f"{format_size(self.max_file_bytes)}."
                )
            if norm_mode == "overwrite" and dest.exists():
                backup_trash_id = self._backup_to_trash(dest, root)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)

        final_size = dest.stat().st_size
        result = {
            "name": clean_name,
            "mode": norm_mode,
            "size_bytes": final_size,
            "size_human": format_size(final_size),
            "path": str(dest),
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

        target = self.resolve_file(name_or_index)
        _, ext = _split_name_and_ext(target.name)
        if ext not in TEXT_CODE_EXTENSIONS:
            raise ValidationError(
                f"Edit hanya diizinkan untuk file teks/kode ({ext} tidak didukung)."
            )

        try:
            current = target.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(f"File '{target.name}' bukan teks UTF-8 yang valid.") from exc

        count = current.count(old_text)
        if count == 0:
            raise ValidationError(f"Teks target tidak ditemukan di '{target.name}'.")
        if count > 1 and not replace_all:
            raise ValidationError(
                f"Teks target ditemukan {count} kali di '{target.name}'. "
                "Perjelas old_text agar unik atau aktifkan replace_all."
            )

        if replace_all:
            updated = current.replace(old_text, new_text)
            replacements = count
        else:
            updated = current.replace(old_text, new_text, 1)
            replacements = 1

        payload = updated.encode("utf-8")
        if len(payload) > self.max_file_bytes:
            raise ValidationError(
                f"Ukuran file hasil edit melebihi batas maksimal {format_size(self.max_file_bytes)}."
            )

        root = self.ensure_ready().resolve()
        backup_trash_id = self._backup_to_trash(target, root)
        target.write_bytes(payload)
        return {
            "name": target.name,
            "replacements": replacements,
            "size_bytes": len(payload),
            "size_human": format_size(len(payload)),
            "backup_trash_id": backup_trash_id,
            **self._check_python_syntax(target),
        }

    def create_dir(self, rel_dir: str) -> dict:
        root = self.ensure_ready().resolve()
        rel = self.sanitize_relative_path(rel_dir, allow_dir=True)
        target = root / rel
        if target.exists() and not target.is_dir():
            raise ValidationError(f"Sudah ada file dengan nama '{rel.as_posix()}'.")
        target.mkdir(parents=True, exist_ok=True)
        self._verify_dir_inside_root(target, must_exist=True)
        return {"created": True, "path": rel.as_posix()}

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
        return {"copied": True, "source": src.relative_to(root).as_posix(), "destination": dst_rel.as_posix()}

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
            except Exception:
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
                if dst.exists():
                    raise ValidationError(f"File '{rel.as_posix()}' sudah ada di storage.")
                dst.parent.mkdir(parents=True, exist_ok=True)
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

        blocked_modules = {"subprocess", "pty", "ctypes"}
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

        return {
            "script": target.relative_to(root).as_posix(),
            "args": raw_args,
            "timeout_sec": timeout,
            "sha256": sha256,
            "preview": code,
        }

    def execute_prepared_python(self, pending: dict) -> dict:
        if not isinstance(pending, dict) or not pending.get("script"):
            raise ValidationError("Permintaan eksekusi Python tidak valid.")
        if os.environ.get("CYHOEDDUSS_ALLOW_PY") != "1":
            raise ValidationError(
                "Eksekusi Python nonaktif. Sandbox bukan batas keamanan; "
                "aktifkan sadar risiko dengan: export CYHOEDDUSS_ALLOW_PY=1"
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
        clean_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8"),
            "HOME": str(sandbox_tmp),
            "TMPDIR": str(sandbox_tmp),
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }

        audit_wrapper = (
            "import os, runpy, sys\n"
            "_ROOT = os.path.realpath(sys.argv[1])\n"
            "_TARGET = os.path.realpath(sys.argv[2])\n"
            "_READ_ALLOW = tuple(os.path.realpath(os.path.join(p, 'lib')) for p in (sys.prefix, sys.base_prefix, sys.exec_prefix) if p)\n"
            "_SITE_ALLOW = tuple(os.path.realpath(p) for p in sys.path if p and ('site-packages' in p or 'lib/python' in p))\n"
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
            "    elif event in ('socket.connect', 'socket.sendto', 'socket.sendmsg', 'socket.bind', 'socket.getaddrinfo'):\n"
            "        raise PermissionError('Operasi jaringan dilarang di sandbox storage')\n"
            "sys.argv = [_TARGET] + sys.argv[3:]\n"
            "sys.addaudithook(_audit)\n"
            "runpy.run_path(_TARGET, run_name='__main__')\n"
        )
        cmd = [sys.executable, "-I", "-c", audit_wrapper, str(root), str(target), *(pending.get("args") or [])]
        timeout = max(1, min(30, int(pending.get("timeout_sec") or 15)))
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(root),
                env=clean_env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return {
                "script": target.relative_to(root).as_posix(),
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[:8000],
                "stderr": (proc.stderr or "")[:8000],
                "timed_out": False,
            }
        except subprocess.TimeoutExpired as exc:
            out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return {
                "script": target.relative_to(root).as_posix(),
                "returncode": -1,
                "stdout": out[:8000],
                "stderr": (err + f"\n[Timeout setelah {timeout} detik]").strip()[:8000],
                "timed_out": True,
            }
