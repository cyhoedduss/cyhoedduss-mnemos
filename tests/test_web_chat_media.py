import base64
import json
import threading
import urllib.error
import urllib.request
from http.server import HTTPServer
from cyhoedduss.web_chat.handlers import create_handler


def _start_server(tmp_path, on_upload=None, get_file=None):
    token = "test-token-123"
    handler = create_handler(token, tmp_path, on_upload=on_upload, get_file=get_file)
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}", token


def test_web_chat_upload_and_file_endpoints(tmp_path):
    captured = {}

    def on_upload(filename, mime_type, data):
        captured["upload"] = (filename, mime_type, data)
        return {"ok": True, "kind": "image", "name": filename, "size": len(data)}

    def get_file(rel_name):
        if rel_name == "generated/cat.jpg":
            return b"\xff\xd8\xff\xe0img", "image/jpeg"
        raise FileNotFoundError(rel_name)

    server, base, token = _start_server(tmp_path, on_upload=on_upload, get_file=get_file)
    try:
        # GET /api/file valid
        with urllib.request.urlopen(f"{base}/api/file/generated/cat.jpg?token={token}") as res:
            assert res.status == 200
            assert res.headers.get("Content-Type") == "image/jpeg"
            assert res.read() == b"\xff\xd8\xff\xe0img"

        # GET /api/file path traversal blocked
        try:
            urllib.request.urlopen(f"{base}/api/file/../secret.txt?token={token}")
            raise AssertionError("Harusnya 400")
        except urllib.error.HTTPError as err:
            assert err.code == 400

        # POST /api/upload valid
        body = json.dumps({
            "filename": "photo.png",
            "mime_type": "image/png",
            "data_b64": base64.b64encode(b"pngbytes").decode("ascii"),
        }).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/api/upload?token={token}",
            data=body,
            headers={"Content-Type": "application/json", "Origin": base},
            method="POST",
        )
        with urllib.request.urlopen(req) as res:
            assert res.status == 200
            data = json.loads(res.read().decode("utf-8"))
            assert data["ok"] is True
            assert data["kind"] == "image"
            assert captured["upload"] == ("photo.png", "image/png", b"pngbytes")
    finally:
        server.shutdown()
        server.server_close()


def test_web_chat_upload_validates_headers(tmp_path):
    from cyhoedduss.web_chat.server import LocalWebChatServer
    static_dir = tmp_path / "static"
    static_dir.mkdir()
    token = "test-token-hdr"
    handler = create_handler(
        token,
        static_dir,
        on_upload=lambda name, mime, data: {"ok": True, "kind": "file", "name": name},
    )
    server = LocalWebChatServer(handler, token=token)
    with server:
        host, port = server.address
        base = f"http://{host}:{port}"
        body = json.dumps({
            "filename": "note.txt",
            "mime_type": "text/plain",
            "data_b64": base64.b64encode(b"halo").decode("ascii"),
        }).encode("utf-8")

        req_ct = urllib.request.Request(
            f"{base}/api/upload?token={token}",
            data=body,
            headers={"Content-Type": "text/plain", "Origin": base},
            method="POST",
        )
        try:
            urllib.request.urlopen(req_ct)
            raise AssertionError("Harusnya 400 invalid_content_type")
        except urllib.error.HTTPError as err:
            assert err.code == 400

        # Reject Transfer-Encoding header (single raw sendall avoids Python 3.14 chunked BrokenPipeError race)
        import socket

        chunk = f"{len(body):x}\r\n".encode("ascii") + body + b"\r\n0\r\n\r\n"
        raw_req = (
            f"POST /api/upload?token={token} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            f"Content-Type: application/json\r\n"
            f"Origin: {base}\r\n"
            f"Transfer-Encoding: chunked\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("ascii") + chunk
        with socket.create_connection((host, port), timeout=5) as sock:
            sock.sendall(raw_req)
            chunks = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
        raw_resp = b"".join(chunks)
        status_line = raw_resp.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
        assert " 400 " in status_line, f"Harusnya 400, dapat: {status_line!r}"
