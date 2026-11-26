"""Secure TLS foundations for future provider transports.

Provider transports must use this context for HTTPS connections.
Certificate verification and hostname checking are mandatory.
"""

import ssl

from ..errors import ProviderError


def create_secure_ssl_context() -> ssl.SSLContext:
    """Create a verified client TLS context with no insecure fallback."""
    try:
        context = ssl.create_default_context(
            purpose=ssl.Purpose.SERVER_AUTH
        )
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True

        if context.verify_mode != ssl.CERT_REQUIRED:
            raise ProviderError("TLS certificate verification is required.")

        if not context.check_hostname:
            raise ProviderError("TLS hostname verification is required.")

        if context.minimum_version < ssl.TLSVersion.TLSv1_2:
            raise ProviderError("TLS 1.2 or newer is required.")

        return context
    except ProviderError:
        raise
    except Exception:
        raise ProviderError("Secure TLS context initialization failed.") from None
