import socket
import sys
from pathlib import Path

import pytest

from cyhoedduss.app import NexusApplication
from cyhoedduss.errors import ValidationError
from cyhoedduss.storage.file_storage import FileStorageManager
from cyhoedduss.web_search import _is_safe_public_url


def test_sandbox_blocks_os_open_write_outside_storage(tmp_path: Path):
    storage = FileStorageManager(tmp_path / "storage")
    storage.ensure_ready()
    lib_dir = Path(sys.prefix) / "lib"
    script = (
        "import os, sys\n"
        "target = os.path.join(sys.prefix, 'lib', '__cy_test_escape.txt')\n"
        "fd = os.open(target, os.O_WRONLY | os.O_CREAT, 0o600)\n"
        "os.write(fd, b'pwn')\n"
        "os.close(fd)\n"
    )
    storage.write_for_agent("escape.py", script)
    pending = storage.prepare_python_run("escape.py")
    res = storage.execute_prepared_python(pending)
    assert res["returncode"] != 0
    assert "PermissionError" in res["stderr"]
    assert not (lib_dir / "__cy_test_escape.txt").exists()


def test_sandbox_blocks_outside_listdir_and_symlink(tmp_path: Path):
    storage = FileStorageManager(tmp_path / "storage")
    storage.ensure_ready()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("rahasia", encoding="utf-8")

    storage.write_for_agent(
        "enum.py",
        "import os\nprint(os.listdir(os.path.join(os.path.dirname(os.getcwd()), 'outside')))\n",
    )
    res_enum = storage.execute_prepared_python(storage.prepare_python_run("enum.py"))
    assert res_enum["returncode"] != 0
    assert "PermissionError" in res_enum["stderr"]

    storage.write_for_agent(
        "sym.py",
        "import os\nos.symlink(os.path.join(os.path.dirname(os.getcwd()), 'outside', 'secret.txt'), 'link.txt')\n",
    )
    res_sym = storage.execute_prepared_python(storage.prepare_python_run("sym.py"))
    assert res_sym["returncode"] != 0
    assert "PermissionError" in res_sym["stderr"]


def test_ssrf_blocks_dns_resolving_to_private_ip(monkeypatch):
    def fake_getaddrinfo(host, *_args, **_kwargs):
        if host == "rebind.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 0))]
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    assert _is_safe_public_url("https://rebind.example/secret") is False
    assert _is_safe_public_url("https://user:pass@public.example/") is False
    assert _is_safe_public_url("https://public.example/docs") is True


def test_move_item_blocks_directory_containing_cyenc(tmp_path: Path):
    storage = FileStorageManager(tmp_path / "storage")
    storage.create_dir("vault_box")
    (storage.root_dir / "vault_box" / "secret.cyenc").write_bytes(b"CYENC1dummy")
    with pytest.raises(ValidationError, match="cyenc"):
        storage.move_item("vault_box", "moved_box")


def test_scheduler_registry_disables_python_exec(tmp_path: Path):
    app = NexusApplication(
        config=None,
        output=lambda *_: None,
    )
    reg_main = app._build_agent_registry()
    reg_sched = app._build_agent_registry(allow_python_exec=False)
    assert reg_main.get("run_storage_python") is not None
    assert reg_sched.get("run_storage_python") is None
