import pytest

from cyhoedduss.web_chat.conversation_ui import WebChatConversationUI


def test_stream_events_keep_their_order():
    ui = WebChatConversationUI()

    assert ui.begin_stream("Provider ")
    ui.write_stream("Halo")
    ui.write_stream(" dunia")
    ui.finish_stream()

    events = ui.drain()

    assert [event["type"] for event in events] == [
        "stream_start",
        "stream_chunk",
        "stream_chunk",
        "stream_end",
    ]
    assert [event["id"] for event in events] == [1, 2, 3, 4]


def test_full_queue_reports_dropped_events():
    ui = WebChatConversationUI(max_events=3)

    for value in ("satu", "dua", "tiga", "empat"):
        ui.write(value)

    events = ui.drain()

    assert events[0] == {
        "type": "event_gap",
        "dropped": 1,
    }
    assert [event["text"] for event in events[1:]] == [
        "dua", "tiga", "empat"
    ]


def test_gap_marker_reports_all_dropped_events():
    ui = WebChatConversationUI(max_events=2)

    for value in ("satu", "dua", "tiga", "empat", "lima"):
        ui.write(value)

    events = ui.drain()

    assert events[0]["type"] == "event_gap"
    assert events[0]["dropped"] == 3
    assert [event["text"] for event in events[1:]] == [
        "empat", "lima"
    ]


def test_closed_adapter_keeps_existing_events_but_rejects_new_events():
    ui = WebChatConversationUI()

    assert ui.begin_stream()
    ui.close()

    assert not ui.begin_stream()
    ui.write_stream("tidak boleh masuk")
    ui.write("tidak boleh masuk")

    events = ui.drain()

    assert [event["type"] for event in events] == ["stream_start"]
    assert ui.drain() == []


def test_invalid_event_capacity_is_rejected():
    for value in (0, -1, True, 1.5):
        with pytest.raises(ValueError):
            WebChatConversationUI(max_events=value)


@pytest.mark.parametrize("limit", [0, -1, 501, True, 1.5])
def test_invalid_drain_limit_is_rejected(limit):
    ui = WebChatConversationUI()

    with pytest.raises(ValueError):
        ui.drain(limit)


def test_ansi_sequences_are_removed():
    ui = WebChatConversationUI()
    ui.write("\x1b[32mHalo\x1b[0m")

    assert ui.drain()[0]["text"] == "Halo"


def test_stream_cannot_be_started_twice():
    ui = WebChatConversationUI()

    assert ui.begin_stream()
    assert not ui.begin_stream()

    ui.finish_stream()
    assert ui.begin_stream()
