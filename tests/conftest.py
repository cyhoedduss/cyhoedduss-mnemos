import pytest

from cyhoedduss import error_log


@pytest.fixture(autouse=True)
def isolate_error_log(tmp_path, monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_ALLOW_PY", "1")
    monkeypatch.setenv("CYHOEDDUSS_PY_BACKEND", "native")
    log = error_log.ErrorLog(tmp_path / "logs" / "errors.jsonl")
    monkeypatch.setattr(error_log, "_log", log)
    yield
    if log._handler:
        log._handler.close()
