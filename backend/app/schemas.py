from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from briefready_ai.schema import Candidate

Status = Literal["confirmed", "unclear", "missing"]


class Point(Candidate):
    status: Status
    reason: str


class Card(BaseModel):
    id: str
    point_id: str
    question: str
    options: list[str]
    approved: bool = False


class Brief(BaseModel):
    id: str
    request_text: str
    points: list[Point]
    cards: list[Card]
    answers: dict[str, str] = Field(default_factory=dict)


class CreateBriefRequest(BaseModel):
    text: str = Field(min_length=1, max_length=12_000)

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, text: str) -> str:
        if not text.strip():
            raise ValueError("Project request cannot be blank")
        return text


class CreateBriefResponse(BaseModel):
    brief: Brief
    owner_token: str


class UpdateBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[Candidate] | None = None
    approved_card_ids: list[str] | None = None


class ShareBriefResponse(BaseModel):
    client_token: str


class ClientCardsResponse(BaseModel):
    brief_id: str
    cards: list[Card]


class SubmitAnswersRequest(BaseModel):
    choices: dict[str, str] = Field(min_length=1, max_length=20)

    @field_validator("choices")
    @classmethod
    def validate_choice_lengths(cls, choices: dict[str, str]) -> dict[str, str]:
        if any(not choice.strip() or len(choice) > 500 for choice in choices.values()):
            raise ValueError("Each choice must contain 1 to 500 characters")
        return choices
