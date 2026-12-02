"""Request and response shapes for workspace provider connections.

Responses never contain a credential value. They report which fields are set, the
connection status and the result of the last live check.
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, field_validator

MAX_FIELDS_PER_PROVIDER = 16
MAX_FIELD_NAME_LENGTH = 64
MAX_FIELD_VALUE_LENGTH = 512


class ProviderFieldOut(BaseModel):
    name: str
    label: str
    secret: bool
    hint: str


class ProviderStatusOut(BaseModel):
    provider: str
    label: str
    description: str
    status: Literal["not_connected", "untested", "connected", "failed"]
    configured: bool
    mode: Optional[str] = None
    fields: list[ProviderFieldOut]
    last_tested_at: Optional[datetime] = None
    last_test_ok: Optional[bool] = None
    last_test_message: Optional[str] = None
    updated_at: Optional[datetime] = None


class ProviderCredentialsIn(BaseModel):
    credentials: dict[str, str]

    @field_validator("credentials")
    @classmethod
    def _bounded(cls, value: dict[str, str]) -> dict[str, str]:
        if len(value) > MAX_FIELDS_PER_PROVIDER:
            raise ValueError("too many credential fields")
        for name, secret in value.items():
            if len(name) > MAX_FIELD_NAME_LENGTH or len(secret) > MAX_FIELD_VALUE_LENGTH:
                raise ValueError("a credential field is too long")
        return value
