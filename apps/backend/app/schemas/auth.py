"""Auth request/response schemas."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import (
    AfterValidator,
    BaseModel,
    EmailStr,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.utils.security import password_problem


def _email(value: Any, check: ValidatorFunctionWrapHandler) -> str:
    try:
        return check(value).lower()
    except ValidationError as exc:
        raise PydanticCustomError("email", "Enter a full email address, such as name@example.com.") from exc


def _name(value: str) -> str:
    value = value.strip()
    if not value:
        raise PydanticCustomError("name", "Enter a name.")
    if len(value) > 120:
        raise PydanticCustomError("name", "Use a name of at most 120 characters.")
    # Joiners are invisible but part of how some scripts are written.
    if not value.replace("\u200d", "").replace("\u200c", "").isprintable():
        raise PydanticCustomError("name", "That name contains a character that cannot be used. Type it again.")
    return value


def _new_password(value: str) -> str:
    problem = password_problem(value)
    if problem:
        raise PydanticCustomError("password", "{problem}", {"problem": problem})
    return value


Email = Annotated[EmailStr, WrapValidator(_email)]
PersonName = Annotated[str, AfterValidator(_name)]
NewPassword = Annotated[str, AfterValidator(_new_password)]


class RegisterRequest(BaseModel):
    name: PersonName
    email: Email
    password: NewPassword


class KeepRequest(RegisterRequest):
    """What turns a demo into an account."""


class LoginRequest(BaseModel):
    email: Email
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    notice: str | None = None  # something about the account the person should know now


class UserResponse(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    provider: str
    plan: str
    created_at: datetime
    has_password: bool
    email_verified: bool
    ends_at: datetime | None = None  # only for a demo: when it is deleted with everything in it


class OptionsResponse(BaseModel):
    google_client_id: str | None
    email_reset: bool


class RefreshRequest(BaseModel):
    refresh_token: str


class GoogleSignInRequest(BaseModel):
    """`code` from Google's popup, or `credential`, an ID token from its own button. One of the two."""

    code: str | None = Field(default=None, max_length=4096)
    credential: str | None = Field(default=None, max_length=16_384)

    @model_validator(mode="after")
    def _one(self) -> GoogleSignInRequest:
        if bool(self.code) == bool(self.credential):
            raise PydanticCustomError("google", "Send either the code or the credential from Google, not both.")
        return self


class ProfileChange(BaseModel):
    name: PersonName


class PasswordChange(BaseModel):
    current_password: str | None = None
    new_password: NewPassword


class ForgotRequest(BaseModel):
    email: Email


class ForgotResponse(BaseModel):
    email_reset: bool


class ResetRequest(BaseModel):
    token: str
    new_password: NewPassword


class DeleteAccountRequest(BaseModel):
    confirm_email: str
    password: str | None = None
