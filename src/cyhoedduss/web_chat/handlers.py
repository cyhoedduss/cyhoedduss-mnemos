"""Authenticated, loopback-only HTTP handlers for CYHOEDDUSS Web Chat."""

import html
import json
import mimetypes
import secrets
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from http.server import BaseHTTPRequestHandler

from ..commands import CommandProcessor
from ..errors import ValidationError
from ..storage.file_storage import CHUNK_SIZE


MAX_BODY_SIZE = 16384
MAX_MESSAGE_LENGTH = 4096


def create_handler(token, static_dir, ui=None, session=None, provider_label=None, suggestions=None, file_storage=None):
    """Create a handler bound to one authenticated local chat session."""

    if not isinstance(token, str) or not token:
        raise ValueError("A session token is required.")

    root = Path(static_dir).resolve()

    class WebChatHandler(BaseHTTPRequestHandler):
        server_version = "CYHOEDDUSS-WebChat"
        sys_version = ""

        STATIC_FILES = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/static/index.html": ("index.html", "text/html; charset=utf-8"),
            "/static/style.css": ("style.css", "text/css; charset=utf-8"),
            "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
        }

        def log_message(self, format, *args):
            # Request paths may contain the session token.
            pass

        def _security_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self'; "
                "connect-src 'self'; "
                "img-src 'self' data:; "
                "object-src 'none'; "
                "base-uri 'none'; "
                "frame-ancestors 'none'",
            )

        def _reply(self, status, body=b"", content_type="text/plain; charset=utf-8"):
            self.send_response(status)
            self._security_headers()
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()

            if body and self.command != "HEAD":
                self.wfile.write(body)

        def _reply_json(self, status, payload):
            body = json.dumps(
                payload,
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")

            self._reply(
                status,
                body,
                "application/json; charset=utf-8",
            )

        def _authorized(self, require_origin=False):
            try:
                parsed = urlsplit(self.path)
                query = parse_qs(
                    parsed.query,
                    keep_blank_values=True,
                    strict_parsing=True,
                )

                supplied = query.get("token", [])
                if len(query) != 1 or len(supplied) != 1:
                    return False

                if not secrets.compare_digest(supplied[0], token):
                    return False

                host, port = self.server.server_address[:2]
                expected_host = f"{host}:{port}"
                expected_origin = f"http://{expected_host}"

                if host != "127.0.0.1":
                    return False

                if self.headers.get("Host") != expected_host:
                    return False

                origin = self.headers.get("Origin")

                if require_origin and origin != expected_origin:
                    return False

                if origin is not None and origin != expected_origin:
                    return False

                return True
            except (ValueError, TypeError):
                return False

        def _serve_static(self):
            try:
                parsed_path = unquote(urlsplit(self.path).path)
            except ValueError:
                self._reply(400, b"Bad request")
                return

            entry = self.STATIC_FILES.get(parsed_path)
            if entry is None:
                self._reply(404, b"Not found")
                return

            filename, content_type = entry
            candidate = root / filename

            try:
                if candidate.is_symlink():
                    self._reply(404, b"Not found")
                    return

                resolved = candidate.resolve(strict=True)

                if resolved.parent != root or not resolved.is_file():
                    self._reply(404, b"Not found")
                    return

                body = resolved.read_bytes()

                if filename == "index.html":
                    body = body.replace(
                        b"__SESSION_TOKEN__",
                        token.encode("ascii"),
                    )
                    safe_label = html.escape(
                        str(provider_label or ""),
                        quote=True,
                    ).encode("utf-8")
                    body = body.replace(
                        b"__PROVIDER_LABEL__",
                        safe_label,
                    )
            except (OSError, RuntimeError, UnicodeError):
                self._reply(404, b"Not found")
                return

            self._reply(200, body, content_type)

        def _read_body(self):
            if self.headers.get("Transfer-Encoding") is not None:
                return None, "unsupported_transfer_encoding"

            lengths = self.headers.get_all("Content-Length", [])

            if len(lengths) != 1:
                return None, "invalid_content_length"

            try:
                length = int(lengths[0])
            except (ValueError, TypeError):
                return None, "invalid_content_length"

            if length < 1 or length > MAX_BODY_SIZE:
                return None, "invalid_body_size"

            if self.headers.get_content_type() != "application/json":
                return None, "invalid_content_type"

            try:
                raw = self.rfile.read(length)
                if len(raw) != length:
                    return None, "incomplete_body"

                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, "invalid_json"

            return payload, None

        def _post_message(self):
            if ui is None or session is None:
                self._reply_json(503, {"error": "session_unavailable"})
                return

            payload, error = self._read_body()

            if error:
                self._reply_json(400, {"error": error})
                return

            if not isinstance(payload, dict) or set(payload) != {"message"}:
                self._reply_json(400, {"error": "invalid_message_payload"})
                return

            message = payload["message"]

            if not isinstance(message, str):
                self._reply_json(400, {"error": "invalid_message"})
                return

            if not message.strip() or len(message) > MAX_MESSAGE_LENGTH:
                self._reply_json(400, {"error": "invalid_message"})
                return

            try:
                accepted = session.submit(message, timeout=None)
            except Exception:
                self._reply_json(500, {"error": "message_processing_failed"})
                return

            if not accepted:
                if session.exit_requested:
                    self._reply_json(410, {"error": "session_closing"})
                else:
                    self._reply_json(429, {"error": "session_busy"})
                return

            self._reply_json(200, {"ok": True})

        def _get_events(self):
            if ui is None:
                self._reply_json(503, {"error": "session_unavailable"})
                return

            try:
                events = ui.drain(limit=100)
            except Exception:
                self._reply_json(500, {"error": "event_read_failed"})
                return

            self._reply_json(200, {"events": events})

        def _get_commands(self):
            try:
                commands = (
                    list(suggestions)
                    if suggestions is not None
                    else CommandProcessor.completion_commands()
                )
            except Exception:
                self._reply_json(500, {"error": "commands_unavailable"})
                return

            self._reply_json(200, {"commands": commands})

        def _post_exit(self):
            if session is None:
                self._reply_json(503, {"error": "session_unavailable"})
                return

            if self.headers.get("Transfer-Encoding") is not None:
                self._reply_json(400, {"error": "invalid_body"})
                return

            lengths = self.headers.get_all("Content-Length", [])

            if len(lengths) > 1:
                self._reply_json(400, {"error": "invalid_body"})
                return

            if lengths:
                try:
                    if int(lengths[0]) != 0:
                        self._reply_json(400, {"error": "invalid_body"})
                        return
                except (ValueError, TypeError):
                    self._reply_json(400, {"error": "invalid_body"})
                    return

            if not session.request_exit():
                self._reply_json(410, {"error": "session_closed"})
                return

            self._reply_json(200, {"ok": True})

        def _get_storage_list(self):
            if file_storage is None:
                self._reply_json(503, {"error": "storage_unavailable"})
                return
            try:
                files = file_storage.list_files()
            except ValidationError as exc:
                self._reply_json(400, {"error": str(exc)})
                return
            self._reply_json(200, {"storage_dir": str(file_storage.root_dir), "max_file_bytes": file_storage.max_file_bytes, "files": files})

        def _get_storage_download(self, filename):
            if file_storage is None:
                self._reply_json(503, {"error": "storage_unavailable"})
                return
            try:
                target = file_storage.resolve_file(filename)
            except ValidationError as exc:
                self._reply_json(404, {"error": str(exc)})
                return
            ctype, _ = mimetypes.guess_type(target.name)
            safe_name = target.name.replace('"', "")
            self.send_response(200)
            self._security_headers()
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(target.stat().st_size))
            self.send_header("Content-Disposition", f'attachment; filename="{safe_name}"')
            self.end_headers()
            with target.open("rb") as handle:
                while True:
                    chunk = handle.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    self.wfile.write(chunk)

        def _post_storage_upload(self):
            if file_storage is None:
                self._reply_json(503, {"error": "storage_unavailable"})
                return
            raw_name = self.headers.get("X-Filename", "").strip()
            if not raw_name:
                self._reply_json(400, {"error": "Header X-Filename wajib diisi."})
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._reply_json(400, {"error": "Content-Length tidak valid."})
                return
            if content_length <= 0:
                self._reply_json(400, {"error": "File kosong tidak dapat diunggah."})
                return
            try:
                saved = file_storage.save_stream(unquote(raw_name), self.rfile, content_length=content_length)
            except ValidationError as exc:
                self._reply_json(400, {"error": str(exc)})
                return
            self._reply_json(200, {"ok": True, "file": saved})

        def do_GET(self):
            if not self._authorized():
                self._reply(403, b"Forbidden")
                return

            path = urlsplit(self.path).path

            if path == "/api/events":
                self._get_events()
                return

            if path == "/api/commands":
                self._get_commands()
                return

            if path == "/api/storage":
                self._get_storage_list()
                return

            if path.startswith("/api/storage/download/"):
                self._get_storage_download(unquote(path[len("/api/storage/download/"):]))
                return

            self._serve_static()

        def do_HEAD(self):
            if not self._authorized():
                self._reply(403)
                return

            self._serve_static()

        def do_POST(self):
            if not self._authorized(require_origin=True):
                self._reply_json(403, {"error": "forbidden"})
                return

            path = urlsplit(self.path).path

            if path == "/api/message":
                self._post_message()
                return

            if path == "/api/exit":
                self._post_exit()
                return

            if path == "/api/storage/upload":
                self._post_storage_upload()
                return

            self._reply_json(404, {"error": "not_found"})

        def do_PUT(self):
            self._reply(405, b"Method not allowed")

        def do_DELETE(self):
            self._reply(405, b"Method not allowed")

        def do_PATCH(self):
            self._reply(405, b"Method not allowed")

    return WebChatHandler
