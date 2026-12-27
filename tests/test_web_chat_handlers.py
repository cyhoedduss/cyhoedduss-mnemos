import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from cyhoedduss.commands import CommandProcessor
from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI
from cyhoedduss.web_chat.handlers import create_handler
from cyhoedduss.web_chat.session import WebChatSession


STATIC_DIR = Path("src/cyhoedduss/web_chat/static").resolve()
TOKEN = "test-session-token"


@pytest.fixture
def web_server():
    ui = WebChatConversationUI()
    processed = []
    session = WebChatSession(processed.append)
    session.start()

    handler = create_handler(TOKEN, STATIC_DIR, ui, session)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = False
    server.block_on_close = True

    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    host, port = server.server_address
    base = f"http://{host}:{port}"

    try:
        yield base, ui, session, processed
    finally:
        session.close()
        server.shutdown()
        server.server_close()
        thread.join()


def request(base, path, method="GET", payload=None, token=TOKEN,
            origin=True, headers=None):
    url = f"{base}{path}"
    if token is not None:
        url += f"?token={token}"

    request_headers = dict(headers or {})
    request_headers["Host"] = base.split("//", 1)[1]

    if origin:
        request_headers["Origin"] = base

    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        request_headers["Content-Type"] = "application/json"

    req = Request(
        url,
        data=data,
        headers=request_headers,
        method=method,
    )

    try:
        with urlopen(req, timeout=3) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def test_static_page_requires_valid_token(web_server):
    base, *_ = web_server

    status, body = request(base, "/", origin=False)
    assert status == 200
    assert b"test-session-token" in body

    status, _ = request(base, "/", token="wrong", origin=False)
    assert status == 403

    status, _ = request(base, "/", token=None, origin=False)
    assert status == 403


def test_static_assets_are_served(web_server):
    base, *_ = web_server

    for path in (
        "/static/style.css",
        "/static/app.js",
    ):
        status, body = request(base, path, origin=False)
        assert status == 200
        assert body


def test_message_endpoint_processes_message(web_server):
    base, _, _, processed = web_server

    status, body = request(
        base,
        "/api/message",
        method="POST",
        payload={"message": "Halo"},
    )

    assert status == 200
    assert json.loads(body) == {"ok": True}
    assert processed == ["Halo"]


def test_message_endpoint_rejects_invalid_payload(web_server):
    base, *_ = web_server

    for payload in (
        {},
        {"message": ""},
        {"message": "   "},
        {"message": 123},
        {"message": "x" * 4097},
        {"message": "Halo", "extra": True},
    ):
        status, _ = request(
            base,
            "/api/message",
            method="POST",
            payload=payload,
        )
        assert status == 400


def test_post_requires_same_origin(web_server):
    base, *_ = web_server

    status, _ = request(
        base,
        "/api/message",
        method="POST",
        payload={"message": "Halo"},
        origin=False,
    )

    assert status == 403


def test_message_endpoint_rejects_wrong_token(web_server):
    base, *_ = web_server

    status, _ = request(
        base,
        "/api/message",
        method="POST",
        payload={"message": "Halo"},
        token="wrong",
    )

    assert status == 403


def test_events_endpoint_returns_adapter_events(web_server):
    base, ui, *_ = web_server

    ui.write("Halo dari adapter")

    status, body = request(base, "/api/events")
    payload = json.loads(body)

    assert status == 200
    assert payload["events"][0]["text"] == "Halo dari adapter"


def test_exit_endpoint_requests_session_exit(web_server):
    base, _, session, _ = web_server

    status, body = request(
        base,
        "/api/exit",
        method="POST",
    )

    assert status == 200
    assert json.loads(body) == {"ok": True}
    assert session.exit_requested


def test_exit_endpoint_rejects_missing_origin(web_server):
    base, _, session, _ = web_server

    status, _ = request(
        base,
        "/api/exit",
        method="POST",
        origin=False,
    )

    assert status == 403
    assert not session.exit_requested


def test_commands_endpoint_returns_registry_commands(web_server):
    base, *_ = web_server

    status, body = request(base, "/api/commands", origin=False)

    assert status == 200
    assert json.loads(body) == {
        "commands": list(CommandProcessor.completion_commands())
    }


def test_commands_endpoint_rejects_wrong_token(web_server):
    base, *_ = web_server

    status, _ = request(
        base,
        "/api/commands",
        token="wrong",
        origin=False,
    )

    assert status == 403


def test_unknown_api_route_returns_not_found(web_server):
    base, *_ = web_server

    status, _ = request(
        base,
        "/api/unknown",
        method="POST",
        payload={},
    )

    assert status == 404


def test_wrong_host_is_rejected(web_server):
    base, *_ = web_server

    url = f"{base}/?token={TOKEN}"
    req = Request(url, headers={"Host": "localhost:12345"})

    with pytest.raises(HTTPError) as error:
        urlopen(req, timeout=3)

    assert error.value.code == 403


def test_commands_endpoint_returns_custom_suggestions():
    suggestions = [
        "/help",
        "/ds-search on",
        "/ds-search off",
        "/ds-thinking on",
        "/ds-thinking off",
        "/ds-status",
    ]
    handler = create_handler(
        TOKEN,
        STATIC_DIR,
        suggestions=suggestions,
    )
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = False
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()

    host, port = server.server_address
    base = f"http://{host}:{port}"

    try:
        status, body = request(base, "/api/commands", origin=False)
        assert status == 200
        assert json.loads(body) == {"commands": suggestions}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_web_chat_handler_sets_socket_timeout():
    handler = create_handler(TOKEN, STATIC_DIR)
    assert handler.timeout == 30
