class CyhoeddussError(Exception):
    """Base exception for CYHOEDDUSS."""


class ValidationError(CyhoeddussError):
    """Invalid user or application data."""


class ProviderError(CyhoeddussError):
    """Provider integration failure."""


class ProviderHTTPError(ProviderError):
    """Sanitized HTTP failure with its numeric status code."""

    def __init__(self, message: str, status_code: int):
        if (
            isinstance(status_code, bool)
            or not isinstance(status_code, int)
            or not 100 <= status_code <= 599
        ):
            raise ValueError("Invalid HTTP status code.")
        super().__init__(message)
        self.status_code = status_code



class ProviderNotFoundError(ProviderError):
    """Requested provider is not registered."""


class PersonaError(CyhoeddussError):
    """Persona management failure."""


class MemoryError(CyhoeddussError):
    """Smart Memory management failure."""


class ConfigError(CyhoeddussError):
    """Configuration loading, validation, or storage failure."""


class LoggingError(CyhoeddussError):
    """Secure logging failure."""


class CredentialError(CyhoeddussError):
    """Credential vault security, authentication, or storage failure."""


class StorageError(CyhoeddussError):
    """Local database storage failure."""
