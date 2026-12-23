"""Request and error shapes of the HTTP API."""
from pydantic import BaseModel, Field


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
