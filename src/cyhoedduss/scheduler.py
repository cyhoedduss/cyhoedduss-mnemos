"""Lightweight Termux-friendly scheduled job manager with optional Telegram delivery."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import re
from typing import Any, Awaitable, Callable
from uuid import uuid4

from .errors import ValidationError


_DAILY_RE = re.compile(r"^daily@(\d{2}):(\d{2})$")
_EVERY_RE = re.compile(r"^every:(\d+)([mh])$")
_ONCE_RE = re.compile(r"^once@(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})$")


def parse_schedule_spec(spec: str, *, now: datetime | None = None) -> tuple[str, datetime]:
    """Validate schedule string and compute the next run datetime."""
    if not isinstance(spec, str) or not spec.strip():
        raise ValidationError("Jadwal tidak boleh kosong.")
    cleaned = spec.strip().lower()
    ref = (now or datetime.now().astimezone())

    m_daily = _DAILY_RE.fullmatch(cleaned)
    if m_daily:
        hour, minute = int(m_daily.group(1)), int(m_daily.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValidationError("Jam daily@HH:MM tidak valid.")
        target = ref.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= ref:
            target += timedelta(days=1)
        return cleaned, target

    m_every = _EVERY_RE.fullmatch(cleaned)
    if m_every:
        amount, unit = int(m_every.group(1)), m_every.group(2)
        minutes = amount if unit == "m" else amount * 60
        if minutes < 5 or minutes > 60 * 24 * 30:
            raise ValidationError("Interval every:<N>m/h harus antara 5 menit sampai 30 hari.")
        return cleaned, ref + timedelta(minutes=minutes)

    m_once = _ONCE_RE.fullmatch(cleaned)
    if m_once:
        date_part, hour, minute = m_once.group(1), int(m_once.group(2)), int(m_once.group(3))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValidationError("Jam once@YYYY-MM-DD HH:MM tidak valid.")
        try:
            year, month, day = (int(x) for x in date_part.split("-"))
            target = ref.replace(year=year, month=month, day=day, hour=hour, minute=minute, second=0, microsecond=0)
        except ValueError as exc:
            raise ValidationError("Tanggal once@YYYY-MM-DD HH:MM tidak valid.") from exc
        if target <= ref:
            raise ValidationError("Waktu once@ sudah lewat.")
        return f"once@{date_part} {hour:02d}:{minute:02d}", target

    raise ValidationError(
        "Format jadwal tidak dikenal. Gunakan daily@HH:MM, every:30m, every:2h, atau once@YYYY-MM-DD HH:MM."
    )


def compute_next_after_run(spec: str, *, now: datetime | None = None) -> tuple[bool, str | None]:
    """Return (still_enabled, next_run_iso) after a job executes."""
    ref = (now or datetime.now().astimezone())
    if spec.startswith("once@"):
        return False, None
    _, nxt = parse_schedule_spec(spec, now=ref)
    return True, nxt.isoformat(timespec="seconds")


@dataclass
class ScheduledJob:
    job_id: str
    name: str
    schedule: str
    prompt: str
    enabled: bool = True
    deliver: str = "telegram"
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_status: str = "pending"


class ScheduleManager:
    """Persists and executes scheduled agent tasks."""

    def __init__(self, path: Path | str):
        self.path = Path(path)

    def _load_raw(self) -> list[ScheduledJob]:
        if not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            data = None
        if not isinstance(data, list):
            backup = self.path.with_name(f"{self.path.name}.{uuid4().hex[:6]}.bak")
            os.replace(self.path, backup)
            raise ValidationError(f"File jadwal rusak, dipindahkan ke {backup.name}.")
        jobs: list[ScheduledJob] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            try:
                jobs.append(ScheduledJob(**item))
            except TypeError:
                continue
        return jobs

    def _save_raw(self, jobs: list[ScheduledJob]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps([asdict(j) for j in jobs], ensure_ascii=False, indent=2).encode("utf-8")
        tmp = self.path.with_name(f".{self.path.name}.{uuid4().hex[:8]}.tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(tmp, flags, 0o600)
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, self.path)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def list_jobs(self) -> tuple[ScheduledJob, ...]:
        return tuple(self._load_raw())

    def add_job(
        self,
        name: str,
        schedule: str,
        prompt: str,
        *,
        deliver: str = "telegram",
        now: datetime | None = None,
    ) -> ScheduledJob:
        clean_name = (name or "").strip()
        clean_prompt = (prompt or "").strip()
        if not clean_name or len(clean_name) > 80:
            raise ValidationError("Nama jadwal harus 1-80 karakter.")
        if not clean_prompt or len(clean_prompt) > 2000:
            raise ValidationError("Prompt jadwal harus 1-2000 karakter.")
        if deliver not in ("telegram", "local"):
            raise ValidationError("Target pengiriman harus 'telegram' atau 'local'.")
        norm_spec, next_dt = parse_schedule_spec(schedule, now=now)
        jobs = self._load_raw()
        job = ScheduledJob(
            job_id=f"job_{uuid4().hex[:8]}",
            name=clean_name,
            schedule=norm_spec,
            prompt=clean_prompt,
            enabled=True,
            deliver=deliver,
            next_run_at=next_dt.isoformat(timespec="seconds"),
        )
        jobs.append(job)
        self._save_raw(jobs)
        return job

    def get_job(self, job_id: str) -> ScheduledJob:
        for j in self._load_raw():
            if j.job_id == job_id:
                return j
        raise ValidationError("Jadwal tidak ditemukan.")

    def set_enabled(self, job_id: str, enabled: bool) -> ScheduledJob:
        jobs = self._load_raw()
        for j in jobs:
            if j.job_id == job_id:
                j.enabled = bool(enabled)
                if enabled and not j.next_run_at:
                    _, nxt = parse_schedule_spec(j.schedule)
                    j.next_run_at = nxt.isoformat(timespec="seconds")
                self._save_raw(jobs)
                return j
        raise ValidationError("Jadwal tidak ditemukan.")

    def delete_job(self, job_id: str) -> bool:
        jobs = self._load_raw()
        kept = [j for j in jobs if j.job_id != job_id]
        if len(kept) == len(jobs):
            raise ValidationError("Jadwal tidak ditemukan.")
        self._save_raw(kept)
        return True

    def due_jobs(self, *, now: datetime | None = None) -> tuple[ScheduledJob, ...]:
        ref = now or datetime.now().astimezone()
        due: list[ScheduledJob] = []
        for j in self._load_raw():
            if not j.enabled or not j.next_run_at:
                continue
            try:
                nxt = datetime.fromisoformat(j.next_run_at)
                if nxt.tzinfo is None:
                    nxt = nxt.replace(tzinfo=ref.tzinfo)
                if nxt <= ref:
                    due.append(j)
            except ValueError:
                continue
        return tuple(due)

    def _finish_job(self, job_id: str, status: str, ref: datetime) -> None:
        # Muat ulang agar perubahan selama job berjalan tidak tertimpa.
        jobs = self._load_raw()
        current = next((j for j in jobs if j.job_id == job_id), None)
        if current is None:
            return
        still_on, nxt_iso = compute_next_after_run(current.schedule, now=ref)
        current.last_status = status
        current.last_run_at = ref.isoformat(timespec="seconds")
        current.enabled = current.enabled and still_on
        current.next_run_at = nxt_iso
        self._save_raw(jobs)

    async def execute_job(
        self,
        job_id: str,
        *,
        run_prompt_fn: Callable[[str], Awaitable[str]],
        deliver_telegram_fn: Callable[[str], Awaitable[Any]] | None = None,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        ref = now or datetime.now().astimezone()
        jobs = self._load_raw()
        target = next((j for j in jobs if j.job_id == job_id), None)
        if target is None:
            raise ValidationError("Jadwal tidak ditemukan.")

        delivered = "local"
        try:
            result_text = await run_prompt_fn(target.prompt)
            if target.deliver == "telegram" and deliver_telegram_fn is not None:
                await deliver_telegram_fn(f"[{target.name}]\n\n{result_text}")
                delivered = "telegram"
            target.last_status = f"ok ({delivered})"
        except Exception as exc:
            self._finish_job(job_id, f"error: {exc}", ref)
            raise

        self._finish_job(job_id, target.last_status, ref)
        return {
            "job_id": target.job_id,
            "name": target.name,
            "delivered": delivered,
            "output": result_text,
        }
