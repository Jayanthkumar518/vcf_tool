from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.service import auth_service
from app.service.exceptions import AuthenticationError, AuthorizationError

bearer_scheme = HTTPBearer(auto_error=False)


def verify_jwt_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    """Step 1: Extracts and verifies presence of a Bearer JWT token."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    auth_service.decode_jwt_payload(credentials.credentials)
    return credentials.credentials


def verify_active_user(token: str = Depends(verify_jwt_token)) -> dict:
    """
    Step 2 & 3: Verifies JWT signature, non-revoked session in DB,
    user existence, and active account status (is_active == 1).
    """
    try:
        return auth_service.verify_active_authenticated_user(token)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


def require_role(required_role: str):
    """Optional role-based verification dependency for admin-restricted routes."""
    def _role_checker(current_user: dict = Depends(verify_active_user)) -> dict:
        if current_user.get("role") != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{required_role}' is required for this operation.",
            )
        return current_user
    return _role_checker