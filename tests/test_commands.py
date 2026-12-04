import pytest

from cyhoedduss.commands import CommandProcessor, Command
from cyhoedduss.errors import ValidationError


@pytest.fixture
def processor():
    return CommandProcessor()


def test_parse_help(processor):
    assert processor.parse("/help") == Command("help")


def test_parse_status(processor):
    assert processor.parse("/status") == Command("status")


def test_parse_provider_list(processor):
    assert processor.parse("/provider list") == Command(
        "provider", ("list",)
    )


def test_parse_provider_select(processor):
    assert processor.parse("/provider select gemini") == Command(
        "provider", ("select", "gemini")
    )


def test_parse_model_select(processor):
    assert processor.parse("/model select gemini-pro") == Command(
        "model", ("select", "gemini-pro")
    )


def test_parse_persona_select(processor):
    assert processor.parse("/persona select assistant") == Command(
        "persona", ("select", "assistant")
    )


def test_removed_memory_command_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("/memory enable")



def test_parse_history_show(processor):
    assert processor.parse('/history show "session 01"') == Command(
        "history", ("show", "session 01")
    )


def test_unknown_command_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("/unknown")


def test_missing_slash_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("help")


def test_invalid_subcommand_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("/persona execute")


def test_invalid_argument_count_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("/provider select")


def test_malformed_quotes_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse('/persona select "assistant')


def test_empty_command_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("   ")


def test_oversized_command_rejected(processor):
    with pytest.raises(ValidationError):
        processor.parse("/help " + "x" * 4100)

@pytest.mark.parametrize(
    "text, expected",
    [
        ("/vault status", Command("vault", ("status",))),
        ("/vault init", Command("vault", ("init",))),
        ("/vault unlock", Command("vault", ("unlock",))),
        ("/vault lock", Command("vault", ("lock",))),
        ("/vault add gemini", Command("vault", ("add", "gemini"))),
        ("/vault remove groq", Command("vault", ("remove", "groq"))),
        ("/vault list", Command("vault", ("list",))),
    ],
)
def test_parse_vault_commands(processor, text, expected):
    assert processor.parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "/vault",
        "/vault unknown",
        "/vault status extra",
        "/vault init extra",
        "/vault unlock extra",
        "/vault lock extra",
        "/vault add",
        "/vault add gemini extra",
        "/vault remove",
        "/vault remove groq extra",
        "/vault list extra",
    ],
)
def test_invalid_vault_commands_rejected(processor, text):
    with pytest.raises(ValidationError):
        processor.parse(text)


def test_parse_history_continue(processor):
    assert processor.parse("/history continue session-01") == Command(
        "history", ("continue", "session-01")
    )



def test_copy_command_is_registered():
    assert CommandProcessor().parse("/copy") == Command("copy")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("/search", Command("search")),
        ("/search status", Command("search", ("status",))),
        ("/search off", Command("search", ("off",))),
    ],
)
def test_parse_search_commands(processor, text, expected):
    assert processor.parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "/search on",
        "/search status extra",
        "/search off extra",
        "/search extra",
    ],
)
def test_invalid_search_commands_rejected(processor, text):
    with pytest.raises(ValidationError):
        processor.parse(text)
