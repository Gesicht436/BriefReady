from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from briefready_ai import extract, suggest_cards
from briefready_ai.schema import Candidate
from app.db.models import BriefRecord
from app.domain.gate import apply_gate
from app.schemas import Brief, Card, Point
from app.security.tokens import create_token, token_hash, token_matches

_MISSING_FIELDS = {
    "deliverable": "Project deliverables",
    "feature": "Required features",
    "constraint": "Constraints and definition of done",
    "date": "Delivery date",
    "responsibility": "Content and asset responsibilities",
}


def brief_from_record(record: BriefRecord) -> Brief:
    return Brief(
        id=record.id,
        request_text=record.request_text,
        points=[Point.model_validate(point) for point in record.points],
        cards=[Card.model_validate(card) for card in record.cards],
        answers=record.answers,
    )


def create_brief(session: Session, request_text: str) -> tuple[Brief, str]:
    candidates = extract(request_text)
    present_categories = {candidate.category for candidate in candidates}
    missing_candidates = [
        Candidate(id=f"missing-{category}", category=category, text=label)
        for category, label in _MISSING_FIELDS.items()
        if category not in present_categories
    ]
    points = [apply_gate(request_text, candidate) for candidate in [*candidates, *missing_candidates]]
    cards = [
        Card(
            id=str(uuid4()),
            point_id=suggestion.point_id,
            question=suggestion.question,
            options=suggestion.options,
        )
        for suggestion in suggest_cards(candidates)
    ]
    owner_token = create_token()
    record = BriefRecord(
        id=str(uuid4()),
        request_text=request_text,
        owner_token_hash=token_hash(owner_token),
        points=[point.model_dump(mode="json") for point in points],
        cards=[card.model_dump(mode="json") for card in cards],
        answers={},
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return brief_from_record(record), owner_token


def get_owned_record(session: Session, brief_id: str, owner_token: str) -> BriefRecord | None:
    record = session.get(BriefRecord, brief_id)
    if record is None or not token_matches(owner_token, record.owner_token_hash):
        return None
    return record


def update_brief(session: Session, record: BriefRecord, points: list | None, approved_card_ids: list[str] | None) -> Brief:
    if points is not None:
        record.points = [
            apply_gate(record.request_text, candidate).model_dump(mode="json")
            for candidate in points
        ]
        point_ids = {point["id"] for point in record.points}
        record.cards = [card for card in record.cards if card["point_id"] in point_ids]

    if approved_card_ids is not None:
        approved = set(approved_card_ids)
        card_ids = {card["id"] for card in record.cards}
        if not approved <= card_ids:
            raise ValueError("Unknown card id")
        record.cards = [
            {**card, "approved": card["id"] in approved}
            for card in record.cards
        ]

    session.commit()
    session.refresh(record)
    return brief_from_record(record)


def create_client_share(session: Session, record: BriefRecord) -> str:
    token = create_token()
    record.client_token_hash = token_hash(token)
    record.answers = {}
    session.commit()
    return token


def get_client_record(session: Session, client_token: str) -> BriefRecord | None:
    token_digest = token_hash(client_token)
    record = session.scalar(
        select(BriefRecord).where(BriefRecord.client_token_hash == token_digest)
    )
    if record is None or not token_matches(client_token, record.client_token_hash or ""):
        return None
    return record


def submit_answers(record: BriefRecord, choices: dict[str, str], session: Session) -> None:
    approved_cards = {
        card["id"]: card
        for card in record.cards
        if card["approved"]
    }
    if any(
        card_id not in approved_cards or choice not in approved_cards[card_id]["options"]
        for card_id, choice in choices.items()
    ):
        raise ValueError("Choices must match approved cards and their options")

    record.answers = {**record.answers, **choices}
    session.commit()
