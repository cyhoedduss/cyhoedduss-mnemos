"""Deterministic 0-token natural-language quick actions -> proposal card (v3.6.0)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import re

from .errors import ValidationError
from .scheduler import parse_schedule_spec

MAX_QUICK_ACTION_LEN = 120

_BLOCKED_SECURITY_RE = re.compile(
    r"\b("
    r"passphrase|password|kata\s+sandi|sandi|api\s*key|apikey|token|secret|"
    r"kredensial|credential|vault|brankas|cyenc|pin|kunci\s+rahasia"
    r")\b",
    re.IGNORECASE,
)

_READONLY_RULES: tuple[tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(r"^(?:lihat|daftar|cek|tampilkan|info)\s+izin$|^izin\s+(?:aktif|saya)$", re.I), "/izin list", "Lihat izin aktif"),
    (re.compile(r"^(?:audit|log)\s+izin$", re.I), "/izin audit", "Lihat audit izin"),
    (re.compile(r"^(?:mode\s+keamanan|status\s+keamanan|cek\s+mode(?:\s+keamanan)?)$", re.I), "/safety status", "Cek mode keamanan"),
    (re.compile(r"^(?:status\s+python|cek\s+python|python\s+status)$", re.I), "/python status", "Cek status Python"),
    (re.compile(r"^(?:status\s+sistem|cek\s+status|info\s+status)$", re.I), "/status", "Cek status sistem"),
    (re.compile(r"^(?:history\s+list|daftar\s+riwayat|lihat\s+riwayat|riwayat\s+chat|cek\s+riwayat)$", re.I), "/history list", "Lihat daftar riwayat"),
    (re.compile(r"^(?:daftar\s+storage|lihat\s+storage|isi\s+storage|list\s+storage)$", re.I), "/storage list", "Lihat isi storage"),
    (re.compile(r"^(?:status\s+(?:akses\s+)?storage|izin\s+storage|storage\s+access\s+status)$", re.I), "/storage access status", "Cek izin storage"),
    (re.compile(r"^(?:daftar\s+jadwal|lihat\s+jadwal|cek\s+jadwal|jadwal\s+saya|list\s+jadwal)$", re.I), "/schedule list", "Lihat daftar jadwal"),
    (re.compile(r"^(?:status\s+undo|cek\s+undo|info\s+undo)$", re.I), "/undo status", "Cek perubahan terakhir"),
    (re.compile(r"^(?:bantuan|help|daftar\s+perintah|lihat\s+perintah)$", re.I), "/help", "Lihat daftar perintah"),
    (re.compile(r"^(?:status\s+agent|cek\s+agent|agent\s+status)$", re.I), "/agent status", "Cek status Agent"),
    (re.compile(r"^(?:daftar\s+proot|list\s+proot|lihat\s+proot|job\s+proot)$", re.I), "/proot list", "Lihat workspace proot"),
    (re.compile(r"^(?:daftar\s+model|lihat\s+model|list\s+model)$", re.I), "/models", "Lihat daftar model"),
    (re.compile(r"^(?:daftar\s+skill|lihat\s+skill|list\s+skill)$", re.I), "/skills", "Lihat daftar skill"),
)

_CONFIRM_RULES: tuple[tuple[re.Pattern[str], str, str, str], ...] = (
    (re.compile(r"^(?:aktifkan|nyalakan|enable|turn\s+on)\s+python$|^python\s+(?:on|aktif)$", re.I), "/python on", "Aktifkan Python (proot)", "Eksekusi skrip Python tetap wajib konfirmasi per skrip."),
    (re.compile(r"^(?:matikan|nonaktifkan|disable|turn\s+off)\s+python$|^python\s+(?:off|mati)$", re.I), "/python off", "Matikan Python (proot)", "Eksekusi skrip Python akan dinonaktifkan."),
    (re.compile(r"^(?:aktifkan|nyalakan|buka|izinkan)\s+(?:akses\s+)?storage$|^storage\s+(?:access\s+)?on$", re.I), "/storage access on", "Aktifkan akses Storage", "Agent akan bisa membaca/menulis folder storage."),
    (re.compile(r"^(?:matikan|nonaktifkan|tutup|cabut)\s+(?:akses\s+)?storage$|^storage\s+(?:access\s+)?off$", re.I), "/storage access off", "Matikan akses Storage", "Akses storage oleh Agent akan dimatikan."),
    (re.compile(r"^(?:aktifkan|pakai|ganti(?:\s+ke)?|pindah(?:\s+ke)?|mode)\s+(?:mode\s+)?seimbang$|^safety\s+balanced$", re.I), "/safety seimbang", "Pindah ke Mode Seimbang", "Aksi REVERSIBLE otomatis dengan jaring pengaman /undo."),
    (re.compile(r"^(?:aktifkan|pakai|ganti(?:\s+ke)?|pindah(?:\s+ke)?|mode)\s+(?:mode\s+)?aman$|^safety\s+safe$", re.I), "/safety aman", "Pindah ke Mode Aman", "Aksi REVERSIBLE tetap meminta konfirmasi sekali."),
    (re.compile(r"^(?:batalkan\s+perubahan(?:\s+terakhir)?|undo(?:\s+terakhir)?)$", re.I), "/undo", "Batalkan perubahan terakhir", "Mengembalikan aksi storage REVERSIBLE terakhir."),
    (re.compile(r"^(?:aktifkan|nyalakan|enable|turn\s+on)\s+agent$|^agent\s+(?:on|aktif)$", re.I), "/agent on", "Aktifkan mode Agent", "Agent dapat memakai tool sesuai kebijakan izin."),
    (re.compile(r"^(?:matikan|nonaktifkan|disable|turn\s+off)\s+agent$|^agent\s+(?:off|mati)$", re.I), "/agent off", "Matikan mode Agent", "Percakapan kembali ke mode chat biasa."),
    (re.compile(r"^(?:perbarui\s+sidik(?:\s+rootfs)?|proot\s+rebaseline)$", re.I), "/proot rebaseline", "Perbarui sidik rootfs", "Menyimpan baseline ctime rootfs Debian terbaru."),
    (re.compile(r"^(?:sesi\s+baru|chat\s+baru|mulai\s+(?:sesi\s+)?baru|new\s+session)$", re.I), "/new", "Mulai sesi baru", "Konteks percakapan dan taint sesi akan di-reset."),
)

_REVOKE_RE = re.compile(r"^(?:cabut|hapus)\s+izin\s+([a-z0-9_-]+)(?:\s+([a-z0-9_-]+))?$", re.IGNORECASE)
_DAILY_TIME_RE = re.compile(r"^(?:ingatkan(?:\s+saya)?|jadwalkan)\s+(?:tiap|setiap)\s+(?:hari\s+)?jam\s+(\d{1,2})(?:[:.](\d{2}))?(?:\s+(?:untuk|soal|tentang)?\s*(.+))?$", re.IGNORECASE)
_TOMORROW_TIME_RE = re.compile(r"^(?:ingatkan(?:\s+saya)?|jadwalkan)\s+besok\s+jam\s+(\d{1,2})(?:[:.](\d{2}))?(?:\s+(?:untuk|soal|tentang)?\s*(.+))?$", re.IGNORECASE)
_EVERY_INTERVAL_RE = re.compile(r"^(?:ingatkan(?:\s+saya)?|jadwalkan)\s+(?:tiap|setiap)\s+(\d{1,3})\s*(menit|mnt|m|jam|j|h)(?:\s+(?:untuk|soal|tentang)?\s*(.+))?$", re.IGNORECASE)
_IN_INTERVAL_RE = re.compile(r"^(?:ingatkan(?:\s+saya)?|jadwalkan)\s+(\d{1,3})\s*(menit|mnt|m|jam|j|h)\s+lagi(?:\s+(?:untuk|soal|tentang)?\s*(.+))?$", re.IGNORECASE)


@dataclass(frozen=True)
class ProposedAction:
    kind: str
    command: str
    title: str
    detail: str
    needs_confirm: bool
    schedule_spec: str | None = None
    schedule_prompt: str | None = None

    def preview_text(self) -> str:
        return f"{self.title} — {self.detail}" if self.detail else self.title


def _clean_prompt_tail(raw: str | None) -> str:
    text = str(raw or "").strip(" .,:;-")
    return text if text else "Pengingat sesuai jadwal"


def _parse_schedule_proposal(text: str, *, now: datetime | None = None) -> ProposedAction | None:
    ref = now or datetime.now().astimezone()

    m = _DAILY_TIME_RE.fullmatch(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        prompt = _clean_prompt_tail(m.group(3))
        try:
            norm_spec, next_run = parse_schedule_spec(f"daily@{hour:02d}:{minute:02d}", now=ref)
        except ValidationError:
            return None
        title = prompt[:48]
        return ProposedAction("schedule_add", f"/schedule add {title}|{norm_spec}|{prompt}", f"Buat jadwal harian ({norm_spec})", f"\"{prompt}\" (berikutnya {next_run.strftime('%Y-%m-%d %H:%M')})", True, norm_spec, prompt)

    m = _TOMORROW_TIME_RE.fullmatch(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        prompt = _clean_prompt_tail(m.group(3))
        tomorrow = (ref + timedelta(days=1)).strftime("%Y-%m-%d")
        try:
            norm_spec, next_run = parse_schedule_spec(f"once@{tomorrow} {hour:02d}:{minute:02d}", now=ref)
        except ValidationError:
            return None
        title = prompt[:48]
        return ProposedAction("schedule_add", f"/schedule add {title}|{norm_spec}|{prompt}", f"Buat pengingat sekali ({norm_spec})", f"\"{prompt}\" (pada {next_run.strftime('%Y-%m-%d %H:%M')})", True, norm_spec, prompt)

    m = _EVERY_INTERVAL_RE.fullmatch(text)
    if m:
        amount = int(m.group(1))
        unit = "h" if m.group(2).lower().startswith(("jam", "j", "h")) else "m"
        prompt = _clean_prompt_tail(m.group(3))
        try:
            norm_spec, next_run = parse_schedule_spec(f"every:{amount}{unit}", now=ref)
        except ValidationError:
            return None
        title = prompt[:48]
        return ProposedAction("schedule_add", f"/schedule add {title}|{norm_spec}|{prompt}", f"Buat jadwal berulang ({norm_spec})", f"\"{prompt}\" (berikutnya {next_run.strftime('%Y-%m-%d %H:%M')})", True, norm_spec, prompt)

    m = _IN_INTERVAL_RE.fullmatch(text)
    if m:
        amount = int(m.group(1))
        delta = timedelta(hours=amount) if m.group(2).lower().startswith(("jam", "j", "h")) else timedelta(minutes=amount)
        target = ref + delta
        prompt = _clean_prompt_tail(m.group(3))
        try:
            norm_spec, next_run = parse_schedule_spec(f"once@{target.strftime('%Y-%m-%d %H:%M')}", now=ref)
        except ValidationError:
            return None
        title = prompt[:48]
        return ProposedAction("schedule_add", f"/schedule add {title}|{norm_spec}|{prompt}", f"Buat pengingat ({norm_spec})", f"\"{prompt}\" (pada {next_run.strftime('%Y-%m-%d %H:%M')})", True, norm_spec, prompt)

    return None


def detect_quick_action(raw_text: str, *, now: datetime | None = None) -> ProposedAction | None:
    text = str(raw_text or "").strip()
    if not text or text.startswith("/") or len(text) > MAX_QUICK_ACTION_LEN:
        return None
    if "\n" in text or text.endswith("?"):
        return None
    if _BLOCKED_SECURITY_RE.search(text):
        return None
    compact = re.sub(r"\s+", " ", text).strip(" .!")
    if not compact:
        return None
    for pattern, command, title in _READONLY_RULES:
        if pattern.fullmatch(compact):
            return ProposedAction("readonly", command, title, "", False)
    for pattern, command, title, detail in _CONFIRM_RULES:
        if pattern.fullmatch(compact):
            return ProposedAction("setting", command, title, detail, True)
    m_rev = _REVOKE_RE.fullmatch(compact)
    if m_rev:
        prov = m_rev.group(1).lower()
        perm = (m_rev.group(2) or "").lower()
        cmd = f"/izin cabut {prov} {perm}".strip()
        target_lbl = f"{prov} ({perm})" if perm else f"semua izin {prov}"
        return ProposedAction("permission_revoke", cmd, f"Cabut izin {target_lbl}", "Perubahan izin akan langsung diterapkan dan dicatat di audit log.", True)
    return _parse_schedule_proposal(compact, now=now)
