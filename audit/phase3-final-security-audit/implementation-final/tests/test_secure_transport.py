import ssl

import pytest

from cyhoedduss.errors import ProviderError
from cyhoedduss.providers.transport import create_secure_ssl_context


def test_secure_context_requires_certificate_verification():
    context = create_secure_ssl_context()

    assert context.verify_mode == ssl.CERT_REQUIRED


def test_secure_context_requires_hostname_verification():
    context = create_secure_ssl_context()

    assert context.check_hostname is True


def test_secure_context_requires_tls_12_or_newer():
    context = create_secure_ssl_context()

    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


def test_secure_context_uses_default_trust_store():
    context = create_secure_ssl_context()

    assert context.cert_store_stats()["x509_ca"] > 0


def test_secure_context_does_not_expose_insecure_options():
    import inspect

    parameters = inspect.signature(
        create_secure_ssl_context
    ).parameters

    assert parameters == {}


def test_secure_context_hardens_initially_insecure_context(
    monkeypatch,
):
    original = ssl.create_default_context

    def insecure_context(*args, **kwargs):
        context = original(*args, **kwargs)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context

    monkeypatch.setattr(
        ssl, "create_default_context", insecure_context
    )

    context = create_secure_ssl_context()

    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname is True
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2


@pytest.mark.parametrize(
    "failure",
    [
        OSError("trust store unavailable"),
        ssl.SSLError("TLS initialization failed"),
    ],
)
def test_secure_context_fails_closed_when_initialization_fails(
    monkeypatch, failure
):
    def fail_initialization(*args, **kwargs):
        raise failure

    monkeypatch.setattr(
        ssl, "create_default_context", fail_initialization
    )

    with pytest.raises(
        ProviderError,
        match="^Secure TLS context initialization failed\\.$",
    ) as exc_info:
        create_secure_ssl_context()

    assert exc_info.value.__cause__ is None
