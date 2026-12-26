from __future__ import annotations

from pydantic import BaseModel, Field


class Impact(BaseModel):
    file: str
    area: str
    reason: str
    quote: str
    line: int


class ImpactReport(BaseModel):
    impacts: list[Impact] = Field(default_factory=list)
    not_verified: list[str] = Field(default_factory=list)
    summary: str = ""
