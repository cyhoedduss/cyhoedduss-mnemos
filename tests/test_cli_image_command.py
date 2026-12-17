import base64
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor


def test_parse_image_command_variants():
    cp = CommandProcessor()
    assert cp.parse("/image").name == "image"
    assert cp.parse("/image clear").args == ("clear",)
    parsed = cp.parse("/image /tmp/test.png jelaskan gambar ini")
    assert parsed.name == "image"
    assert parsed.args == ("/tmp/test.png", "jelaskan", "gambar", "ini")


def test_cli_image_command_flow(tmp_path):
    img = tmp_path / "sample.png"
    raw = b"\x89PNG\r\n\x1a\nfake"
    img.write_bytes(raw)

    outputs = []
    app = object.__new__(NexusApplication)
    app._pending_images = ()
    app.output = outputs.append

    app._image_command(())
    assert "Tidak ada gambar aktif" in outputs[-1]

    app._image_command((str(img),))
    assert app._pending_images == (("image/png", base64.b64encode(raw).decode("ascii")),)
    assert "sample.png" in outputs[-1]

    app._image_command(("status",))
    assert "image/png" in outputs[-1]

    app._image_command(("clear",))
    assert app._pending_images == ()

    bad = tmp_path / "note.txt"
    bad.write_text("hi", encoding="utf-8")
    app._image_command((str(bad),))
    assert "tidak didukung" in outputs[-1]

    app._image_command((str(tmp_path / "missing.png"),))
    assert "tidak ditemukan" in outputs[-1]
