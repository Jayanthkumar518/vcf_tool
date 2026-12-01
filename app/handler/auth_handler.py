from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from app.handler.dependencies import verify_active_user
from app.service import auth_service
from app.service.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    ValidationError,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=100)
    email: str = Field(..., min_length=5, max_length=150)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_endpoint(req: RegisterRequest):
    try:
        return auth_service.register_user(req.full_name, req.email, req.password)
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/login")
def login_endpoint(req: LoginRequest):
    try:
        return auth_service.login_user(req.email, req.password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/logout")
def logout_endpoint(current_user: dict = Depends(verify_active_user)):
    auth_service.logout_session(current_user["session_id"])
    return {"status": "logged_out", "message": "Session revoked successfully."}


@router.get("/me")
def get_me_endpoint(current_user: dict = Depends(verify_active_user)):
    return {"user": current_user}