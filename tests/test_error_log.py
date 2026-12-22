import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from cyhoedduss import error_log


def boom(message="gagal"):
    try:
        raise ValueError(message)
    except ValueError as exc:
        return exc


class ErrorLogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = error_log.ErrorLog(Path(tmp.name) / "logs" / "errors.jsonl")
        self.addCleanup(lambda: self.log._handler and self.log._handler.close())

    def rows(self):
        return [json.loads(line) for line in self.log.path.read_text().splitlines()]

    def test_entry_and_permissions(self):
        error_id = self.log.capture(boom(), "provider.groq")
        self.assertEqual(self.rows()[0]["id"], error_id)
        self.assertEqual(stat.S_IMODE(os.stat(self.log.path).st_mode), 0o600)

    def test_secrets_redacted(self):
        self.log.capture(boom("Bearer abcdefgh12345 api_key=rahasia123 "
                              "gsk_abcdefgh12345678"))
        text = self.log.path.read_text()
        for secret in ("abcdefgh12345", "rahasia123"):
            self.assertNotIn(secret, text)

    def test_repeats_are_deduplicated(self):
        for _ in range(25):
            self.log.capture(boom())
        self.assertEqual([r["count"] for r in self.rows()], [1, 10])

    def test_logger_never_raises(self):
        with mock.patch.object(self.log, "_write", side_effect=OSError):
            self.assertIsNone(self.log.capture(boom()))

    def test_thread_hook(self):
        saved = (sys.excepthook, threading.excepthook, sys.unraisablehook)
        def restore():
            sys.excepthook, threading.excepthook, sys.unraisablehook = saved
            error_log._installed = False
        self.addCleanup(restore)
        error_log._installed = False
        threading.excepthook = lambda args: None
        with mock.patch.object(error_log, "_log", self.log):
            error_log.install_hooks()
            thread = threading.Thread(target=lambda: 1 / 0)
            thread.start()
            thread.join()
        self.assertEqual(self.rows()[0]["source"], "thread")


if __name__ == "__main__":
    unittest.main()
