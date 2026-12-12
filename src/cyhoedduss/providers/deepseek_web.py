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
        self.search_enabled = False
        self.thinking_enabled = False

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
    def _event_text(event):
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

        if isinstance(value, str):
            if not path or path.endswith("content"):
                return value
            return ""

        if isinstance(value, dict):
            content = value.get("content")
            if isinstance(content, str) and (
                path.startswith("response") or not path
            ):
                return content

            response = value.get("response")
            if isinstance(response, dict):
                content = response.get("content")
                if isinstance(content, str):
                    return content
                fragments = response.get("fragments")
                if isinstance(fragments, list):
                    return "".join(
                        item.get("content", "")
                        for item in fragments
                        if isinstance(item, dict)
                        and isinstance(item.get("content", ""), str)
                    )

            fragments = value.get("fragments")
            if isinstance(fragments, list):
                return "".join(
                    item.get("content", "")
                    for item in fragments
                    if isinstance(item, dict)
                    and isinstance(item.get("content", ""), str)
                )

        if isinstance(value, list) and (
            path.endswith("fragments") or not path
        ):
            return "".join(
                item.get("content", "")
                for item in value
                if isinstance(item, dict)
                and isinstance(item.get("content", ""), str)
            )

        return ""

    async def _completion(
        self, client, token, session_id, parent_id, request, on_chunk
    ):
        pow_header = await self._pow_header(client, token)

        body = {
            "chat_session_id": session_id,
            "parent_message_id": parent_id,
            "prompt": request.message,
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

        def process_event(raw):
            nonlocal last_emitted, response_message_id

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

            message_id = self._message_id(event)
            if message_id is not None:
                response_message_id = message_id

            content = self._event_text(event)
            if not content:
                return

            # DeepSeek may send full fragment snapshots as well as deltas.
            # Emit only the suffix when a snapshot extends existing text.
            if content.startswith(last_emitted):
                delta = content[len(last_emitted):]
                last_emitted = content
                if delta:
                    text_parts[:] = [content]
                    on_chunk(delta)
            else:
                text_parts.append(content)
                last_emitted += content
                on_chunk(content)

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

        configured_url = (
            os.environ.get("DEEPSEEK_WEB_URL")
            or os.environ.get("DEEPSEEK_WEB_BASE_URL")
        )
        if configured_url:
            if not configured_url.startswith("https://"):
                raise ProviderError("Invalid DeepSeek Web URL.")
            self.base_url = configured_url.rstrip("/")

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
