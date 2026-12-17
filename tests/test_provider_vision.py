import pytest
from cyhoedduss.models import ProviderRequest
from cyhoedduss.providers.groq import GroqCompatibility
from cyhoedduss.providers.zai import ZaiCompatibility
from cyhoedduss.providers.cloudflare import CloudflareCompatibility


@pytest.mark.parametrize("compat_cls", [
    GroqCompatibility,
    ZaiCompatibility,
    CloudflareCompatibility,
])
def test_openai_compatible_vision_encoding(compat_cls):
    compat = compat_cls()
    req_text = ProviderRequest(model="m", message="halo")
    payload_text = compat.encode_request(req_text)
    assert payload_text["messages"][-1]["content"] == "halo"

    req_img = ProviderRequest(
        model="m",
        message="apa ini?",
        images=(("image/png", "YWJj"),),
    )
    payload_img = compat.encode_request(req_img)
    content = payload_img["messages"][-1]["content"]
    assert isinstance(content, list)
    assert content[0] == {"type": "text", "text": "apa ini?"}
    assert content[1] == {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64,YWJj"},
    }
