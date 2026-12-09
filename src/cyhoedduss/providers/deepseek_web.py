"""DeepSeek Web adapter using the installed tgpt executable."""

import asyncio
import os
import shutil

from ..errors import ProviderError
from ..models import ProviderRequest, ProviderResponse
from .base import ProviderAdapter


class DeepSeekWebProviderAdapter(ProviderAdapter):
    provider_id = "deepseek_web"
    requires_credentials = True
    credential_type = "deepseek_web"
    timeout_seconds = 120

    async def send(self, request: ProviderRequest) -> ProviderResponse:
        raise ProviderError(
            "DeepSeek Web requires credentials stored in the Vault."
        )

    async def send_authenticated(
        self,
        request: ProviderRequest,
        credential: str,
    ) -> ProviderResponse:
        if not isinstance(request, ProviderRequest):
            raise ProviderError("Invalid DeepSeek Web request.")

        if request.model != "deepseek-web":
            raise ProviderError("Unsupported DeepSeek Web model.")

        if (
            not isinstance(credential, str)
            or not credential
            or len(credential) > 8192
            or "\x00" in credential
        ):
            raise ProviderError(
                "DeepSeek Web credentials are unavailable."
            )

        executable = shutil.which("tgpt")
        if not executable:
            raise ProviderError(
                "tgpt belum tersedia. Pasang paket tgpt dari repositori "
                "Termux terlebih dahulu."
            )

        runtime = None
        for name in ("node", "bun", "deno"):
            runtime = shutil.which(name)
            if runtime:
                break

        if not runtime:
            raise ProviderError(
                "DeepSeek Web memerlukan runtime JavaScript "
                "(Node.js, Bun, atau Deno)."
            )

        env = os.environ.copy()
        env["DEEPSEEK_WEB_TOKEN"] = credential
        env["DEEPSEEK_WEB_SEARCH"] = "true"

        process = None
        try:
            process = await asyncio.create_subprocess_exec(
                executable,
                "--provider",
                "deepseek-web",
                "--quiet",
                "--whole",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env=env,
            )

            output, _ = await asyncio.wait_for(
                process.communicate(
                    input=request.message.encode("utf-8")
                ),
                timeout=self.timeout_seconds,
            )

        except asyncio.TimeoutError:
            if process is not None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.communicate()
            raise ProviderError(
                "DeepSeek Web tidak merespons sebelum batas waktu."
            ) from None
        except asyncio.CancelledError:
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.communicate()
            raise
        except Exception:
            if process is not None and process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.communicate()
            raise ProviderError(
                "Permintaan DeepSeek Web gagal dijalankan."
            ) from None

        if process.returncode != 0:
            raise ProviderError(
                "DeepSeek Web gagal memproses permintaan."
            )

        try:
            content = output.decode("utf-8").strip()
        except (AttributeError, UnicodeDecodeError):
            raise ProviderError(
                "Respons DeepSeek Web tidak valid."
            ) from None

        if not content:
            raise ProviderError(
                "DeepSeek Web mengembalikan respons kosong."
            )

        return ProviderResponse(
            provider=self.provider_id,
            model=request.model,
            content=content,
        )
