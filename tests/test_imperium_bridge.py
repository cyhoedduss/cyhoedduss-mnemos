from __future__ import annotations

import json
import urllib.error
import urllib.request

from cyhoedduss.imperium_bridge import ImperiumBridgeServer


def test_bridge_health_and_ask_and_chat_multiturn():
    calls = []

    def fake_ask(prompt: str, system_instruction: str, history: list[dict[str, str]]):
        calls.append({"prompt": prompt, "system": system_instruction, "history": history})
        return {
            "reply": (
                "Error itu muncul karena modul belum terpasang.\n"
                "Alasan kita cek dulu dengan pip show agar tidak salah environment.\n"
                "```bash\npython3 -m pip show pyyaml\n```"
            ),
            "provider": "gemini",
            "model": "gemini-test",
        }

    with ImperiumBridgeServer(
        ask_fn=fake_ask,
        status_fn=lambda: {"provider": "gemini", "model": "gemini-test", "providers": ["gemini"]},
        port=0,
        version="4.2.0",
    ) as bridge:
        with urllib.request.urlopen(f"{bridge.url}/health", timeout=3) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["ok"] is True
        assert health["service"] == "mnemos"
        assert health["state"] == "idle"
        assert health["provider"] == "gemini"

        # Test /chat multi-turn with context
        chat_req = urllib.request.Request(
            f"{bridge.url}/chat",
            data=json.dumps({
                "session_id": "s1",
                "message": "Kenapa kita perlu cek pip show dulu?",
                "history": [
                    {"role": "user", "content": "Ada ModuleNotFoundError yaml"},
                    {"role": "assistant", "content": "Mari kita cek environment aktif."},
                ],
                "context": {
                    "folder": {"path": "Projects", "dirs": 1, "files": 3},
                    "terminal_tail": "ModuleNotFoundError: No module named 'yaml'",
                },
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(chat_req, timeout=3) as resp:
            chat = json.loads(resp.read().decode("utf-8"))
        assert chat["ok"] is True
        assert chat["session_id"] == "s1"
        assert "python3 -m pip show pyyaml" in chat["suggested_commands"]
        assert "Riwayat Diskusi" in calls[-1]["prompt"]
        assert "Konteks IMPERIUM" in calls[-1]["prompt"]
        assert "efek samping" in calls[-1]["system"].lower()

        # Test /ask one-shot
        ask_req = urllib.request.Request(
            f"{bridge.url}/ask",
            data=json.dumps({"question": "Jelaskan error yaml"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(ask_req, timeout=3) as resp:
            ask = json.loads(resp.read().decode("utf-8"))
        assert ask["ok"] is True
        assert any(a["command"] == "python3 -m pip show pyyaml" for a in ask["actions"])


def test_bridge_token_auth_rejects_unauthorized():
    with ImperiumBridgeServer(
        ask_fn=lambda p, s, h: {"reply": "ok"},
        port=0,
        token="rahasia-lokal",
    ) as bridge:
        # /health tetap bisa dipantau tanpa token
        with urllib.request.urlopen(f"{bridge.url}/health", timeout=3) as resp:
            assert resp.status == 200

        req = urllib.request.Request(
            f"{bridge.url}/chat",
            data=json.dumps({"message": "halo"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=3)
            raise AssertionError("Seharusnya 401")
        except urllib.error.HTTPError as exc:
            assert exc.code == 401

        req_ok = urllib.request.Request(
            f"{bridge.url}/chat",
            data=json.dumps({"message": "halo"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Imperium-Token": "rahasia-lokal"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=3) as resp:
            assert resp.status == 200


def test_bridge_vault_lock_unlock_lifecycle():
    state = {"unlocked": False}

    def unlock(phrase: str):
        if phrase != "benar123":
            raise ValueError("salah")
        state["unlocked"] = True

    def lock():
        state["unlocked"] = False

    with ImperiumBridgeServer(
        ask_fn=lambda p, s, h: {"reply": "halo partner"},
        vault_status_fn=lambda: state["unlocked"],
        unlock_fn=unlock,
        lock_fn=lock,
        port=0,
    ) as bridge:
        with urllib.request.urlopen(f"{bridge.url}/health", timeout=3) as resp:
            h = json.loads(resp.read().decode("utf-8"))
        assert h["state"] == "locked"
        assert h["vault_unlocked"] is False

        # /chat must reject with 423 while locked
        req_locked = urllib.request.Request(
            f"{bridge.url}/chat",
            data=json.dumps({"message": "tes"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_locked, timeout=3)
            raise AssertionError("Seharusnya 423 saat terkunci")
        except urllib.error.HTTPError as exc:
            assert exc.code == 423

        # Wrong passphrase -> 403
        req_bad = urllib.request.Request(
            f"{bridge.url}/vault/unlock",
            data=json.dumps({"passphrase": "salah"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_bad, timeout=5)
            raise AssertionError("Seharusnya 403")
        except urllib.error.HTTPError as exc:
            assert exc.code == 403

        # Right passphrase -> 200 and /chat works
        req_ok = urllib.request.Request(
            f"{bridge.url}/vault/unlock",
            data=json.dumps({"passphrase": "benar123"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok, timeout=3) as resp:
            assert json.loads(resp.read().decode("utf-8"))["vault_unlocked"] is True

        req_chat = urllib.request.Request(
            f"{bridge.url}/chat",
            data=json.dumps({"message": "tes"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_chat, timeout=3) as resp:
            assert json.loads(resp.read().decode("utf-8"))["reply"] == "halo partner"

        # Lock again -> vault_unlocked False
        req_lock = urllib.request.Request(f"{bridge.url}/vault/lock", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req_lock, timeout=3) as resp:
            assert json.loads(resp.read().decode("utf-8"))["vault_unlocked"] is False


def test_bridge_models_stream_and_parallel_audit():
    def fake_models():
        return {
            "active_provider": "groq",
            "active_model": "llama-test",
            "providers": [
                {"id": "groq", "models": ["llama-test"], "is_gemini": False},
                {"id": "gemini", "models": ["gemini-2.5-flash", "gemini-2.5-pro"], "is_gemini": True},
            ],
        }

    def fake_stream(prompt, sys_inst, history, prov, model, on_chunk):
        on_chunk("Halo ")
        on_chunk("Partner!")
        return {"reply": "Halo Partner!", "provider": prov, "model": model}

    def fake_audit(query, sys_inst, prov, model, web_search, timeout_s):
        return {
            "reply": f"Hasil {prov}: terverifikasi",
            "provider": prov,
            "model": model,
            "sources": [{"title": "Sumber", "url": "https://example.com"}],
        }

    def fake_ask(prompt, sys_inst, history, prov="", model=""):
        return {"reply": f"Sintesis oleh {prov}/{model}", "provider": prov, "model": model}

    with ImperiumBridgeServer(
        ask_fn=fake_ask,
        models_fn=fake_models,
        stream_fn=fake_stream,
        audit_fn=fake_audit,
        port=0,
    ) as bridge:
        # 1. GET /models prefers gemini
        with urllib.request.urlopen(f"{bridge.url}/models", timeout=3) as resp:
            cat = json.loads(resp.read().decode("utf-8"))
        assert cat["preferred_provider"] == "gemini"
        assert "gemini-2.5-flash" in cat["gemini_models"]

        # 2. POST /chat/stream emits SSE chunks + done
        req_s = urllib.request.Request(
            f"{bridge.url}/chat/stream",
            data=json.dumps({"message": "tes stream", "model": "gemini-2.5-pro"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_s, timeout=5) as resp:
            raw_sse = resp.read().decode("utf-8")
        events = [json.loads(line[6:]) for line in raw_sse.splitlines() if line.startswith("data: ")]
        assert [e["text"] for e in events if e["type"] == "chunk"] == ["Halo ", "Partner!"]
        done = [e for e in events if e["type"] == "done"][0]
        assert done["provider"] == "gemini"
        assert done["model"] == "gemini-2.5-pro"

        # 3. POST /audit runs all active providers concurrently + synthesizes with gemini
        req_a = urllib.request.Request(
            f"{bridge.url}/audit",
            data=json.dumps({"query": "Audit berita X", "web_search": True, "synthesize": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_a, timeout=5) as resp:
            audit = json.loads(resp.read().decode("utf-8"))
        assert audit["ok"] is True
        assert audit["total_targets"] == 2
        assert audit["succeeded"] == 2
        assert audit["synthesis"]["provider"] == "gemini"
