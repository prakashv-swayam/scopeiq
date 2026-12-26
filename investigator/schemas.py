from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ChangeNeeded = Literal["must_change", "check_only"]
TriageKind = Literal["defect_or_change", "question", "unclear"]
ScopeVerdict = Literal["defect", "in_scope", "new_work", "needs_clarification", "question"]
DatabaseChange = Literal["yes", "no", "unsure"]


class Impact(BaseModel):
    file: str
    area: str
    reason: str
    quote: str
    line: int
    change_needed: ChangeNeeded = Field(
        default="must_change",
        description=(
            "must_change: this file has to be edited for the request. "
            "check_only: related, but probably needs no edit."
        ),
    )


class ImpactReport(BaseModel):
    impacts: list[Impact] = Field(default_factory=list)
    not_verified: list[str] = Field(default_factory=list)
    summary: str = ""
    database_change: DatabaseChange = "unsure"
    database_change_reason: str = ""


class TriageResult(BaseModel):
    kind: TriageKind
    question: str = ""
    assumed: str = ""


class CriticReview(BaseModel):
    unchecked_areas: list[str] = Field(default_factory=list)
    notes: str = ""


class ScopeResult(BaseModel):
    verdict: ScopeVerdict
    clauses: list[str] = Field(default_factory=list)
    broken_assumptions: list[str] = Field(default_factory=list)
    reason: str = ""
    unknown: str = ""


class SearchPhrases(BaseModel):
    phrases: list[str] = Field(default_factory=list)


class DraftResult(BaseModel):
    title: str = ""
    asked: str = ""
    coverage: str = ""
    affects: str = ""
    assumptions: str = ""
    unknown: str = ""
    body: str = ""


class AnswerResult(BaseModel):
    answer: str = ""
