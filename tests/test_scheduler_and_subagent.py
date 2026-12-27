import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile

from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.agent_tools import build_readonly_agent_registry
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.config import ConfigManager
from cyhoedduss.core import CoreEngine
from cyhoedduss.errors import ValidationError
from cyhoedduss.models import ProviderRequest, ProviderResponse
from cyhoedduss.scheduler import ScheduleManager, parse_schedule_spec
from cyhoedduss.storage.database import SQLiteDatabase
from cyhoedduss.vault_session import VaultSessionManager


def test_schedule_manager_and_telegram_delivery(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_schedule_manager_and_telegram_delivery(Path(td))

    now = datetime(2026, 12, 14, 7, 0, tzinfo=timezone(timedelta(hours=7)))
    _, nxt_daily = parse_schedule_spec("daily@07:30", now=now)
    assert nxt_daily.hour == 7 and nxt_daily.minute == 30

    sm = ScheduleManager(tmp_path / "schedules.json")
    job = sm.add_job("ringkasan-pagi", "every:30m", "Cek berita Python", deliver="telegram", now=now)
    assert sm.due_jobs(now=now) == ()

    later = now + timedelta(minutes=31)
    assert len(sm.due_jobs(now=later)) == 1

    sent_tg = []

    async def fake_prompt(p):
        return f"Ringkasan untuk: {p}"

    async def fake_tg(text):
        sent_tg.append(text)

    res = asyncio.run(
        sm.execute_job(job.job_id, run_prompt_fn=fake_prompt, deliver_telegram_fn=fake_tg, now=later)
    )
    assert res["delivered"] == "telegram"
    assert len(sent_tg) == 1 and "Ringkasan untuk: Cek berita Python" in sent_tg[0]

    once_job = sm.add_job("sekali", "once@2026-12-14 07:10", "Tes sekali", deliver="local", now=now)
    asyncio.run(sm.execute_job(once_job.job_id, run_prompt_fn=fake_prompt, now=later))
    assert sm.get_job(once_job.job_id).enabled is False

    try:
        parse_schedule_spec("every:1m", now=now)
        assert False, "Interval < 5m seharusnya ditolak"
    except ValidationError:
        pass


def test_subagent_delegate_task_isolated_no_recursion(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_subagent_delegate_task_isolated_no_recursion(Path(td))

    (tmp_path / "catatan.txt").write_text("Versi aplikasi 2.5", encoding="utf-8")
    seen_child_prompts = []

    async def fake_send(req):
        if (req.system_instruction or "").startswith("Anda adalah subagent terisolasi"):
            seen_child_prompts.append(req.system_instruction or "")
            assert "delegate_task" not in (req.system_instruction or "")
            if "[TOOL_RESULT" not in req.message:
                return ProviderResponse(
                    provider="echo",
                    model=req.model,
                    content='{"tool_call": {"name": "read_workspace_file", "arguments": {"path": "catatan.txt"}}}',
                )
            assert "Versi aplikasi 2.5" in req.message
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content="Ringkasan subagent: versi 2.5.",
            )
        if "[TOOL_RESULT" not in req.message:
            return ProviderResponse(
                provider="echo",
                model=req.model,
                content='{"tool_call": {"name": "delegate_task", "arguments": {"task": "Baca catatan.txt"}}}',
            )
        assert "Ringkasan subagent: versi 2.5." in req.message
        return ProviderResponse(
            provider="echo",
            model=req.model,
            content="Laporan final: versi 2.5 terverifikasi.",
        )

    reg = build_readonly_agent_registry(
        selected_provider="echo",
        selected_model="m1",
        workspace_root=tmp_path,
        delegate_send_fn=fake_send,
    )
    assert reg.get("delegate_task") is not None
    runner = AgentLoopRunner(fake_send, reg, max_steps=4)
    res = asyncio.run(runner.run(ProviderRequest(message="Cek versi lewat subagent", model="m1")))
    assert res.content == "Laporan final: versi 2.5 terverifikasi."
    assert len(seen_child_prompts) >= 1


def test_schedule_commands_and_app_run(tmp_path=None):
    if tmp_path is None:
        with tempfile.TemporaryDirectory() as td:
            return test_schedule_commands_and_app_run(Path(td))

    cp = CommandProcessor()
    assert cp.parse("/schedule").args == ("list",)
    assert cp.parse("/schedule add pagi|daily@07:00|Cek status").args == (
        "add",
        "pagi|daily@07:00|Cek status",
    )
    assert cp.parse("/schedule run 1").args == ("run", "1")
    assert cp.parse("/schedule tick").args == ("tick",)

    class SchedAdapter:
        provider_id = "sched_ai"
        requires_credentials = False

        async def send(self, request):
            return ProviderResponse(
                provider="sched_ai",
                model=request.model,
                content="Laporan jadwal selesai.",
            )

    phrase = "correct horse battery staple"
    vault = VaultSessionManager(tmp_path / "vault.json")
    vault.initialize(phrase, phrase)
    engine = CoreEngine(vault_session_manager=vault)
    engine.register_provider(SchedAdapter())
    output = []
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=output.append,
        engine=engine,
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    app.handle_line("/provider select sched_ai")
    app.handle_line("/model select m1")
    app.handle_line("/schedule add pagi|daily@07:00|Cek status sistem")
    app.handle_line("/schedule list")
    assert any("pagi [AKTIF]" in line for line in output)

    output.clear()
    app.handle_line("/schedule run 1")
    assert any("Laporan jadwal selesai." in line for line in output)

    app.handle_line("/schedule pause 1")
    assert app.schedule_manager.list_jobs()[0].enabled is False
    app.handle_line("/schedule resume 1")
    assert app.schedule_manager.list_jobs()[0].enabled is True
    app.handle_line("/schedule delete 1")
    assert app.schedule_manager.list_jobs() == ()


def test_once_job_retries_and_preserves_output_on_delivery_failure(tmp_path):
    from cyhoedduss.scheduler import MAX_ONCE_RETRIES

    now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone(timedelta(hours=7)))
    sm = ScheduleManager(tmp_path / "schedules.json")
    job = sm.add_job("laporan", "once@2026-12-27 08:10", "Buat laporan", deliver="telegram", now=now)

    async def ok_prompt(_p):
        return "ISI LAPORAN AI"

    async def fail_tg(_t):
        raise RuntimeError("telegram timeout")

    t1 = now + timedelta(minutes=11)
    for attempt in range(1, MAX_ONCE_RETRIES + 1):
        try:
            asyncio.run(
                sm.execute_job(job.job_id, run_prompt_fn=ok_prompt, deliver_telegram_fn=fail_tg, now=t1)
            )
            assert False, "seharusnya gagal"
        except RuntimeError:
            pass
        cur = sm.get_job(job.job_id)
        assert cur.last_output == "ISI LAPORAN AI"
        assert cur.retry_count == attempt
        if attempt < MAX_ONCE_RETRIES:
            assert cur.enabled is True
            assert cur.next_run_at is not None
            assert f"retry {attempt}/{MAX_ONCE_RETRIES}" in cur.last_status
        else:
            assert cur.enabled is False
            assert cur.next_run_at is None
            assert "max retry" in cur.last_status


