"""Standalone DeepSeek Web adapter using HTTPX and a local PoW solver."""

import asyncio
import base64
import json
import os
import shutil
from importlib.resources import files
from typing import Any

import httpx

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse
from .base import ProviderAdapter
from .transport import create_secure_ssl_context


class DeepSeekWebProviderAdapter(ProviderAdapter):
    provider_id = "deepseek_web"
    requires_credentials = True
    credential_type = "deepseek_web"
    timeout_seconds = 120
    max_response_bytes = 1_000_000
    base_url = "https://chat.deepseek.com"

    _USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/133.0.0.0 Safari/537.36"
    )

    def __init__(self, httpx_transport=None, runtime=None):
        self._httpx_transport = httpx_transport
        self._runtime = runtime
        self._sessions = {}
        self._lock = asyncio.Lock()
        self.search_enabled = True
        self.thinking_enabled = True

    async def send(self, request):
        raise ProviderError(
            "DeepSeek Web requires credentials stored in the Vault."
        )

    @staticmethod
    def _validate(request, credential):
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid DeepSeek Web request.")

        if request.model != "deepseek-web":
            raise ProviderError("Unsupported DeepSeek Web model.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 8192
            or any(c in credential for c in "\x00\r\n")
        ):
            raise ProviderError(
                "DeepSeek Web credentials are unavailable."
            )

    def _headers(self, token, accept="application/json"):
        return {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": accept,
            "Origin": self.base_url,
            "Referer": self.base_url + "/",
            "User-Agent": self._USER_AGENT,
            "x-app-version": "20241129.0",
        }

    async def _json_post(self, client, path, token, payload):
        try:
            response = await client.post(
                self.base_url + path,
                headers=self._headers(token),
                json=payload,
            )
        except Exception:
            raise ProviderError(
                "DeepSeek Web connection failed."
            ) from None

        if not 200 <= response.status_code < 300:
            raise ProviderError(
                f"DeepSeek Web returned HTTP {response.status_code}."
            )

        if len(response.content) > self.max_response_bytes:
            raise ProviderError(
                "DeepSeek Web response exceeds the size limit."
            )

        try:
            data = response.json()
        except (ValueError, UnicodeError):
            raise ProviderError(
                "DeepSeek Web returned invalid JSON."
            ) from None

        if not isinstance(data, dict):
            raise ProviderError("Invalid DeepSeek Web response.")

        return data

    async def _json_get(self, client, path, token, params=None):
        try:
            response = await client.get(
                self.base_url + path,
                headers=self._headers(token),
                params=params,
            )
        except Exception:
            raise ProviderError(
                "DeepSeek Web connection failed."
            ) from None

        if not 200 <= response.status_code < 300:
            raise ProviderError(
                f"DeepSeek Web returned HTTP {response.status_code}."
            )

        if len(response.content) > self.max_response_bytes:
            raise ProviderError(
                "DeepSeek Web response exceeds the size limit."
            )

        try:
            data = response.json()
        except (ValueError, UnicodeError):
            raise ProviderError(
                "DeepSeek Web returned invalid JSON."
            ) from None

        if not isinstance(data, dict):
            raise ProviderError("Invalid DeepSeek Web response.")

        return data

    def _apply_configured_url(self):
        configured_url = (
            os.environ.get("DEEPSEEK_WEB_URL")
            or os.environ.get("DEEPSEEK_WEB_BASE_URL")
        )
        if configured_url:
            if not configured_url.startswith("https://"):
                raise ProviderError("Invalid DeepSeek Web URL.")
            self.base_url = configured_url.rstrip("/")

    @staticmethod
    def _validate_credential(credential):
        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 8192
            or any(c in credential for c in "\x00\r\n")
        ):
            raise ProviderError(
                "DeepSeek Web credentials are unavailable."
            )

    def bind_remote_session(
        self,
        conversation_key,
        session_id,
        parent_message_id=None,
        title="",
    ):
        key = conversation_key or "__default__"
        self._sessions[key] = {
            "id": session_id,
            "parent": parent_message_id,
            "title": title if isinstance(title, str) else "",
        }

    def clear_remote_session(self, conversation_key="__default__"):
        key = conversation_key or "__default__"
        self._sessions.pop(key, None)

    def get_active_session(self, conversation_key="__default__"):
        key = conversation_key or "__default__"
        return self._sessions.get(key)

    async def list_sessions(self, credential, count=20):
        self._validate_credential(credential)
        self._apply_configured_url()

        async with self._lock:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                data = await self._json_get(
                    client,
                    "/api/v0/chat_session/fetch_page",
                    credential,
                    params={"lte_cursor.pinned": "false"},
                )

        biz = (
            data.get("data", {}).get("biz_data", {})
            if isinstance(data.get("data"), dict)
            else {}
        )
        raw_sessions = (
            biz.get("chat_sessions")
            or biz.get("sessions")
            or (
                data.get("data", {}).get("chat_sessions")
                if isinstance(data.get("data"), dict)
                else None
            )
            or []
        )
        if not isinstance(raw_sessions, list):
            raise ProviderError("Invalid DeepSeek Web session list.")

        sessions = []
        for item in raw_sessions[:count]:
            if not isinstance(item, dict):
                continue
            sid = item.get("id")
            if not isinstance(sid, str) or not sid:
                continue
            sessions.append({
                "id": sid,
                "title": (
                    item.get("title")
                    if isinstance(item.get("title"), str) and item.get("title").strip()
                    else "Tanpa judul"
                ),
                "updated_at": item.get("updated_at"),
                "pinned": bool(item.get("pinned", False)),
            })
        return sessions

    async def get_session_history(self, credential, session_id):
        self._validate_credential(credential)
        if not isinstance(session_id, str) or not session_id.strip():
            raise ProviderError("Invalid DeepSeek Web session ID.")
        self._apply_configured_url()

        async with self._lock:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                data = await self._json_get(
                    client,
                    "/api/v0/chat/history_messages",
                    credential,
                    params={"chat_session_id": session_id.strip()},
                )

        biz = (
            data.get("data", {}).get("biz_data", {})
            if isinstance(data.get("data"), dict)
            else {}
        )
        raw_messages = (
            biz.get("chat_messages")
            or biz.get("messages")
            or (
                data.get("data", {}).get("chat_messages")
                if isinstance(data.get("data"), dict)
                else None
            )
            or []
        )
        if not isinstance(raw_messages, list):
            raise ProviderError("Invalid DeepSeek Web session history.")

        messages = []
        last_message_id = None
        for item in raw_messages:
            if not isinstance(item, dict):
                continue
            msg_id = item.get("message_id") or item.get("id")
            if isinstance(msg_id, (str, int)) and not isinstance(msg_id, bool):
                last_message_id = msg_id
            role = item.get("role")
            if not isinstance(role, str) or not role:
                role = "user"
            content = item.get("content")
            if not isinstance(content, str):
                fragments = item.get("fragments")
                if isinstance(fragments, list):
                    content = self._fragments_text(fragments)
                else:
                    content = ""
            messages.append({
                "id": msg_id,
                "role": role.lower(),
                "content": content.strip(),
            })

        return messages, last_message_id

    async def delete_session(self, credential, session_id):
        self._validate_credential(credential)
        if not isinstance(session_id, str) or not session_id.strip():
            raise ProviderError("Invalid DeepSeek Web session ID.")
        self._apply_configured_url()

        sid = session_id.strip()
        async with self._lock:
            async with httpx.AsyncClient(
                verify=create_secure_ssl_context(),
                transport=self._httpx_transport,
                timeout=self.timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                data = await self._json_post(
                    client,
                    "/api/v0/chat_session/delete",
                    credential,
                    {"chat_session_id": sid},
                )

        if isinstance(data, dict) and data.get("code") not in (0, None):
            raise ProviderError(
                "DeepSeek Web failed to delete session."
            )

        for key, value in list(self._sessions.items()):
            if isinstance(value, dict) and value.get("id") == sid:
                self._sessions.pop(key, None)

        return True

    @staticmethod
    def _session_id(data):
        try:
            biz = data["data"]["biz_data"]
            session = biz.get("chat_session", {})
            value = session.get("id") or biz.get("id")
            if isinstance(value, str) and value:
                return value
        except (KeyError, TypeError, AttributeError):
            pass

        raise ProviderError(
            "DeepSeek Web could not create a chat session."
        )

    async def _solve_pow(self, challenge):
        runtime = self._runtime or shutil.which("node")
        if not runtime:
            raise ProviderError(
                "DeepSeek Web requires Node.js for its PoW solver."
            )

        try:
            wasm = files("cyhoedduss.providers").joinpath(
                "deepseek_web_pow.wasm"
            ).read_bytes()
        except Exception:
            raise ProviderError(
                "DeepSeek Web PoW asset is unavailable."
            ) from None

        if not wasm or len(wasm) > 1_000_000:
            raise ProviderError("Invalid DeepSeek Web PoW asset.")

        salt = challenge.get("salt", "")
        expire_at = challenge.get("expire_at")
        difficulty = challenge.get("difficulty", 150000)
        challenge_value = challenge.get("challenge", "")

        if (
            not isinstance(salt, str)
            or not isinstance(challenge_value, str)
            or not challenge_value
            or isinstance(expire_at, bool)
            or not isinstance(expire_at, int)
            or isinstance(difficulty, bool)
            or not isinstance(difficulty, (int, float))
        ):
            raise ProviderError("Invalid DeepSeek Web PoW challenge.")

        prefix = f"{salt}_{expire_at}_"

        script = r"""
const chunks = [];
process.stdin.on("data", c => chunks.push(c));
process.stdin.on("end", async () => {
  try {
    const wasm = Buffer.concat(chunks);
    const result = await WebAssembly.instantiate(wasm, {
      __wbindgen_placeholder__: {}
    });
    const exp = result.instance.exports;
    const enc = new TextEncoder();

    function pass(s) {
      const b = enc.encode(s);
      const p = exp.__wbindgen_export_0(b.length, 1);
      new Uint8Array(exp.memory.buffer).set(b, p);
      return [p, b.length];
    }

    const [cp, cl] = pass(process.env.DS_CHALLENGE || "");
    const [pp, pl] = pass(process.env.DS_PREFIX || "");
    const rp = exp.__wbindgen_add_to_stack_pointer(-16);

    exp.wasm_solve(
      rp, cp, cl, pp, pl,
      Number(process.env.DS_DIFFICULTY || "0")
    );

    const answer = new Float64Array(exp.memory.buffer, rp + 8, 1)[0];
    if (!Number.isFinite(answer) || answer < 0) throw Error();
    process.stdout.write(String(Math.round(answer)));
  } catch (_) {
    process.exitCode = 1;
  }
});
"""

        env = {
            "PATH": os.environ.get("PATH", ""),
            "DS_CHALLENGE": challenge_value,
            "DS_PREFIX": prefix,
            "DS_DIFFICULTY": str(difficulty),
        }

        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                runtime,
                "-e",
                script,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
            )
            output, _ = await asyncio.wait_for(
                process.communicate(wasm),
                timeout=10,
            )
        except asyncio.TimeoutError:
            if process and process.returncode is None:
                process.kill()
                await process.communicate()
            raise ProviderError(
                "DeepSeek Web PoW solver timed out."
            ) from None
        except asyncio.CancelledError:
            if process and process.returncode is None:
                process.kill()
                await process.communicate()
            raise
        except Exception:
            raise ProviderError(
                "DeepSeek Web PoW solver failed."
            ) from None

        if process.returncode != 0:
            raise ProviderError("DeepSeek Web PoW solver failed.")

        try:
            answer = int(output.decode("ascii").strip())
        except (ValueError, UnicodeError):
            raise ProviderError(
                "DeepSeek Web PoW solver returned an invalid result."
            ) from None

        if answer < 0:
            raise ProviderError("Invalid DeepSeek Web PoW answer.")

        return answer

    async def _pow_header(self, client, token):
        data = await self._json_post(
            client,
            "/api/v0/chat/create_pow_challenge",
            token,
            {"target_path": "/api/v0/chat/completion"},
        )

        try:
            challenge = data["data"]["biz_data"]["challenge"]
            if challenge["algorithm"] != "DeepSeekHashV1":
                raise ValueError()
        except (KeyError, TypeError, ValueError):
            raise ProviderError(
                "DeepSeek Web returned an unsupported PoW challenge."
            ) from None

        answer = await self._solve_pow(challenge)

        payload = {
            "algorithm": challenge["algorithm"],
            "challenge": challenge["challenge"],
            "salt": challenge.get("salt", ""),
            "answer": answer,
            "signature": challenge.get("signature", ""),
            "target_path": challenge.get(
                "target_path", "/api/v0/chat/completion"
            ),
        }

        return base64.b64encode(
            json.dumps(payload, separators=(",", ":")).encode("utf-8")
        ).decode("ascii")

    @staticmethod
    def _message_id(event):
        if not isinstance(event, dict):
            return None

        value = event.get("response_message_id")
        if value is None:
            value = (
                event.get("v", {})
                .get("response", {})
                .get("message_id")
                if isinstance(event.get("v"), dict)
                else None
            )

        if isinstance(value, (str, int)) and not isinstance(value, bool):
            return value
        return None

    @staticmethod
    def _is_response_fragment(item):
        if not isinstance(item, dict):
            return False
        frag_type = item.get("type")
        if frag_type is None:
            return True
        return isinstance(frag_type, str) and frag_type.upper() == "RESPONSE"

    @classmethod
    def _fragments_text(cls, fragments):
        if not isinstance(fragments, list):
            return ""
        return "".join(
            item.get("content", "")
            for item in fragments
            if cls._is_response_fragment(item)
            and isinstance(item.get("content", ""), str)
        )

    @classmethod
    def _event_text(cls, event):
        if not isinstance(event, dict):
            return ""

        choices = event.get("choices")
        if isinstance(choices, list) and choices:
            try:
                content = choices[0]["delta"]["content"]
                if isinstance(content, str):
                    return content
            except (KeyError, TypeError, IndexError):
                pass

        value = event.get("v")
        path = event.get("p", "")

        if isinstance(path, str) and (
            "thinking" in path.lower()
            or "reasoning" in path.lower()
            or "search" in path.lower()
        ):
            return ""

        if isinstance(value, str):
            if not path or path.endswith("content"):
                return value
            return ""

        if isinstance(value, dict):
            response = value.get("response")
            if isinstance(response, dict):
                fragments = response.get("fragments")
                if isinstance(fragments, list):
                    return cls._fragments_text(fragments)
                content = response.get("content")
                if isinstance(content, str):
                    return content

            fragments = value.get("fragments")
            if isinstance(fragments, list):
                return cls._fragments_text(fragments)

            content = value.get("content")
            if isinstance(content, str) and (
                path.startswith("response") or not path
            ):
                if cls._is_response_fragment(value):
                    return content

        if isinstance(value, list) and (
            path.endswith("fragments") or not path
        ):
            return cls._fragments_text(value)

        return ""

    @staticmethod
    def _format_prompt(message):
        return (
            "[Jawab selalu dalam Bahasa Indonesia yang jelas dan alami, "
            "kecuali jika pengguna secara eksplisit meminta bahasa lain.]\n\n"
            + message
        )

    async def _completion(
        self, client, token, session_id, parent_id, request, on_chunk
    ):
        pow_header = await self._pow_header(client, token)

        body = {
            "chat_session_id": session_id,
            "parent_message_id": parent_id,
            "prompt": self._format_prompt(request.message),
            "ref_file_ids": [],
            "thinking_enabled": self.thinking_enabled,
            "search_enabled": self.search_enabled,
        }

        headers = self._headers(token, "text/event-stream")
        headers["x-ds-pow-response"] = pow_header

        text_parts = []
        last_emitted = ""
        response_message_id = None
        total = 0
        data_lines = []
        fragment_types = {}
        last_fragment_index = -1
        current_path = None
        current_op = None
        has_seen_typed_fragment = False

        def emit_delta(delta):
            nonlocal last_emitted
            if not delta:
                return
            text_parts.append(delta)
            last_emitted += delta
            on_chunk(delta)

        def emit_snapshot(snapshot):
            nonlocal last_emitted
            if not snapshot:
                return
            if snapshot == last_emitted or last_emitted.startswith(snapshot):
                return
            if snapshot.startswith(last_emitted):
                delta = snapshot[len(last_emitted):]
                last_emitted = snapshot
                if delta:
                    text_parts[:] = [snapshot]
                    on_chunk(delta)
            else:
                text_parts[:] = [snapshot]
                last_emitted = snapshot
                on_chunk(snapshot)

        def _fragment_index(path):
            prefix = "response/fragments/"
            if not isinstance(path, str) or not path.startswith(prefix):
                return None, None
            rest = path[len(prefix):]
            idx_str, _, field = rest.partition("/")
            try:
                idx = int(idx_str)
            except ValueError:
                return None, None
            if idx == -1:
                idx = last_fragment_index
            return idx, field

        def _record_fragment(item, idx=None):
            nonlocal last_fragment_index, has_seen_typed_fragment
            if not isinstance(item, dict):
                return None
            if idx is None:
                last_fragment_index += 1
                idx = last_fragment_index
            ftype = item.get("type")
            if isinstance(ftype, str) and ftype:
                fragment_types[idx] = ftype.upper()
                has_seen_typed_fragment = True
            else:
                fragment_types[idx] = None
            return idx

        def apply_patch(event):
            nonlocal last_fragment_index, response_message_id
            nonlocal current_path, current_op
            if not isinstance(event, dict):
                return

            raw_op = event.get("o")
            if isinstance(raw_op, str) and raw_op:
                op = raw_op.upper()
                if op != "BATCH":
                    current_op = op
            else:
                op = current_op

            has_explicit_path = "p" in event and isinstance(event.get("p"), str)
            if has_explicit_path:
                path = event["p"]
                current_path = path
            else:
                path = current_path or ""

            value = event.get("v")

            if op == "BATCH" and isinstance(value, list):
                for item in value:
                    if isinstance(item, dict):
                        apply_patch(item)
                return

            message_id = self._message_id(event)
            if message_id is not None:
                response_message_id = message_id

            if (
                not has_explicit_path
                and isinstance(value, str)
                and not event.get("choices")
                and has_seen_typed_fragment
            ):
                active_type = fragment_types.get(last_fragment_index)
                if active_type is not None and active_type != "RESPONSE":
                    return
                if isinstance(path, str) and (
                    "thinking" in path.lower()
                    or "reasoning" in path.lower()
                    or "search" in path.lower()
                ):
                    return
                emit_delta(value)
                return

            if isinstance(path, str) and path in (
                "response/fragments", "fragments"
            ) and isinstance(value, list):
                if op == "APPEND":
                    response_chunks = []
                    for item in value:
                        if not isinstance(item, dict):
                            continue
                        _record_fragment(item)
                        if self._is_response_fragment(item):
                            content = item.get("content")
                            if isinstance(content, str) and content:
                                response_chunks.append(content)
                    if response_chunks:
                        emit_delta("".join(response_chunks))
                else:
                    fragment_types.clear()
                    last_fragment_index = -1
                    response_chunks = []
                    for item in value:
                        if not isinstance(item, dict):
                            continue
                        _record_fragment(item)
                        if self._is_response_fragment(item):
                            content = item.get("content")
                            if isinstance(content, str) and content:
                                response_chunks.append(content)
                    if response_chunks:
                        emit_snapshot("".join(response_chunks))
                return

            if isinstance(value, dict) and isinstance(value.get("response"), dict):
                resp = value["response"]
                fragments = resp.get("fragments")
                if isinstance(fragments, list):
                    fragment_types.clear()
                    last_fragment_index = -1
                    for item in fragments:
                        if not isinstance(item, dict):
                            continue
                        _record_fragment(item)
                    snapshot = self._fragments_text(fragments)
                    if snapshot:
                        emit_snapshot(snapshot)
                    return

            idx, field = _fragment_index(path)
            if idx is not None:
                if field == "type" and isinstance(value, str):
                    fragment_types[idx] = value.upper()
                    return
                if field == "content" and isinstance(value, str):
                    ftype = fragment_types.get(idx)
                    if ftype is not None and ftype != "RESPONSE":
                        return
                    emit_delta(value)
                    return
                if field and field != "content":
                    return

            content = self._event_text(event)
            if not content:
                return

            if op == "APPEND" or (
                isinstance(event.get("choices"), list)
                and event.get("choices")
            ):
                emit_delta(content)
            elif isinstance(path, str) and path.endswith("content"):
                emit_delta(content)
            else:
                emit_snapshot(content)

        def process_event(raw):
            if raw == "[DONE]":
                return

            try:
                event = json.loads(raw)
            except (ValueError, TypeError):
                return

            if not isinstance(event, dict):
                return

            code = event.get("code", 0)
            if code not in (0, None):
                raise ProviderError(
                    "DeepSeek Web reported a provider-side error."
                )

            apply_patch(event)

        try:
            async with client.stream(
                "POST",
                self.base_url + "/api/v0/chat/completion",
                headers=headers,
                json=body,
            ) as response:
                if not 200 <= response.status_code < 300:
                    raise ProviderError(
                        f"DeepSeek Web returned HTTP {response.status_code}."
                    )

                async for line in response.aiter_lines():
                    total += len(line.encode("utf-8")) + 1
                    line = line.rstrip("\r\n")
                    if total > self.max_response_bytes:
                        raise ProviderError(
                            "DeepSeek Web response exceeds the size limit."
                        )

                    if line == "":
                        if data_lines:
                            process_event("\n".join(data_lines))
                            data_lines.clear()
                        continue

                    if line.startswith(":"):
                        continue

                    field, separator, value = line.partition(":")
                    if field == "data":
                        if separator and value.startswith(" "):
                            value = value[1:]
                        data_lines.append(value)

                if data_lines:
                    process_event("\n".join(data_lines))

        except ProviderError:
            raise
        except asyncio.CancelledError:
            raise
        except Exception:
            raise ProviderError(
                "DeepSeek Web streaming request failed."
            ) from None

        content = "".join(text_parts).strip()
        if not content:
            raise ProviderError(
                "DeepSeek Web returned an empty response."
            )

        return content, response_message_id

    async def _run(self, request, credential, on_chunk):
        self._validate(request, credential)

        if not callable(on_chunk):
            raise ProviderError("Invalid DeepSeek Web stream callback.")

        self._apply_configured_url()

        conversation_key = request.conversation_id or "__default__"

        async with self._lock:
            try:
                async with httpx.AsyncClient(
                    verify=create_secure_ssl_context(),
                    transport=self._httpx_transport,
                    timeout=self.timeout_seconds,
                    follow_redirects=False,
                    trust_env=False,
                ) as client:
                    session = self._sessions.get(conversation_key)

                    if session is None:
                        data = await self._json_post(
                            client,
                            "/api/v0/chat_session/create",
                            credential,
                            {"agent": "chat"},
                        )
                        session = {
                            "id": self._session_id(data),
                            "parent": None,
                        }

                    content, message_id = await self._completion(
                        client,
                        credential,
                        session["id"],
                        session["parent"],
                        request,
                        on_chunk,
                    )

                    if message_id is not None:
                        session["parent"] = message_id

                    self._sessions[conversation_key] = session

                    return ProviderResponse(
                        provider=self.provider_id,
                        model=request.model,
                        content=content,
                    )

            except ProviderError:
                raise
            except asyncio.CancelledError:
                raise
            except Exception:
                raise ProviderError(
                    "DeepSeek Web request failed."
                ) from None

    async def send_authenticated(self, request, credential):
        chunks = []
        return await self._run(
            request, credential, chunks.append
        )

    async def stream_authenticated(
        self, request, credential, on_chunk
    ):
        return await self._run(request, credential, on_chunk)
