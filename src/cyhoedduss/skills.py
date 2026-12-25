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
MAX_TOTAL_SKILLS = 25


BUILTIN_SKILLS: tuple[tuple[str, str, str], ...] = (
    (
        "riset-web-terverifikasi",
        "Mencari informasi terkini dan memverifikasi fakta dari sumber utama. Gunakan saat user menanyakan berita, harga, jadwal, versi rilis, atau klaim terbaru.",
        (
            "1. Panggil 'get_current_time' jika pertanyaan sensitif waktu atau tanggal.\n"
            "2. Gunakan 'web_search' dengan kueri spesifik, lalu buka halaman primer memakai 'read_url' sebelum mengutip angka, tanggal, atau spesifikasi.\n"
            "3. Sebutkan sumber dan tandai tegas bagian yang belum terverifikasi."
        ),
    ),
    (
        "cari-konteks-lama",
        "Menelusuri memori, riwayat obrolan, dan file storage lokal. Gunakan saat user merujuk keputusan, proyek, preferensi, atau percakapan sebelumnya.",
        (
            "1. Panggil 'memory_search' dan 'history_search' sebelum menebak atau bertanya ulang ke user.\n"
            "2. Tambahkan 'search_storage' bila informasi mungkin tersimpan di dokumen cyhoedduss-storage.\n"
            "3. Jawab hanya dari hasil yang ditemukan; akui jujur jika tidak ada kecocokan."
        ),
    ),
    (
        "otomasi-skrip-python",
        "Menulis dan menjalankan skrip Python di cyhoedduss-storage untuk olah data, konversi file, parsing log, hitungan presisi, atau uji skrip. Gunakan saat tugas butuh pemrosesan pasti, otomasi teks/file, atau eksekusi kode Python.",
        (
            "1. Simpan skrip ringkas dan aman di cyhoedduss-storage memakai 'write_storage_file' bila file .py belum ada (hindari hitung/parsing data besar secara manual di teks).\n"
            "2. Panggil 'run_storage_python' dengan 'script_path' yang jelas dan 'timeout_sec' seperlunya.\n"
            "3. Bila muncul status menunggu konfirmasi, jelaskan singkat tujuan skrip, tampilkan cuplikannya, dan minta user mengetik 'ya' — atau arahkan '/storage access on' jika akses belum aktif."
        ),
    ),
    (
        "debug-dan-audit-kode",
        "Menemukan akar masalah bug, edge case, dan risiko keamanan kode. Gunakan saat kode error, gagal tes, berperilaku aneh, atau diminta review kode.",
        (
            "1. Baca kode terkait ('read_workspace_file' atau 'read_storage_file') sebelum mengusulkan perbaikan.\n"
            "2. Pisahkan gejala dari akar masalah; cek validasi input, path traversal, dan potensi regresi.\n"
            "3. Berikan perbaikan paling minimal dan verifikasi ulang lewat 'run_storage_python' bila memungkinkan."
        ),
    ),
    (
        "edit-bedah-file",
        "Mengubah bagian tertentu pada file yang sudah ada tanpa menulis ulang seluruh isi. Gunakan saat user meminta revisi kecil, ganti baris, atau tambah fungsi pada file storage.",
        (
            "1. Baca konteks target dulu dengan 'read_storage_file'.\n"
            "2. Gunakan 'edit_storage_file' hanya pada bagian yang diminta; biarkan bagian lain tetap utuh.\n"
            "3. Hindari 'write_storage_file' penuh kecuali membuat file baru atau rombak total yang diminta user."
        ),
    ),
    (
        "olah-dokumen-storage",
        "Membaca, mengekstrak inti, dan menulis laporan terstruktur di cyhoedduss-storage. Gunakan saat user meminta ringkasan, catatan, atau pembuatan dokumen baru di storage.",
        (
            "1. Pastikan nama file dengan 'list_storage_files' jika belum pasti, lalu baca lewat 'read_storage_file'.\n"
            "2. Ekstrak fakta utama, angka, tanggal, dan tindak lanjut tanpa mengarang isi.\n"
            "3. Bila diminta menyimpan hasil, tulis rapi dengan 'write_storage_file' tanpa menimpa file lain."
        ),
    ),
    (
        "rapikan-struktur-storage",
        "Mengaudit, mengelompokkan, memindahkan, menyalin, atau membuang file di cyhoedduss-storage. Gunakan saat user ingin merapikan folder, ganti nama, atau hapus file.",
        (
            "1. Audit isi direktori memakai 'list_storage_files' sebelum mengubah apa pun.\n"
            "2. Untuk perubahan massal atau penghapusan ('trash_storage_file'), sajikan daftar target dan minta konfirmasi user dulu.\n"
            "3. Eksekusi rapi memakai 'create_storage_dir', 'move_storage_file', atau 'copy_storage_file' lalu laporkan hasilnya."
        ),
    ),
    (
        "verifikasi-sebelum-selesai",
        "Memastikan hasil kerja terbukti lewat pengecekan ulang nyata. Gunakan sebelum menyatakan kode, edit file, hitungan, atau tugas teknis selesai.",
        (
            "1. Periksa ulang output nyata setelah mengubah file atau menjalankan skrip (baca ulang file target atau jalankan tes).\n"
            "2. Pastikan setiap poin permintaan user sudah terpenuhi tanpa terlewat.\n"
            "3. Jangan pernah mengklaim 'sudah berhasil' atau 'sudah diperbaiki' jika belum ada bukti tool terbaru."
        ),
    ),
    (
        "klarifikasi-sebelum-eksekusi",
        "Mengidentifikasi asumsi penting dan menanyakan klarifikasi singkat sebelum tugas ambigu atau berisiko. Gunakan saat perintah besar kurang detail atau punya beberapa tafsir.",
        (
            "1. Hentikan eksekusi yang sulit dibatalkan jika target, parameter, atau kriteria utama belum jelas.\n"
            "2. Ajukan 1–3 pertanyaan paling menentukan dalam bentuk pilihan singkat yang mudah dijawab.\n"
            "3. Jika risiko rendah, sebutkan asumsi kerja secara eksplisit lalu kerjakan langkah pertama yang aman."
        ),
    ),
    (
        "rencana-eksekusi-bertahap",
        "Memecah tugas panjang menjadi checklist terurut dan memantau progresnya. Gunakan saat permintaan memiliki 3+ langkah kerja atau melibatkan banyak file.",
        (
            "1. Susun daftar langkah konkret dan berurutan dengan 'manage_todo' (aksi 'set').\n"
            "2. Kerjakan satu per satu dan perbarui status ('in_progress' -> 'done') tiap langkah selesai.\n"
            "3. Akhiri dengan ringkasan hasil aktual serta langkah tersisa bila ada kendala."
        ),
    ),
    (
        "bandingkan-opsi-paralel",
        "Meneliti dan membandingkan dua atau lebih pilihan secara objektif dengan riset paralel. Gunakan saat user meminta rekomendasi, perbandingan, atau keputusan antar-opsi.",
        (
            "1. Bila ada 2+ opsi independen yang butuh riset, jalankan secara paralel memakai 'delegate_tasks' (atau 'web_search' terpisah).\n"
            "2. Bandingkan lewat kriteria yang sama dalam tabel ringkas (maksimal 5 kolom).\n"
            "3. Tutup dengan satu rekomendasi tegas dan jelaskan syarat kapan pilihan itu berubah."
        ),
    ),
    (
        "diagnosa-sistem-lokal",
        "Memeriksa status perangkat Termux, resource, file workspace, dan log sebelum mendiagnosa masalah. Gunakan saat terjadi error aplikasi, lambat, kehabisan ruang, atau cek kondisi MNEMOS.",
        (
            "1. Panggil 'get_system_status' untuk melihat kondisi sistem terkini.\n"
            "2. Periksa file konfigurasi atau log terkait memakai 'list_workspace_files' dan 'read_workspace_file'.\n"
            "3. Bedakan fakta teramati dari dugaan penyebab, lalu sarankan langkah aman yang bisa dicek user."
        ),
    ),
)


