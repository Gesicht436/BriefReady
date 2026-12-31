from typing import Literal

from pydantic import BaseModel

Category = Literal["deliverable", "feature", "constraint", "date", "responsibility"]


class Candidate(BaseModel):
    id: str
    category: Category
    text: str
    quote: str | None = None  # exact words from the request


class CardSuggestion(BaseModel):
    point_id: str
    question: str
    options: list[str]
