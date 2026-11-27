class CyhoeddussError(Exception):
    """Base exception for CYHOEDDUSS."""


class ValidationError(CyhoeddussError):
    """Invalid user or application data."""


class ProviderError(CyhoeddussError):
    """Provider integration failure."""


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