_SIMILARITY_STOPWORDS = frozenset({
    "yang", "dan", "atau", "untuk", "dengan", "dari", "saat", "jika", "bila",
    "akan", "bisa", "tidak", "ada", "dalam", "pada", "oleh", "sebagai",
    "gunakan", "user", "pengguna", "skill", "memakai", "pakai", "lewat",
    "sebelum", "sesudah", "setelah", "harus", "agar", "juga", "hanya",
    "lebih", "paling", "tanpa", "lagi", "kita", "kami", "anda", "satu",
    "dua", "beberapa", "semua", "tiap", "setiap", "secara", "ketika",
    "minta", "diminta", "serta", "lalu", "sudah", "belum", "buat",
    "membuat", "cari", "mencari", "baca", "membaca", "tulis", "menulis",
    "cek", "periksa", "memeriksa", "ubah", "mengubah", "bahas", "menjadi",
    "the", "and", "for", "with", "from", "when", "use", "using", "into",
    "that", "this", "your", "file", "data",
    "baru", "lama", "versi", "alur", "langkah", "proses", "cara", "contoh",
    "hasil", "info", "umum", "khusus", "utama", "penting", "ringkas",
    "singkat", "lengkap", "detail", "tugas", "kerja",
})


def _meaningful_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in _SIMILARITY_STOPWORDS}


