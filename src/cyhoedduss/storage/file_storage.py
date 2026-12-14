"""Local unencrypted file storage manager for CYHOEDDUSS NEXUS."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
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
        stem, ext = _split_name_and_ext(clean_name)
        counter = 1
        while True:
            numbered = root / f"{stem}_{counter}{ext}"
            if not numbered.exists():
                return numbered
            counter += 1

    def _verify_inside_root(self, target: Path) -> Path:
        root = self.ensure_ready().resolve()
        resolved = target.resolve()
        if resolved == root or root not in resolved.parents:
            raise ValidationError("Akses file di luar folder storage ditolak.")
        if target.is_symlink():
            raise ValidationError("Symlink tidak diizinkan di folder storage.")
        if not resolved.is_file():
            raise ValidationError(f"File tidak ditemukan: {target.name}")
        return resolved

    def list_files(self) -> list[dict]:
        """List supported files in the storage directory."""
        root = self.ensure_ready()
        entries = []
        try:
            children = sorted(root.iterdir(), key=lambda item: item.name.lower())
        except OSError as exc:
            raise ValidationError(
                f"Gagal membaca isi storage '{root}': {exc}"
            ) from exc

        index = 1
        for child in children:
            if child.is_symlink() or not child.is_file():
                continue
            _, ext = _split_name_and_ext(child.name)
            try:
                stat_res = child.stat()
            except OSError:
                continue
            entries.append(
                {
                    "index": index,
                    "name": child.name,
                    "size_bytes": stat_res.st_size,
                    "size_human": format_size(stat_res.st_size),
                    "kind": _classify_kind(ext),
                    "extension": ext,
                    "modified_at": datetime.fromtimestamp(
                        stat_res.st_mtime
                    ).isoformat(timespec="seconds"),
                }
            )
            index += 1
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

        if "/" in query or "\\" in query or query in (".", ".."):
            raise ValidationError("Nama file tidak boleh berisi path.")

        target = self.root_dir / query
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

        clean_name = self.sanitize_filename(filename)
        dest = self._next_available_path(clean_name)
        total = 0
        remaining = content_length

        try:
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

        clean_name = self.sanitize_filename(filename)
        _, ext = _split_name_and_ext(clean_name)
        if ext not in TEXT_CODE_EXTENSIONS:
            raise ValidationError(
                f"Penulisan hanya diizinkan untuk file teks/kode ({ext} tidak didukung)."
            )

        root = self.ensure_ready().resolve()
        dest = root / clean_name
        if dest.is_symlink():
            raise ValidationError("Symlink tidak diizinkan di folder storage.")
        resolved_dest = dest.resolve()
        if resolved_dest == root or root not in resolved_dest.parents:
            raise ValidationError("Akses file di luar folder storage ditolak.")

        if norm_mode == "create" and dest.exists():
            raise ValidationError(
                f"File '{clean_name}' sudah ada. Gunakan mode 'overwrite' atau 'append'."
            )
        if dest.exists() and not dest.is_file():
            raise ValidationError(f"Target '{clean_name}' bukan file.")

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
            dest.write_bytes(payload)

        final_size = dest.stat().st_size
        return {
            "name": clean_name,
            "mode": norm_mode,
            "size_bytes": final_size,
            "size_human": format_size(final_size),
            "path": str(dest),
        }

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

        target.write_bytes(payload)
        return {
            "name": target.name,
            "replacements": replacements,
            "size_bytes": len(payload),
            "size_human": format_size(len(payload)),
        }
