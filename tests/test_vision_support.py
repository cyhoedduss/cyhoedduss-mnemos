import base64

from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.gemini import GeminiCompatibility
from cyhoedduss.providers.openrouter import OpenRouterCompatibility


def test_gemini_encodes_inline_image_data():
    b64 = base64.b64encode(b"fake-png").decode("ascii")
    req = ProviderRequest(
        message="Jelaskan gambar ini",
        model="gemini-3.5-flash-lite",
        images=(("image/png", b64),),
    )
    payload = GeminiCompatibility().encode_request(req)
    parts = payload["contents"][0]["parts"]
    assert parts[0] == {"text": "Jelaskan gambar ini"}
    assert parts[1] == {"inline_data": {"mime_type": "image/png", "data": b64}}


def test_openrouter_encodes_image_url_data_uri():
    b64 = base64.b64encode(b"fake-jpg").decode("ascii")
    req = ProviderRequest(
        message="Baca teksnya",
        model="google/gemma-4-26b-a4b-it:free",
        images=(("image/jpeg", b64),),
    )
    payload = OpenRouterCompatibility().encode_request(req)
    content = payload["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "Baca teksnya"}
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
    }
