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


def test_parse_ingat_free_text():
    assert CommandProcessor().parse(
        "/ingat saya lebih suka jawaban singkat"
    ) == Command("ingat", ("buat", "saya lebih suka jawaban singkat"))


def test_parse_ingat_quoted_text():
    assert CommandProcessor().parse(
        '/ingat "saya suka penjelasan sederhana"'
    ) == Command("ingat", ("buat", "saya suka penjelasan sederhana"))


@pytest.mark.parametrize(
    "text, expected",
    [
        ("/ingat", Command("ingat")),
        ("/ingat daftar", Command("ingat", ("daftar",))),
        ("/ingat edit 1 teks baru", Command("ingat", ("edit", "1|teks baru"))),
        ("/ingat hapus 1", Command("ingat", ("hapus", "1"))),
        ("/ingat hapus semua", Command("ingat", ("hapus", "semua"))),
        ("/ingat pulihkan 1", Command("ingat", ("pulihkan", "1"))),
        ("/ingat on", Command("ingat", ("on",))),
        ("/ingat off", Command("ingat", ("off",))),
    ],
)
def test_parse_ingat_subcommands(text, expected):
    assert CommandProcessor().parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "/ingat daftar extra",
        "/ingat edit 1",
        "/ingat hapus",
        "/ingat hapus 1 extra",
        "/ingat pulihkan",
        "/ingat on extra",
    ],
)
def test_invalid_ingat_subcommands(text):
    with pytest.raises(ValidationError):
        CommandProcessor().parse(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("/provider memory status", Command("provider", ("memory", "status"))),
        ("/provider memory on", Command("provider", ("memory", "on"))),
        ("/provider memory off", Command("provider", ("memory", "off"))),
    ],
)
def test_parse_provider_memory_permission(processor, text, expected):
    assert processor.parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "/provider memory",
        "/provider memory enable",
        "/provider memory on extra",
    ],
)
def test_invalid_provider_memory_command_rejected(processor, text):
    with pytest.raises(ValidationError):
        processor.parse(text)


def test_completion_commands_come_from_registered_command_paths():
    commands = CommandProcessor().completion_commands()
    assert "/help" in commands
    assert "/search" in commands
    assert "/search status" in commands
    assert "/search off" in commands
    assert "/ingat" in commands
    assert "/ingat daftar" in commands
    assert "/ingat edit" in commands
    assert "/ingat hapus" in commands
    assert "/ingat pulihkan" in commands
    assert "/ingat on" in commands
    assert "/ingat off" in commands
    assert "/ingat setujui" not in commands
    assert "/ingat tolak" not in commands
    assert "/ingat buat" not in commands
    assert "/provider memory status" in commands
    assert "/provider memory on" in commands
    assert "/provider memory off" in commands
    assert "/provider memory" not in commands

@pytest.mark.parametrize(
    "text, expected",
    [
        ("/persona address", Command("persona", ("address",))),
        ("/persona address Partner",
         Command("persona", ("address", "Partner"))),
        ("/persona address Rekan Kerja",
         Command("persona", ("address", "Rekan Kerja"))),
        ('/persona address "Rekan Kerja"',
         Command("persona", ("address", "Rekan Kerja"))),
        ("/persona address reset",
         Command("persona", ("address", "reset"))),
    ],
)
def test_parse_persona_address_commands(processor, text, expected):
    assert processor.parse(text) == expected
