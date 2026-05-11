from __future__ import annotations

from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class ApiResponse(BaseModel):
    status: str
    data: Any
    message: str


class LoginRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    email: str = Field(
        min_length=1,
        validation_alias=AliasChoices("Work email", "email", "username"),
    )
    password: str = Field(min_length=1, validation_alias=AliasChoices("Password", "password"))
