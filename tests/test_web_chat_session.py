import threading

import pytest

from cyhoedduss.web_chat.session import WebChatSession


def test_session_processes_messages_sequentially():
    processed = []

    session = WebChatSession(processed.append)
    session.start()

    try:
        assert session.submit("pertama", timeout=2)
        assert session.submit("kedua", timeout=2)
        assert processed == ["pertama", "kedua"]
    finally:
        session.close()


def test_session_rejects_message_when_capacity_is_full():
    started = threading.Event()
    release = threading.Event()

    def callback(message):
        started.set()
        release.wait(3)

    session = WebChatSession(callback, max_pending=1)
    session.start()

    try:
        assert session.submit("pertama", timeout=0.05) is False
        assert started.wait(1)
        assert session.submit("kedua") is False
    finally:
        release.set()
        session.close()


def test_session_finishes_active_message_before_close():
    processed = []
    started = threading.Event()
    release = threading.Event()

    def callback(message):
        started.set()
        release.wait(3)
        processed.append(message)

    session = WebChatSession(callback)
    session.start()

    assert session.submit("aktif", timeout=0.05) is False
    assert started.wait(1)

    session.request_exit()
    release.set()
    session.close()

    assert processed == ["aktif"]
    assert not session.is_alive


def test_session_rejects_messages_after_close():
    session = WebChatSession(lambda message: None)
    session.start()
    session.close()

    assert session.submit("terlambat") is False


def test_session_close_is_idempotent():
    session = WebChatSession(lambda message: None)
    session.start()

    session.close()
    session.close()

    assert not session.is_alive


@pytest.mark.parametrize("message", ["", "   ", "x" * 4097, None])
def test_session_rejects_invalid_messages(message):
    session = WebChatSession(lambda value: None)
    session.start()

    try:
        with pytest.raises(ValueError):
            session.submit(message)
    finally:
        session.close()


def test_session_requires_callable():
    with pytest.raises(TypeError):
        WebChatSession(None)


def test_session_rejects_invalid_capacity():
    with pytest.raises(ValueError):
        WebChatSession(lambda message: None, max_pending=0)
