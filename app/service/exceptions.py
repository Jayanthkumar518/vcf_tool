class DomainError(Exception):
    """Base exception for service-layer business errors."""


class ValidationError(DomainError):
    """Raised when input data or uploaded files fail business validation."""


class AuthenticationError(DomainError):
    """Raised when credentials or JWT tokens are invalid or expired."""


class AuthorizationError(DomainError):
    """Raised when a user is inactive, revoked, or lacks required role privileges."""


class ConflictError(DomainError):
    """Raised when a resource (such as an email/username) already exists."""


class NotFoundError(DomainError):
    """Raised when a requested entity is not found."""