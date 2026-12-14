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
                "Agent        :",
                "Storage      :",
                "1. Mulai percakapan",
                "7. Antarmuka Percakapan",
                "8. Riwayat & Sesi (History)",
                "9. Agent & Web Search",
                "10. Storage",
                "11. Project & Persona",
                "12. Skill & Schedule",
                "0. Keluar",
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
            app, output = _make_app(tmp_dir, inputs=["9", "2", "", "0", "0"])
            app.run()
            self.assertTrue(app._agent_enabled)
            self.assertTrue(app.config.get("agent_default_enabled"))
            self.assertIn("Mode Agent Tool Loop diaktifkan.", "\n".join(output))

    def test_run_cli_first_run_opens_setup_and_marks_completed(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            app, output = _make_app(tmp_dir, inputs=["0"])
            self.assertFalse(app.config.get("setup_completed"))
            app.run_cli()
            self.assertTrue(app.config.get("setup_completed"))
            self.assertIn("Setup awal CYHOEDDUSS NEXUS", "\n".join(output))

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
            app, output = _make_app(tmp_dir, inputs=["0"])
            app.config.update(setup_completed=True)
            app.run_cli(setup=True)
            self.assertIn("8. Riwayat & Sesi (History)", "\n".join(output))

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

if __name__ == "__main__":
    unittest.main()
