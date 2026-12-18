import base64
import os
from cyhoedduss.app import NexusApplication
from cyhoedduss.commands import CommandProcessor


def test_parse_image_command_variants():
    cp = CommandProcessor()
    assert cp.parse("/image").name == "image"
    assert cp.parse("/image list").args == ("list",)
    assert cp.parse("/image last jelaskan").args == ("last", "jelaskan")
    assert cp.parse("/image open 1").args == ("open", "1")
    assert cp.parse("/image 1 jelaskan").args == ("1", "jelaskan")
    assert cp.parse("/image clear").args == ("clear",)


def test_cli_image_command_storage_picker_and_open(tmp_path, monkeypatch):
    gen_dir = tmp_path / "generated"
    gen_dir.mkdir()
    img1 = tmp_path / "older.png"
    img2 = gen_dir / "newer.jpg"
    raw1 = b"\x89PNG\r\n\x1a\nold"
    raw2 = b"\xff\xd8\xff\xe0new"
    img1.write_bytes(raw1)
    img2.write_bytes(raw2)
    os.utime(img1, (1000, 1000))
    os.utime(img2, (2000, 2000))

    outputs = []
    app = object.__new__(NexusApplication)
    app._pending_images = ()
    app.output = outputs.append
    app._scan_recent_images = lambda limit=10: NexusApplication._scan_recent_images(
        app, limit=limit, extra_dirs=[tmp_path]
    )

    app._image_command(())
    assert "Tidak ada gambar aktif" in outputs[-1]

    app._image_command(("list",))
    rendered = "\n".join(outputs)
    assert "[1] newer.jpg" in rendered
    assert "generated" in rendered
    assert "[2] older.png" in rendered

    app._image_command(("2",))
    assert app._pending_images == (("image/png", base64.b64encode(raw1).decode("ascii")),)

    app._image_command(("last",))
    assert app._pending_images == (("image/jpeg", base64.b64encode(raw2).decode("ascii")),)

    monkeypatch.setattr("shutil.which", lambda name: None)
    app._image_command(("open", "1"))
    assert "termux-open tidak tersedia" in outputs[-1]

    app._image_command(("99",))
    assert "tidak valid" in outputs[-1]

    app._image_command(("clear",))
    assert app._pending_images == ()


def test_cli_image_command_blocks_path_outside_storage(tmp_path):
    from types import SimpleNamespace

    storage_dir = tmp_path / "storage"
    storage_dir.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"\x89PNG\r\n\x1a\nout")
    inside = storage_dir / "inside.png"
    inside.write_bytes(b"\x89PNG\r\n\x1a\nin")

    outputs = []
    app = object.__new__(NexusApplication)
    app._pending_images = ()
    app.output = outputs.append
    app.file_storage = SimpleNamespace(root_dir=storage_dir)
    app._scan_recent_images = lambda limit=100: []

    assert app._resolve_image_target(str(outside)) is None
    assert "dibatasi" in outputs[-1]

    resolved_in = app._resolve_image_target(str(inside))
    assert resolved_in == inside.resolve()
