"""Reusable procedural skills (SKILL.md) with user-approval workflow."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
from uuid import uuid4

from .errors import ValidationError


_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
MAX_SKILL_BODY_CHARS = 8_000
MAX_SKILL_DESC_CHARS = 240


BUILTIN_SKILLS: tuple[tuple[str, str, str], ...] = (
    (
        "riset-web-terverifikasi",
        "Riset topik terkini lewat web search dan verifikasi langsung isi sumber.",
        (
            "1. Gunakan tool 'web_search' dengan kueri spesifik dan bahasa yang sesuai topik.\n"
            "2. Buka halaman sumber utama menggunakan 'read_url' sebelum mengutip angka, tanggal, atau klaim penting.\n"
            "3. Sajikan ringkasan yang padat, sebutkan sumbernya, dan nyatakan jelas jika ada fakta yang belum terverifikasi."
        ),
    ),
    (
        "tinjau-kode-dan-bug",
        "Analisis kode untuk menemukan bug, edge case, dan risiko keamanan.",
        (
            "1. Baca konteks kode terlebih dahulu ('read_workspace_file' atau 'read_storage_file' bila file ada).\n"
            "2. Periksa alur error, validasi input, path traversal, dan potensi regresi.\n"
            "3. Jelaskan akar masalah secara ringkas lalu berikan perbaikan paling minimal dan aman."
        ),
    ),
    (
        "ringkas-dokumen-storage",
        "Baca dan rangkum file kerja dari folder cyhoedduss-storage secara terstruktur.",
        (
            "1. Periksa daftar file dengan 'list_storage_files' bila nama file belum pasti.\n"
            "2. Baca isi file relevan menggunakan 'read_storage_file'.\n"
            "3. Rangkum poin utama, angka/tanggal penting, serta daftar tindak lanjut secara jelas."
        ),
    ),
    (
        "susun-rencana-harian",
        "Susun prioritas tugas, jadwal harian, dan langkah kerja yang realistis.",
        (
            "1. Kelompokkan tugas berdasarkan urgensi dan ketergantungan.\n"
            "2. Buat langkah konkret yang bisa langsung dikerjakan beserta estimasi waktunya.\n"
            "3. Sesuaikan dengan proyek aktif atau jadwal yang sudah ada bila relevan."
        ),
    ),
    (
        "buat-draf-pesan-profesional",
        "Tulis satu draf pesan, email, atau laporan singkat siap kirim.",
        (
            "1. Pahami tujuan pesan, penerima, dan nada yang diminta (formal atau santai).\n"
            "2. Hasilkan satu draf terbaik yang langsung siap pakai tanpa basa-basi pembuka.\n"
            "3. Pastikan inti pesan jelas di awal dan ajakan tindak lanjutnya spesifik."
        ),
    ),
)


def _validate_slug(name: str) -> str:
    if not isinstance(name, str):
        raise ValidationError("Nama skill harus berupa teks.")
    cleaned = name.strip().lower()
    if not _SLUG_RE.fullmatch(cleaned):
        raise ValidationError(
            "Nama skill harus berupa huruf kecil, angka, atau '-' (1-48 karakter)."
        )
    return cleaned


def _validate_text(value: str, field: str, max_len: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} tidak boleh kosong.")
    cleaned = value.strip()
    if len(cleaned) > max_len or "\x00" in cleaned:
        raise ValidationError(f"{field} melebihi batas atau mengandung karakter tidak valid.")
    return cleaned


@dataclass(frozen=True)
class SkillSpec:
    name: str
    description: str
    body: str
    path: Path
    builtin: bool = False


@dataclass(frozen=True)
class SkillCandidate:
    candidate_id: str
    name: str
    description: str
    body: str


_BUILTIN_SKILL_MAP: dict[str, SkillSpec] = {
    name: SkillSpec(
        name=name,
        description=description,
        body=body,
        path=Path(f"<builtin:{name}>"),
        builtin=True,
    )
    for name, description, body in BUILTIN_SKILLS
}


class SkillManager:
    """Manages local SKILL.md files, read-only built-in skills, and pending AI proposals."""

    def __init__(self, skills_dir: Path | str, *, include_builtins: bool = False):
        self.skills_dir = Path(skills_dir).resolve()
        self.include_builtins = bool(include_builtins)
        self._pending: dict[str, SkillCandidate] = {}

    def _skill_file(self, name: str) -> Path:
        slug = _validate_slug(name)
        target = (self.skills_dir / slug / "SKILL.md").resolve()
        try:
            target.relative_to(self.skills_dir)
        except ValueError as exc:
            raise ValidationError("Path skill tidak valid.") from exc
        return target

    @staticmethod
    def _parse_skill_md(raw: str, fallback_name: str, path: Path) -> SkillSpec:
        name = fallback_name
        description = ""
        body = raw.strip()
        if raw.startswith("---"):
            parts = raw.split("---", 2)
            if len(parts) == 3:
                frontmatter = parts[1]
                body = parts[2].strip()
                for line in frontmatter.splitlines():
                    if ":" not in line:
                        continue
                    key, val = line.split(":", 1)
                    k = key.strip().lower()
                    v = val.strip().strip('"').strip("'")
                    if k == "name" and v:
                        name = v
                    elif k == "description" and v:
                        description = v
        return SkillSpec(
            name=name,
            description=description or "(Tanpa deskripsi)",
            body=body,
            path=path,
            builtin=False,
        )

    @staticmethod
    def _render_skill_md(name: str, description: str, body: str) -> str:
        safe_desc = description.replace("\n", " ").strip()
        return (
            "---\n"
            f"name: {name}\n"
            f"description: {safe_desc}\n"
            "---\n\n"
            f"{body.strip()}\n"
        )

    def create(self, name: str, description: str, body: str, *, overwrite: bool = False) -> SkillSpec:
        slug = _validate_slug(name)
        if slug in _BUILTIN_SKILL_MAP:
            raise ValidationError(f"Skill bawaan '{slug}' tidak dapat diubah atau ditimpa.")
        desc = _validate_text(description, "Deskripsi skill", MAX_SKILL_DESC_CHARS)
        content = _validate_text(body, "Isi skill", MAX_SKILL_BODY_CHARS)
        target = self._skill_file(slug)
        if target.exists() and not overwrite:
            raise ValidationError(f"Skill '{slug}' sudah ada.")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = self._render_skill_md(slug, desc, content).encode("utf-8")
        tmp = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(tmp, flags, 0o600)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return SkillSpec(name=slug, description=desc, body=content, path=target, builtin=False)

    def list_skills(self) -> tuple[SkillSpec, ...]:
        items: list[SkillSpec] = []
        if self.skills_dir.is_dir():
            for entry in sorted(self.skills_dir.iterdir()):
                if not entry.is_dir():
                    continue
                if entry.name in _BUILTIN_SKILL_MAP:
                    continue
                skill_md = entry / "SKILL.md"
                if not skill_md.is_file():
                    continue
                try:
                    raw = skill_md.read_text(encoding="utf-8")
                    items.append(self._parse_skill_md(raw, entry.name, skill_md))
                except Exception:
                    continue
        if self.include_builtins:
            items.extend(_BUILTIN_SKILL_MAP.values())
        return tuple(items)

    def get(self, name: str) -> SkillSpec:
        slug = _validate_slug(name)
        if self.include_builtins and slug in _BUILTIN_SKILL_MAP:
            return _BUILTIN_SKILL_MAP[slug]
        target = self._skill_file(slug)
        if not target.is_file():
            raise ValidationError(f"Skill '{name}' tidak ditemukan.")
        raw = target.read_text(encoding="utf-8")
        return self._parse_skill_md(raw, target.parent.name, target)

    @staticmethod
    def _builtin_map() -> dict[str, tuple[str, str]]:
        raw = globals().get("BUILTIN_SKILLS", ())
        mapping: dict[str, tuple[str, str]] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict):
                    mapping[str(k)] = (str(v.get("description", "")), str(v.get("body", "")))
                elif isinstance(v, (tuple, list)) and len(v) >= 2:
                    mapping[str(k)] = (str(v[0]), str(v[1]))
        elif isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, dict) and item.get("name"):
                    mapping[str(item["name"])] = (
                        str(item.get("description", "")),
                        str(item.get("body", "")),
                    )
                elif isinstance(item, (tuple, list)) and len(item) >= 3:
                    mapping[str(item[0])] = (str(item[1]), str(item[2]))
        return mapping

    def is_builtin(self, name: str) -> bool:
        try:
            slug = _validate_slug(name)
        except ValidationError:
            return False
        return slug in self._builtin_map()

    def reset_builtin(self, name: str) -> SkillSpec:
        slug = _validate_slug(name)
        builtins = self._builtin_map()
        if slug not in builtins:
            raise ValidationError(f"Skill '{slug}' bukan skill bawaan.")
        desc, body = builtins[slug]
        return self.create(slug, desc, body, overwrite=True)

    def delete(self, name: str) -> bool:
        slug = _validate_slug(name)
        if self.is_builtin(slug):
            raise ValidationError(
                f"Skill bawaan '{slug}' tidak dapat dihapus; gunakan Reset untuk mengembalikan ke default."
            )
        slug = _validate_slug(name)
        if slug in _BUILTIN_SKILL_MAP:
            raise ValidationError(f"Skill bawaan '{slug}' tidak dapat dihapus.")
        target = self._skill_file(slug)
        if not target.is_file():
            raise ValidationError(f"Skill '{name}' tidak ditemukan.")
        target.unlink()
        try:
            target.parent.rmdir()
        except OSError:
            pass
        return True

    def propose(self, name: str, description: str, body: str) -> SkillCandidate:
        slug = _validate_slug(name)
        if slug in _BUILTIN_SKILL_MAP:
            raise ValidationError(f"Skill bawaan '{slug}' tidak dapat diubah atau diusulkan ulang.")
        desc = _validate_text(description, "Deskripsi skill", MAX_SKILL_DESC_CHARS)
        content = _validate_text(body, "Isi skill", MAX_SKILL_BODY_CHARS)
        cid = f"skc_{uuid4().hex[:12]}"
        candidate = SkillCandidate(
            candidate_id=cid,
            name=slug,
            description=desc,
            body=content,
        )
        self._pending[cid] = candidate
        return candidate

    def pending(self) -> tuple[SkillCandidate, ...]:
        return tuple(self._pending.values())

    def approve(self, candidate_id: str) -> SkillSpec:
        cand = self._pending.get(candidate_id)
        if cand is None:
            raise ValidationError("Kandidat skill tidak ditemukan.")
        spec = self.create(cand.name, cand.description, cand.body, overwrite=True)
        self._pending.pop(candidate_id, None)
        return spec

    def reject(self, candidate_id: str) -> bool:
        if candidate_id not in self._pending:
            raise ValidationError("Kandidat skill tidak ditemukan.")
        self._pending.pop(candidate_id, None)
        return True

    def format_catalog(self) -> str:
        skills = self.list_skills()
        if not skills:
            return ""
        lines = [
            "[CYHOEDDUSS AVAILABLE SKILLS]",
            "Gunakan tool 'skill_view' dengan nama skill untuk memuat instruksi lengkap bila relevan:",
        ]
        for s in skills:
            lines.append(f"- {s.name}: {s.description}")
        return "\n".join(lines)

    def format_active_instruction(self, name: str) -> str:
        spec = self.get(name)
        return f"[CYHOEDDUSS ACTIVE SKILL: {spec.name}]\n{spec.body}"
