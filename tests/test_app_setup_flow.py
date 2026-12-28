import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cyhoedduss.app import NexusApplication, main
from cyhoedduss.config.manager import ConfigManager
from cyhoedduss.storage.database import SQLiteDatabase


def _make_app(tmp_dir, inputs=None, secrets=None):
    tmp_path = Path(tmp_dir)
    config = ConfigManager(tmp_path / "config.json")
    db = SQLiteDatabase(tmp_path / "mnemos.db")
    db.initialize()
    output = []
    iter_inputs = iter(inputs or [])
    iter_secrets = iter(secrets or [])

    app = NexusApplication(
        input_fn=lambda _prompt="": next(iter_inputs),
        secret_fn=lambda _prompt="": next(iter_secrets),
        output=output.append,
        config=config,
        database=db,
        color=False,
    )
    app.vault.path = tmp_path / "vault.json"
    return app, output


class SetupFlowTests(unittest.TestCase):
    def test_config_persists_setup_and_agent_defaults(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            cfg_path = Path(tmp_dir) / "config.json"
            cfg = ConfigManager(cfg_path)
            cfg.load()
            self.assertFalse(cfg.get("setup_completed"))
            self.assertFalse(cfg.get("agent_default_enabled"))

            cfg.update(setup_completed=True, agent_default_enabled=True)
            reloaded = ConfigManager(cfg_path)
            reloaded.load()
            self.assertTrue(reloaded.get("setup_completed"))
            self.assertTrue(reloaded.get("agent_default_enabled"))

    def test_main_menu_contains_all_12_sections_and_status(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir)
            app._show_main_menu()
            rendered = "\n".join(output)
            for expected in (
                "Agent    :",
                "Storage  :",
                "[Percakapan & Sesi]",
                " 1. Mulai percakapan",
                " 2. Riwayat & Sesi (History)",
                " 3. Antarmuka Percakapan",
                "[Model, Memori & Alat]",
                " 4. Provider",
                " 5. Smart Memory",
                " 6. Agent & Web Search",
                " 7. Storage",
                " 8. Project & Persona",
                " 9. Skill & Schedule",
                "[Keamanan & Sistem]",
                "10. Vault & API Key",
                "11. Status Sistem",
                "12. Bantuan",
                " 0. Keluar",
            ):
                self.assertIn(expected, rendered)

    def test_agent_and_provider_defaults_restored_on_startup(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(tmp_dir)
            app.handle_line("/provider select gemini")
            app.handle_line("/agent on")

            restarted, _ = _make_app(tmp_dir)
            self.assertEqual(restarted.selected_provider, "gemini")
            self.assertTrue(restarted._agent_enabled)

    def test_menu_agent_and_search_toggles_agent_default(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir, inputs=["6", "2", "", "0", "0"])
            app.run()
            self.assertTrue(app._agent_enabled)
            self.assertTrue(app.config.get("agent_default_enabled"))
            self.assertIn("Mode Agent Tool Loop diaktifkan.", "\n".join(output))

    def test_run_cli_first_run_opens_setup_and_marks_completed(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(
                tmp_dir,
                inputs=["1", "1", "1", "1", "", "/exit"],
                secrets=["test-passphrase-1234", "test-passphrase-1234"],
            )
            self.assertFalse(app.config.get("setup_completed"))
            app.run_cli()
            self.assertTrue(app.vault.path.exists())
            self.assertTrue(app.config.get("setup_completed"))
            self.assertEqual(app.config.get("safety_mode"), "safe")
            self.assertEqual(app.config.get("conversation_ui"), "curses")
            self.assertFalse(app.config.get("storage_agent_access"))
            rendered = "\n".join(output)
            self.assertIn("Selamat datang di setup awal CYHOEDDUSS-MNEMOS!", rendered)
            self.assertIn("Percakapan dimulai.", rendered)

    def test_run_cli_subsequent_run_skips_menu_and_resumes_latest_session(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir, inputs=["/exit"])
            app.config.update(setup_completed=True)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            s1 = app.session_manager.create("powerbrain", "Sesi Lama")
            s2 = app.session_manager.create("powerbrain", "Sesi Terbaru")
            self.assertNotEqual(s1["id"], s2["id"])

            app.run_cli()
            self.assertEqual(app._active_conversation_id, s2["id"])
            rendered = "\n".join(output)
            self.assertNotIn("8. Riwayat & Sesi (History)", rendered)
            self.assertIn("Percakapan dimulai.", rendered)

    def test_run_cli_new_session_flag_starts_fresh(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(tmp_dir, inputs=["/exit"])
            app.config.update(setup_completed=True)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app.session_manager.create("powerbrain", "Sesi Lama")

            app.run_cli(new_session=True)
            self.assertIsNone(app._active_conversation_id)

    def test_run_cli_setup_flag_opens_menu_even_after_completed(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            setup_app, _ = _make_app(tmp_dir)
            setup_app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            setup_app.vault.close()

            app, output = _make_app(
                tmp_dir,
                inputs=["1", "0"],
                secrets=["test-passphrase-1234"],
            )
            app.config.update(setup_completed=True)
            app.run_cli(setup=True)
            rendered = "\n".join(output)
            self.assertIn("1. Buka Vault", rendered)
            self.assertIn(" 2. Riwayat & Sesi (History)", rendered)

    def test_main_cli_arg_routing(self):
        with patch("cyhoedduss.app.NexusApplication") as cls:
            main(["setup"])
            cls.return_value.run_cli.assert_called_once_with(setup=True, new_session=False)

        with patch("cyhoedduss.app.NexusApplication") as cls:
            main(["--new"])
            cls.return_value.run_cli.assert_called_once_with(setup=False, new_session=True)

        with patch("cyhoedduss.app.NexusApplication") as cls:
            main([])
            cls.return_value.run_cli.assert_called_once_with(setup=False, new_session=False)


    def test_smart_memory_permission_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(
                tmp_dir,
                secrets=["test-passphrase-1234", "test-passphrase-1234"],
            )
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app._open_smart_memory()
            app.handle_line("/provider memory on")
            self.assertTrue(app._memory_status_enabled())
            self.assertEqual(app.config.get("smart_memory_providers"), ["powerbrain"])
            app.vault.close()

            restarted, _ = _make_app(tmp_dir, secrets=["test-passphrase-1234"])
            restarted.vault.unlock("test-passphrase-1234")
            restarted._open_smart_memory()
            self.assertTrue(restarted._memory_status_enabled())

    def test_run_cli_replays_resumed_session_messages_in_terminal(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir, inputs=["/exit"])
            app.config.update(setup_completed=True)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app.history_status = app.history_cipher.prepare()
            s1 = app.session_manager.create("powerbrain", "Sesi Lama")
            app.history_manager.add_exchange(
                s1["id"],
                "Halo partner, kemarin sampai mana?",
                "Kemarin kita selesai merapikan menu setup.",
                "powerbrain",
                "gpt-5",
            )

            app.run_cli()
            rendered = "\n".join(output)
            self.assertIn("Melanjutkan sesi: Sesi Lama", rendered)
            self.assertIn("Halo partner, kemarin sampai mana?", rendered)
            self.assertIn("Kemarin kita selesai merapikan menu setup.", rendered)

    def test_web_chat_ui_replay_emits_user_and_assistant_bubbles(self):
        from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI

        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(tmp_dir)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app.history_status = app.history_cipher.prepare()
            s1 = app.session_manager.create("powerbrain", "Web Sesi")
            app.history_manager.add_exchange(
                s1["id"],
                "Pertanyaan lama",
                "Jawaban lama",
                "powerbrain",
                "gpt-5",
            )
            app._active_conversation_id = s1["id"]

            ui = WebChatConversationUI()
            replayed = app._replay_active_session_messages(ui=ui)
            self.assertTrue(replayed)
            events = ui.drain(100)
            self.assertEqual(
                [(e["type"], e["text"]) for e in events],
                [
                    ("user_message", "Pertanyaan lama"),
                    ("output", "Jawaban lama"),
                ],
            )

    def test_provider_switch_preserves_active_session(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(tmp_dir)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app.history_status = app.history_cipher.prepare()
            s1 = app.session_manager.create("powerbrain", "Sesi Lintas Provider")
            app._active_conversation_id = s1["id"]

            app.handle_line("/provider select gemini")
            self.assertEqual(app._active_conversation_id, s1["id"])
            self.assertEqual(app.selected_provider, "gemini")

    def test_smart_memory_global_enable_applies_to_all_supported_providers(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, _ = _make_app(tmp_dir)
            app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            app._open_smart_memory()
            app.handle_line("/provider memory on")

            self.assertTrue(app.config.get("global_smart_memory"))
            self.assertTrue(app.engine.permission_manager.is_allowed("powerbrain", "memory"))
            self.assertTrue(app.engine.permission_manager.is_allowed("gemini", "memory"))
            self.assertTrue(app.engine.permission_manager.is_allowed("openrouter", "memory"))
            self.assertFalse(app.engine.permission_manager.is_allowed("deepseek_web", "memory"))

            app.handle_line("/provider select gemini")
            self.assertTrue(app._memory_status_enabled())

    def test_vault_gate_wrong_passphrase_returns_to_options_and_exit_quits(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            init_app, _ = _make_app(tmp_dir)
            init_app.vault.initialize("test-passphrase-1234", "test-passphrase-1234")
            init_app.vault.close()

            app, output = _make_app(
                tmp_dir,
                inputs=["1", "", "2"],
                secrets=["wrong-passphrase-999"],
            )
            app.config.update(setup_completed=True)
            app.run_cli()
            rendered = "\n".join(output)
            self.assertGreaterEqual(rendered.count("1. Buka Vault"), 2)
            self.assertIn("Error:", rendered)
            self.assertNotIn("Percakapan dimulai.", rendered)

    def test_vault_gate_requires_vault_creation_before_setup(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir, inputs=["2"])
            app.run_cli(setup=True)
            rendered = "\n".join(output)
            self.assertIn("1. Buat Vault", rendered)
            self.assertIn("2. Keluar", rendered)
            self.assertNotIn("8. Riwayat & Sesi (History)", rendered)

if __name__ == "__main__":
    unittest.main()
