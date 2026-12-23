import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cyhoedduss import error_log


class Stage3Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = error_log.ErrorLog(Path(tmp.name) / "logs" / "errors.jsonl")
        self.addCleanup(lambda: self.log._handler and self.log._handler.close())
        patcher = mock.patch.object(error_log, "_log", self.log)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_client_error_is_logged_without_token(self):
        url = "http://127.0.0.1:8000/static/app.js?token=SANGATRAHASIA"
        error_id = error_log.capture_client({
            "kind": "TypeError", "message": "x is null", "file": url,
            "line": 12, "stack": f"at f ({url}:12:5)"})
        self.assertIn("app.js:12", error_log.format_logs(error_id))
        self.assertNotIn("SANGATRAHASIA", self.log.path.read_text())

    def test_bad_types_do_not_crash(self):
        self.assertTrue(error_log.capture_client({"message": {"a": 1}, "stack": 5}))


if __name__ == "__main__":
    unittest.main()
