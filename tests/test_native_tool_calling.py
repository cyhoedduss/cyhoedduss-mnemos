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


if __name__ == "__main__":
    unittest.main()
