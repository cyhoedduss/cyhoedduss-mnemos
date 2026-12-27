"""Tests for v3.6.0 Step 4: deferred scheduled jobs queue when Vault is locked."""

from __future__ import annotations

from datetime import datetime, timedelta

from cyhoedduss.app import NexusApplication
from cyhoedduss.scheduler import ScheduleManager


def test_defer_job_is_persistent_and_idempotent(tmp_path):
    store_path = tmp_path / "jobs.json"
    mgr = ScheduleManager(store_path)
    now = datetime.now().astimezone()
    spec = f"once@{(now + timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M')}"
    job = mgr.add_job("Cek Berita", spec, "Rangkum berita pagi", now=now)

    assert mgr.defer_job(job.job_id, reason="vault_locked", now=now) is True
    assert mgr.defer_job(job.job_id, reason="vault_locked", now=now) is False

    reloaded = ScheduleManager(store_path)
    deferred = reloaded.deferred_jobs()
    assert len(deferred) == 1
    assert deferred[0].job_id == job.job_id
    assert deferred[0].last_status == ScheduleManager.DEFERRED_STATUS

    assert reloaded.clear_deferred(job.job_id) is True
    assert reloaded.deferred_jobs() == ()
    assert reloaded.get_job(job.job_id).enabled is True


def test_offer_deferred_schedules_respects_user_choice(tmp_path):
    store_path = tmp_path / "jobs.json"
    mgr = ScheduleManager(store_path)
    now = datetime.now().astimezone()
    spec = f"once@{(now + timedelta(minutes=10)).strftime('%Y-%m-%d %H:%M')}"
    job = mgr.add_job("Pengingat Pagi", spec, "Minum air", deliver="local", now=now)
    mgr.defer_job(job.job_id, reason="vault_locked", now=now)

    class _Vault:
        is_unlocked = True

    def _make_app(reply):
        app = object.__new__(NexusApplication)
        app.schedule_manager = mgr
        app.vault = _Vault()
        app.interactive_terminal = True
        app.outputs = []
        app.output = app.outputs.append
        app.input_fn = lambda _prompt: reply

        async def _run_prompt(prompt):
            return f"OK: {prompt}"

        app._run_scheduled_prompt = _run_prompt
        return app

    app_no = _make_app("2")
    assert app_no._offer_deferred_schedules() == []
    assert len(mgr.deferred_jobs()) == 1

    app_yes = _make_app("1")
    ran = app_yes._offer_deferred_schedules()
    assert len(ran) == 1
    assert ran[0]["name"] == "Pengingat Pagi"
    assert mgr.deferred_jobs() == ()
