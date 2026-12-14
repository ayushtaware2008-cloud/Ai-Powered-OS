class AIOSBaseException(Exception):
    """Base exception for all AIOS related errors."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

class SecurityException(AIOSBaseException):
    """Raised when a security validation fails."""
    pass

class PermissionDeniedException(SecurityException):
    """Raised when an operation lacks the required permission or approval."""
    pass

class InvalidPathException(SecurityException):
    """Raised when a path is outside the approved workspace directory."""
    pass

class ToolExecutionException(AIOSBaseException):
    """Raised when an error occurs during tool execution."""
    pass

class ConfigurationException(AIOSBaseException):
    """Raised when configuration is invalid or missing."""
    pass
