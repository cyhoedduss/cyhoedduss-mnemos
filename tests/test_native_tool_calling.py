import asyncio
import unittest

from cyhoedduss.agent_loop import AgentLoopRunner, ToolRegistry, ToolSpec
from cyhoedduss.models import NativeToolCall, ProviderRequest, ProviderResponse
from cyhoedduss.providers.cloudflare import CloudflareCompatibility
from cyhoedduss.providers.gemini import GeminiCompatibility
from cyhoedduss.providers.groq import GroqCompatibility
from cyhoedduss.providers.openrouter import OpenRouterCompatibility
from cyhoedduss.providers.zai import ZaiCompatibility


class TestNativeToolCalling(unittest.TestCase):
    def setUp(self):
        self.tools = (
            {
                "name": "get_current_time",
                "description": "Ambil waktu lokal.",
                "parameters": {"type": "object", "properties": {}},
            },
            {
                "name": "read_storage_file",
                "description": "Baca file storage.",
                "parameters": {
                    "type": "object",
                    "properties": {"name": {"type": "string"}},
                    "required": ["name"],
                },
            },
        )

    def test_gemini_encode_and_decode_native_function_call(self):
        compat = GeminiCompatibility()
        req = ProviderRequest(message="Jam berapa?", model="gemini-3.1-flash-lite", tools=self.tools)
        payload = compat.encode_request(req)
        self.assertIn("tools", payload)
        decls = payload["tools"][0]["functionDeclarations"]
        self.assertEqual([d["name"] for d in decls], ["get_current_time", "read_storage_file"])

        raw = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "functionCall": {
                            "name": "read_storage_file",
                            "args": {"name": "catatan.md"},
                        }
                    }]
                }
            }]
        }
        resp = compat.decode_response(raw, req)
        self.assertEqual(resp.content, "")
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].name, "read_storage_file")
        self.assertEqual(resp.tool_calls[0].arguments, {"name": "catatan.md"})

    def test_openai_compatible_providers_encode_and_decode_tool_calls(self):
        cases = [
            ("groq", GroqCompatibility(), "llama-3.3-70b-versatile"),
            ("openrouter", OpenRouterCompatibility(), "qwen/qwen3-coder:free"),
            ("zai", ZaiCompatibility(), "glm-4.5-flash"),
            ("cloudflare", CloudflareCompatibility(), "@cf/zai-org/glm-4.7-flash"),
        ]
        for pid, compat, model in cases:
            req = ProviderRequest(message="Cek waktu", model=model, tools=self.tools)
            payload = compat.encode_request(req)
            self.assertEqual(payload["tool_choice"], "auto", pid)
            self.assertEqual(len(payload["tools"]), 2, pid)
            self.assertEqual(payload["tools"][0]["function"]["name"], "get_current_time", pid)

            raw = {
                "id": "req-1",
                "choices": [{
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": "call_abc",
                            "type": "function",
                            "function": {
                                "name": "read_storage_file",
                                "arguments": '{"name": "rencana.md"}',
                            },
                        }],
                    }
                }],
            }
            resp = compat.decode_response(raw, req)
            self.assertEqual(resp.provider, pid)
            self.assertEqual(resp.content, "")
            self.assertEqual(len(resp.tool_calls), 1)
            self.assertEqual(resp.tool_calls[0].name, "read_storage_file")
            self.assertEqual(resp.tool_calls[0].arguments, {"name": "rencana.md"})

    def test_agent_loop_executes_native_tool_calls_and_falls_back_to_json(self):
        reg = ToolRegistry()
        reg.register(ToolSpec(
            name="add_nums",
            description="Tambah dua angka",
            parameters={"type": "object", "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}}},
            handler=lambda args: args["a"] + args["b"],
        ))

        seen_tools = []
        calls = {"n": 0}

        async def fake_send(req: ProviderRequest) -> ProviderResponse:
            calls["n"] += 1
            seen_tools.append(req.tools)
            if calls["n"] == 1:
                return ProviderResponse(
                    provider="gemini",
                    model=req.model,
                    content="",
                    tool_calls=(NativeToolCall(name="add_nums", arguments={"a": 7, "b": 5}),),
                )
            self.assertIn("12", req.message)
            return ProviderResponse(
                provider="gemini",
                model=req.model,
                content="Hasilnya adalah 12.",
            )

        runner = AgentLoopRunner(fake_send, reg, max_steps=3, supports_native_tools=True)
        final = asyncio.run(runner.run(ProviderRequest(message="7 + 5?", model="m1")))
        self.assertEqual(final.content, "Hasilnya adalah 12.")
        self.assertEqual(len(seen_tools[0]), 1)
        self.assertEqual(seen_tools[0][0]["name"], "add_nums")


    def test_agent_loop_replays_thought_signatures_multi_step_only_when_present(self):
        reg = ToolRegistry()
        reg.register(ToolSpec(
            name="step_one",
            description="Langkah pertama",
            parameters={"type": "object", "properties": {}},
            handler=lambda args: "hasil_1",
        ))
        reg.register(ToolSpec(
            name="step_two",
            description="Langkah kedua",
            parameters={"type": "object", "properties": {"prev": {"type": "string"}}},
            handler=lambda args: f"hasil_2:{args['prev']}",
        ))

        seen_requests = []

        async def fake_send_signed(req: ProviderRequest) -> ProviderResponse:
            seen_requests.append(req)
            if len(seen_requests) == 1:
                return ProviderResponse(
                    provider="gemini",
                    model=req.model,
                    content="",
                    tool_calls=(
                        NativeToolCall(
                            name="step_one",
                            arguments={},
                            call_id="c1",
                            thought_signature="sig_A",
                        ),
                    ),
                )
            if len(seen_requests) == 2:
                return ProviderResponse(
                    provider="gemini",
                    model=req.model,
                    content="",
                    tool_calls=(
                        NativeToolCall(
                            name="step_two",
                            arguments={"prev": "hasil_1"},
                            call_id="c2",
                            thought_signature="sig_B",
                        ),
                    ),
                )
            return ProviderResponse(
                provider="gemini",
                model=req.model,
                content="Selesai berurutan.",
            )

        runner = AgentLoopRunner(fake_send_signed, reg, max_steps=4, supports_native_tools=True)
        final = asyncio.run(runner.run(ProviderRequest(message="Jalankan 2 langkah", model="gemini-helium")))
        self.assertEqual(final.content, "Selesai berurutan.")
        self.assertEqual(seen_requests[0].tool_history, ())
        self.assertEqual(seen_requests[1].message, "Jalankan 2 langkah")
        self.assertEqual(len(seen_requests[1].tool_history), 1)
        self.assertEqual(seen_requests[1].tool_history[0]["calls"][0]["thought_signature"], "sig_A")
        self.assertEqual(seen_requests[2].message, "Jalankan 2 langkah")
        self.assertEqual(len(seen_requests[2].tool_history), 2)
        self.assertEqual(seen_requests[2].tool_history[0]["calls"][0]["thought_signature"], "sig_A")
        self.assertEqual(seen_requests[2].tool_history[1]["calls"][0]["thought_signature"], "sig_B")

    def test_agent_loop_keeps_tool_history_empty_without_thought_signature(self):
        reg = ToolRegistry()
        reg.register(ToolSpec(
            name="ping",
            description="Ping",
            parameters={"type": "object", "properties": {}},
            handler=lambda args: "pong",
        ))
        seen_requests = []

        async def fake_send_unsigned(req: ProviderRequest) -> ProviderResponse:
            seen_requests.append(req)
            if len(seen_requests) == 1:
                return ProviderResponse(
                    provider="groq",
                    model=req.model,
                    content="",
                    tool_calls=(NativeToolCall(name="ping", arguments={}, call_id="c1"),),
                )
            return ProviderResponse(provider="groq", model=req.model, content="OK pong")

        runner = AgentLoopRunner(fake_send_unsigned, reg, max_steps=3, supports_native_tools=True)
        final = asyncio.run(runner.run(ProviderRequest(message="Tes ping", model="llama-3.3-70b-versatile")))
        self.assertEqual(final.content, "OK pong")
        self.assertEqual(seen_requests[1].tool_history, ())
        self.assertIn("pong", seen_requests[1].message)

if __name__ == "__main__":
    unittest.main()
