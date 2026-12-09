class SmartMemoryError(Exception):
    """Base exception for expected Smart Memory failures."""

class LockedError(SmartMemoryError):
    pass

class ValidationError(SmartMemoryError, ValueError):
    pass

class NotFoundError(SmartMemoryError, LookupError):
    pass

class ApprovalRequiredError(SmartMemoryError):
    pass

class IntegrityError(SmartMemoryError):
    pass
