"""Authenticated, loopback-only HTTP handlers for CYHOEDDUSS Web Chat."""

import time
import html
import json
import secrets
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from http.server import BaseHTTPRequestHandler

from .. import error_log
from ..commands import CommandProcessor


MAX_BODY_SIZE = 16384
MAX_MESSAGE_LENGTH = 4096
MAX_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_UPLOAD_BODY_SIZE = 22 * 1024 * 1024


def create_handler(token, static_dir, ui=None, session=None, provider_label=None, suggestions=None, get_state=None, apply_action=None, on_upload=None, get_file=None):
    """Create a handler bound to one authenticated local chat session."""

    if not isinstance(token, str) or not token:
        raise ValueError("A session token is required.")

    root = Path(static_dir).resolve()

    class WebChatHandler(BaseHTTPRequestHandler):
        server_version = "CYHOEDDUSS-WebChat"
        sys_version = ""
        timeout = 5

        STATIC_FILES = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/static/index.html": ("index.html", "text/html; charset=utf-8"),
            "/static/style.css": ("style.css", "text/css; charset=utf-8"),
            "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
            "/static/logo.jpg": ("logo.jpg", "image/jpeg"),
            "/favicon.ico": ("logo.jpg", "image/jpeg"),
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
            try:
                self.send_response(status)
                self._security_headers()
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()

                if body and self.command != "HEAD":
                    self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                return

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
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                return None, "client_disconnected"
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, "invalid_json"

            return payload, None

        def _post_client_error(self):
            # Batas laju: maksimal 20 laporan per menit per server.
            now = time.monotonic()
            recent = [t for t in getattr(self.server, "client_errors", []) if now - t < 60]
            if len(recent) >= 20:
                self._reply_json(429, {"error": "rate_limited"})
                return
            self.server.client_errors = recent + [now]
            payload, error = self._read_body()
            if error or not isinstance(payload, dict):
                self._reply_json(400, {"error": error or "invalid_payload"})
                return
            error_log.capture_client(payload)
            self._reply_json(200, {"ok": True})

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
            except Exception as exc:
                error_log.capture_error(exc, "web.message_processing_failed")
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
            except Exception as exc:
                error_log.capture_error(exc, "web.event_read_failed")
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
            except Exception as exc:
                error_log.capture_error(exc, "web.commands_unavailable")
                self._reply_json(500, {"error": "commands_unavailable"})
                return

            self._reply_json(200, {"commands": commands})

        def _get_state(self):
            if get_state is None:
                self._reply_json(503, {"error": "state_unavailable"})
                return

            try:
                state = get_state()
            except Exception as exc:
                error_log.capture_error(exc, "web.state_read_failed")
                self._reply_json(500, {"error": "state_read_failed"})
                return

            self._reply_json(200, state)

        def _post_confirm(self):
            target_ui = ui if ui is not None else getattr(self.server, "conversation_ui", None)
            if target_ui is None or not callable(getattr(target_ui, "resolve_confirm", None)):
                self._reply_json(503, {"error": "confirm_unavailable"})
                return

            payload, error = self._read_body()
            if error:
                self._reply_json(400, {"error": error})
                return

            if not isinstance(payload, dict) or not isinstance(payload.get("confirm_id"), str):
                self._reply_json(400, {"error": "invalid_confirm_payload"})
                return

            has_allow = isinstance(payload.get("allow"), bool)
            choice_raw = payload.get("choice")
            has_choice = isinstance(choice_raw, str) and bool(choice_raw.strip())
            if not has_allow and not has_choice:
                self._reply_json(400, {"error": "invalid_confirm_payload"})
                return

            confirm_id = payload["confirm_id"].strip()
            from ..permission_policy import PermissionChoice, normalize_choice_token
            parsed_choice = normalize_choice_token(choice_raw) if has_choice else None
            if has_choice and parsed_choice is None:
                self._reply_json(400, {"error": "invalid_confirm_payload"})
                return
            allowed = bool(payload["allow"]) if has_allow else (parsed_choice != PermissionChoice.DENY)
            try:
                ok = target_ui.resolve_confirm(confirm_id, allowed, choice=parsed_choice.value if parsed_choice else None)
            except TypeError:
                ok = target_ui.resolve_confirm(confirm_id, allowed)
            if not confirm_id or not ok:
                self._reply_json(404, {"error": "confirm_not_found"})
                return

            resp = {"ok": True, "confirm_id": confirm_id, "allowed": allowed}
            if parsed_choice is not None:
                resp["choice"] = parsed_choice.value
            self._reply_json(200, resp)

        def _post_undo(self):
            target_ui = ui if ui is not None else getattr(self.server, "conversation_ui", None)
            if target_ui is None or not callable(getattr(target_ui, "run_undo", None)):
                self._reply_json(503, {"error": "undo_unavailable"})
                return
            undo_id = None
            lengths = self.headers.get_all("Content-Length", [])
            if any(str(v).strip() not in ("0", "") for v in lengths):
                payload, error = self._read_body()
                if error:
                    self._reply_json(400, {"error": error})
                    return
                if isinstance(payload, dict) and payload.get("undo_id") is not None:
                    undo_id = str(payload.get("undo_id") or "").strip() or None
            try:
                result = target_ui.run_undo(undo_id)
            except Exception as exc:
                error_log.capture_error(exc, "web.undo_failed")
                self._reply_json(409, {"ok": False, "undone": False, "error": "undo_failed"})
                return
            if result is None:
                self._reply_json(503, {"error": "undo_unavailable"})
                return
            status_code = 200 if result.get("undone") or result.get("status") in ("empty", "stale") else 409
            self._reply_json(status_code, {"ok": bool(result.get("undone")), **result})

        def _post_action(self):
            if apply_action is None:
                self._reply_json(503, {"error": "action_unavailable"})
                return

            payload, error = self._read_body()
            if error:
                self._reply_json(400, {"error": error})
                return

            if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
                self._reply_json(400, {"error": "invalid_action_payload"})
                return

            try:
                result = apply_action(payload)
            except ValueError as exc:
                self._reply_json(400, {"error": str(exc) or "invalid_action"})
                return
            except Exception as exc:
                error_log.capture_error(exc, "web.action_failed")
                self._reply_json(500, {"error": "action_failed"})
                return

            self._reply_json(200, result)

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

        def _get_file(self, rel_name):
            if get_file is None:
                self._reply_json(404, {"error": "not_available"})
                return
            rel_name = unquote(str(rel_name or "")).strip()
            if not rel_name or ".." in rel_name or rel_name.startswith("/") or "\\" in rel_name:
                self._reply_json(400, {"error": "invalid_name"})
                return
            try:
                result = get_file(rel_name)
            except (ValueError, PermissionError):
                self._reply_json(400, {"error": "invalid_file"})
                return
            except FileNotFoundError:
                self._reply_json(404, {"error": "not_found"})
                return
            except OSError:
                self._reply_json(404, {"error": "not_found"})
                return
            if not result:
                self._reply_json(404, {"error": "not_found"})
                return
            data, content_type = result
            self._reply(200, data, content_type=content_type)

        def _post_upload(self):
            import base64
            if on_upload is None:
                self._reply_json(404, {"error": "not_available"})
                return
            if self.headers.get("Transfer-Encoding") is not None:
                self._reply_json(400, {"error": "unsupported_transfer_encoding"})
                return
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1:
                self._reply_json(400, {"error": "invalid_length"})
                return
            try:
                length = int(lengths[0])
            except (ValueError, TypeError):
                self._reply_json(400, {"error": "invalid_length"})
                return
            if length <= 0 or length > MAX_UPLOAD_BODY_SIZE:
                self._reply_json(413, {"error": "file_too_large"})
                return
            if self.headers.get_content_type() != "application/json":
                self._reply_json(400, {"error": "invalid_content_type"})
                return
            try:
                raw = self.rfile.read(length)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
                self._reply_json(400, {"error": "client_disconnected"})
                return
            if len(raw) != length:
                self._reply_json(400, {"error": "incomplete_body"})
                return
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._reply_json(400, {"error": "invalid_json"})
                return
            if not isinstance(payload, dict):
                self._reply_json(400, {"error": "invalid_payload"})
                return
            filename = str(payload.get("filename") or "").strip()
            mime_type = str(payload.get("mime_type") or "").strip().lower()
            data_b64 = str(payload.get("data_b64") or "").strip()
            if not filename or not data_b64:
                self._reply_json(400, {"error": "missing_fields"})
                return
            if "," in data_b64 and data_b64.startswith("data:"):
                data_b64 = data_b64.split(",", 1)[1]
            try:
                data = base64.b64decode(data_b64, validate=True)
            except Exception:
                self._reply_json(400, {"error": "invalid_base64"})
                return
            if not data:
                self._reply_json(400, {"error": "empty_file"})
                return
            if len(data) > MAX_UPLOAD_BYTES:
                self._reply_json(413, {"error": "file_too_large"})
                return
            try:
                result = on_upload(filename, mime_type, data)
            except ValueError as exc:
                self._reply_json(400, {"error": str(exc)})
                return
            except Exception as exc:
                error_log.capture_error(exc, "web.upload_failed")
                self._reply_json(500, {"error": "upload_failed"})
                return
            self._reply_json(200, result)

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

            if path == "/api/state":
                self._get_state()
                return

            if path.startswith("/api/file/"):
                self._get_file(path[len("/api/file/"):])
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

            if path == "/api/client-error":
                self._post_client_error()
                return

            if path == "/api/exit":
                self._post_exit()
                return

            if path == "/api/stop":
                target_ui = ui if ui is not None else getattr(self.server, "conversation_ui", None)
                cancelled = False
                if target_ui is not None:
                    if callable(getattr(target_ui, "request_cancel", None)):
                        try:
                            cancelled = bool(target_ui.request_cancel())
                        except Exception:
                            cancelled = False
                    if hasattr(target_ui, "stop_activity"):
                        target_ui.stop_activity()
                    if hasattr(target_ui, "finish_stream"):
                        target_ui.finish_stream()
                self._reply_json(200, {"ok": True, "stopped": True, "cancelled": cancelled})
                return

            if path == "/api/confirm":
                self._post_confirm()
                return

            if path == "/api/undo":
                self._post_undo()
                return

            if path == "/api/action":
                self._post_action()
                return

            if path == "/api/upload":
                self._post_upload()
                return

            self._reply_json(404, {"error": "not_found"})

        def do_PUT(self):
            self._reply(405, b"Method not allowed")

        def do_DELETE(self):
            self._reply(405, b"Method not allowed")

        def do_PATCH(self):
            self._reply(405, b"Method not allowed")

    return WebChatHandler
