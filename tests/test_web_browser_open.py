from types import SimpleNamespace
from unittest.mock import patch

from cyhoedduss.app import _DEFAULT_WEBVIEW_KIOSK_PKG, _open_web_ui_url


def test_open_web_ui_prefers_webview_kiosk(monkeypatch):
    monkeypatch.delenv("CYHOEDDUSS_WEB_BROWSER_PKG", raising=False)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="Starting: Intent", stderr="")

    with patch("shutil.which", return_value="/usr/bin/am"), patch(
        "cyhoedduss.app.subprocess.run", side_effect=fake_run
    ), patch("cyhoedduss.app.subprocess.Popen") as fake_popen:
        assert _open_web_ui_url("http://127.0.0.1:8080/?token=abc") is True

    assert len(calls) == 1
    assert "-p" in calls[0]
    assert _DEFAULT_WEBVIEW_KIOSK_PKG in calls[0]
    fake_popen.assert_not_called()


def test_open_web_ui_falls_back_on_am_error_text(monkeypatch):
    monkeypatch.delenv("CYHOEDDUSS_WEB_BROWSER_PKG", raising=False)
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            return SimpleNamespace(
                returncode=0,
                stdout="",
                stderr="Error: Activity not started, unable to resolve Intent",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    with patch("shutil.which", return_value="/usr/bin/am"), patch(
        "cyhoedduss.app.subprocess.run", side_effect=fake_run
    ):
        assert _open_web_ui_url("http://127.0.0.1:8080/?token=abc") is True

    assert len(calls) == 2
    assert "-p" in calls[0]
    assert "--user" in calls[1]


def test_open_web_ui_respects_env_override(monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_WEB_BROWSER_PKG", "com.example.kiosk")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    with patch("shutil.which", return_value="/usr/bin/am"), patch(
        "cyhoedduss.app.subprocess.run", side_effect=fake_run
    ):
        assert _open_web_ui_url("http://127.0.0.1:8080/?token=abc") is True

    assert "com.example.kiosk" in calls[0]


def test_open_web_ui_skips_kiosk_when_env_empty(monkeypatch):
    monkeypatch.setenv("CYHOEDDUSS_WEB_BROWSER_PKG", "")
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    with patch("shutil.which", return_value="/usr/bin/am"), patch(
        "cyhoedduss.app.subprocess.run", side_effect=fake_run
    ):
        assert _open_web_ui_url("http://127.0.0.1:8080/?token=abc") is True

    assert len(calls) == 1
    assert "--user" in calls[0]


def test_open_web_ui_falls_back_to_termux_open_url_without_am():
    with patch("shutil.which", return_value=None), patch(
        "cyhoedduss.app.subprocess.Popen"
    ) as fake_popen:
        assert _open_web_ui_url("http://127.0.0.1:8080/?token=abc") is True

    fake_popen.assert_called_once()
    assert fake_popen.call_args[0][0] == [
        "termux-open-url",
        "http://127.0.0.1:8080/?token=abc",
    ]


def test_default_web_ui_app_is_mnemos_view():
    assert _DEFAULT_WEBVIEW_KIOSK_PKG == "com.cyhoedduss.view"