def test_resume_recalculates_past_next_run_at(tmp_path):
    now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone(timedelta(hours=7)))
    sm = ScheduleManager(tmp_path / "schedules.json")
    job = sm.add_job("harian", "daily@09:00", "Ringkas", deliver="local", now=now)
    sm.set_enabled(job.job_id, False, now=now)

    later = now + timedelta(days=2)
    resumed = sm.set_enabled(job.job_id, True, now=later)
    nxt = datetime.fromisoformat(resumed.next_run_at)
    assert nxt > later


def test_run_due_schedules_skips_when_vault_locked(tmp_path):
    vault = VaultSessionManager(tmp_path / "vault.json")
    phrase = "correct horse battery staple"
    vault.initialize(phrase, phrase)
    vault.lock()
    output = []
    app = NexusApplication(
        input_fn=lambda _: "",
        secret_fn=lambda _: "",
        output=output.append,
        engine=CoreEngine(vault_session_manager=vault),
        config=ConfigManager(tmp_path / "config.json"),
        vault=vault,
        database=SQLiteDatabase(tmp_path / "nexus.db"),
        color=False,
    )
    past_now = datetime.now().astimezone() - timedelta(minutes=20)
    job = app.schedule_manager.add_job(
        "pengingat",
        f"once@{(past_now + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M')}",
        "Halo",
        deliver="telegram",
        now=past_now,
    )
    res = app.run_due_schedules()
    assert res == []
    assert any("Vault masih terkunci" in line for line in output)
    cur = app.schedule_manager.get_job(job.job_id)
    assert cur.enabled is True
    assert cur.last_status == "deferred_vault_locked"


def test_manual_run_failure_keeps_future_once_schedule(tmp_path):
    now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone(timedelta(hours=7)))
    sm = ScheduleManager(tmp_path / "schedules.json")
    job = sm.add_job("besok", "once@2026-12-28 09:00", "Pengingat", deliver="local", now=now)
    orig_next = job.next_run_at

    async def boom(_p):
        raise RuntimeError("offline")

    try:
        asyncio.run(sm.execute_job(job.job_id, run_prompt_fn=boom, now=now, manual=True))
        assert False, "seharusnya gagal"
    except RuntimeError:
        pass

    cur = sm.get_job(job.job_id)
    assert cur.enabled is True
    assert cur.next_run_at == orig_next
    assert cur.retry_count == 0
    assert "error (manual)" in cur.last_status


def test_schedule_output_command(tmp_path):
    cp = CommandProcessor()
    assert cp.parse("/schedule output 1").args == ("output", "1")
