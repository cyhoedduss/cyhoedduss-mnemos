"""PowerBrain adapter through the official Termux tgpt executable."""

import asyncio
import shutil

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse
from .base import ProviderAdapter


class PowerBrainProviderAdapter(ProviderAdapter):
    provider_id = "powerbrain"
    requires_credentials = False
    timeout_seconds = 90

    @staticmethod
    async def _stop_process(process):
        if process is None or process.returncode is not None:
            return

        try:
            process.terminate()
        except ProcessLookupError:
            return
        except OSError:
            pass

        try:
            await asyncio.wait_for(process.wait(), timeout=2)
        except asyncio.TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()

    async def send(self, request: ProviderRequest) -> ProviderResponse:
        request.validate()

        if request.model != "gpt-5":
            raise ProviderError("PowerBrain hanya mendukung model gpt-5.")

        executable = shutil.which("tgpt")
        if not executable:
            raise ProviderError(
                "Perintah tgpt tidak ditemukan. "
                "Instal tgpt dari repositori resmi Termux terlebih dahulu."
            )

        prompt_parts = []

        if request.system_instruction:
            prompt_parts.append(
                "[CYHOEDDUSS SYSTEM INSTRUCTION]\n"
                + request.system_instruction
            )

        if request.persona_instruction:
            prompt_parts.append(
                "[CYHOEDDUSS PERSONA INSTRUCTION]\n"
                + request.persona_instruction
            )

        prompt_parts.append(request.message)
        prompt = "\n\n".join(prompt_parts)

        if len(prompt) > ProviderRequest.MAX_MESSAGE_LENGTH:
            raise ProviderError(
                "Prompt PowerBrain melebihi batas panjang yang diizinkan."
            )

        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                "--provider", "powerbrain",
                "--quiet",
                "--whole",
                "--model", request.model,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await asyncio.wait_for(
                process.communicate(prompt.encode("utf-8")),
                timeout=self.timeout_seconds,
            )

        except asyncio.TimeoutError as exc:
            await self._stop_process(process)
            raise ProviderError(
                "Permintaan PowerBrain melewati batas waktu."
            ) from exc

        except asyncio.CancelledError:
            await self._stop_process(process)
            raise

        except FileNotFoundError as exc:
            raise ProviderError(
                "Perintah tgpt tidak ditemukan. "
                "Instal tgpt dari repositori resmi Termux terlebih dahulu."
            ) from exc

        except (OSError, UnicodeError) as exc:
            await self._stop_process(process)
            raise ProviderError(
                "PowerBrain gagal dijalankan melalui tgpt."
            ) from exc

        if process.returncode != 0:
            raise ProviderError(
                "Permintaan PowerBrain gagal. Periksa koneksi dan "
                "status layanan tgpt, lalu coba kembali."
            )

        content = stdout.decode("utf-8", errors="replace").strip()
        if not content:
            raise ProviderError("PowerBrain mengembalikan respons kosong.")

        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=content,
        )