def _find_similar_skill(
    slug: str,
    desc: str,
    existing_skills: tuple["SkillSpec", ...],
) -> "SkillSpec | None":
    cand_name_toks = _meaningful_tokens(slug.replace("-", " "))
    cand_desc_toks = _meaningful_tokens(desc)
    cand_all = cand_name_toks | cand_desc_toks

    for spec in existing_skills:
        if not spec.builtin and spec.name == slug:
            continue
        ref_name_toks = _meaningful_tokens(spec.name.replace("-", " "))
        ref_desc_toks = _meaningful_tokens(spec.description)
        ref_all = ref_name_toks | ref_desc_toks

        if len(slug) >= 5 and len(spec.name) >= 5:
            if slug in spec.name or spec.name in slug:
                return spec

        if cand_name_toks and ref_name_toks:
            name_inter = len(cand_name_toks & ref_name_toks)
            name_union = len(cand_name_toks | ref_name_toks)
            if name_union and (name_inter / name_union) >= 0.50:
                return spec

        if cand_desc_toks and ref_desc_toks:
            d_inter = len(cand_desc_toks & ref_desc_toks)
            d_union = len(cand_desc_toks | ref_desc_toks)
            d_min = min(len(cand_desc_toks), len(ref_desc_toks))
            if (d_union and (d_inter / d_union) >= 0.45) or (d_min >= 3 and (d_inter / d_min) >= 0.65):
                return spec

        if cand_all and ref_all:
            a_inter = len(cand_all & ref_all)
            a_union = len(cand_all | ref_all)
            a_min = min(len(cand_all), len(ref_all))
            if a_min >= 4 and ((a_union and (a_inter / a_union) >= 0.40) or (a_inter / a_min) >= 0.55):
                return spec

    return None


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
        if not target.exists() and len(self.list_skills()) >= MAX_TOTAL_SKILLS:
            raise ValidationError(
                f"Batas maksimal skill tercapai ({MAX_TOTAL_SKILLS}/{MAX_TOTAL_SKILLS}). "
                "Hapus skill custom yang jarang dipakai dengan '/skill delete NAMA' terlebih dahulu."
            )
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
        similar = _find_similar_skill(slug, desc, self.list_skills())
        if similar is not None:
            if similar.builtin:
                raise ValidationError(
                    f"Usulan skill '{slug}' terlalu mirip dengan skill bawaan '{similar.name}'. "
                    "Gunakan skill tersebut lewat 'skill_view' agar katalog tetap ramping."
                )
            raise ValidationError(
                f"Usulan skill '{slug}' terlalu mirip dengan skill '{similar.name}'. "
                "Gunakan nama yang sama bila ingin memperbarui, atau buat alur yang benar-benar berbeda."
            )
        for pending_cand in self._pending.values():
            if pending_cand.name == slug:
                raise ValidationError(
                    f"Usulan skill '{slug}' sudah ada di antrean '/skill pending'."
                )
        pending_specs = tuple(
            SkillSpec(
                name=c.name,
                description=c.description,
                body=c.body,
                path=Path(f"<pending:{c.name}>"),
                builtin=False,
            )
            for c in self._pending.values()
        )
        similar_pending = _find_similar_skill(slug, desc, pending_specs)
        if similar_pending is not None:
            raise ValidationError(
                f"Usulan skill '{slug}' terlalu mirip dengan usulan tertunda '{similar_pending.name}' "
                "di '/skill pending'."
            )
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
