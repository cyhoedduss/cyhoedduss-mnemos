import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cyhoedduss import error_log
from cyhoedduss.agent_loop import AgentLoopRunner
from cyhoedduss.commands import CommandProcessor
from cyhoedduss.core import CoreEngine


class Stage2Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = error_log.ErrorLog(Path(tmp.name) / "logs" / "errors.jsonl")
        self.addCleanup(lambda: self.log._handler and self.log._handler.close())
        patcher = mock.patch.object(error_log, "_log", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_summary_detail_and_clear(self):
        error_id = error_log.capture_error(ValueError("rusak"), "tool.x")
        self.assertIn(error_id, error_log.format_logs())
        self.assertIn("rusak", error_log.format_logs(error_id.lower()))
        error_log.clear_logs()
        self.assertEqual(error_log.format_logs(), "Belum ada error tercatat.")

    def test_provider_error_is_captured_and_reraised(self):
        engine = CoreEngine.__new__(CoreEngine)
        engine._send = mock.AsyncMock(side_effect=RuntimeError("putus"))
        with self.assertRaises(RuntimeError):
            asyncio.run(engine.send("groq", None))
        self.assertIn("provider.groq", error_log.format_logs())

    def test_tool_error_is_captured(self):
        runner = AgentLoopRunner.__new__(AgentLoopRunner)
        spec = mock.Mock(requires_confirmation=False,
                         handler=mock.Mock(side_effect=OSError("disk")))
        runner.registry = {"baca": spec}
        result = asyncio.run(runner._execute_tool("baca", {}))
        self.assertIn("[TOOL_ERROR]", result)
        self.assertIn("tool.baca", error_log.format_logs())

    def test_command_parsing(self):
        parse = CommandProcessor().parse
        self.assertEqual(parse("/logs").args, ())
        self.assertEqual(parse("/logs E-abc123").args, ("E-abc123",))
        self.assertEqual(parse("/logs clear").args, ("clear",))


if __name__ == "__main__":
    unittest.main()
