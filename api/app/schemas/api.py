"""Request, response and error shapes of the HTTP API."""
import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field


class ExplorationRequest(BaseModel):
    interests: str = Field(
        min_length=1, max_length=500,
        description="Interests separated by commas, semicolons or new lines. The first 4 are used.",
        examples=["sleep, adolescent mental health, social media"],
    )


class Problem(BaseModel):
    """RFC 7807 problem details."""

    type: str = "about:blank"
    title: str
    status: int
    detail: str


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the zone


Time = Annotated[datetime, AfterValidator(_utc)]


class PaperRef(BaseModel):
    id: str
    title: str
    authors: list[str]
    year: int | None
    doi: str | None
    url: str


class GapOut(BaseModel):
    id: str
    title: str
    text: str
    work_ids: list[str]
    topics: list[str]
    domain: str
    one_sided: bool


class ClusterOut(BaseModel):
    id: str
    label: str
    summary: str
    topics: list[str]
    pair: list[str]
    gap: GapOut | None
    note: str


class MapOut(BaseModel):
    terms: list[str]
    works: list[PaperRef]
    warnings: list[str]
    hub: str
    notice: str
    clusters: list[ClusterOut]


class CandidateOut(BaseModel):
    id: uuid.UUID
    exploration_id: uuid.UUID
    version_id: uuid.UUID
    gap_id: str
    title: str
    gap: str
    domain: str
    theme: str
    status: Literal["saved", "lead"]
    added_at: Time
    papers: list[PaperRef]


class ExplorationOut(BaseModel):
    id: uuid.UUID
    title: str
    terms: list[str]
    saved_at: Time | None = Field(description="Empty for a draft.")
    version_id: uuid.UUID
    map: MapOut
    candidates: list[CandidateOut]


class TitleChange(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class SaveRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)


class RegenerateRequest(BaseModel):
    interests: str | None = Field(default=None, max_length=500,
                                  description="Left out: the exploration's own interests.")


class CandidateRequest(BaseModel):
    version_id: uuid.UUID
    gap_id: str = Field(max_length=16)


class StatusChange(BaseModel):
    status: Literal["saved", "lead"]
