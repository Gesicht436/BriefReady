from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.schemas import (
	Brief,
	ClientCardsResponse,
	CreateBriefRequest,
	CreateBriefResponse,
	ShareBriefResponse,
	SubmitAnswersRequest,
	UpdateBriefRequest,
)
from app.security.rate_limit import enforce_rate_limit
from app.services.brief_service import (
	create_brief,
	create_client_share,
	get_client_record,
	get_owned_record,
	brief_from_record,
	submit_answers,
	update_brief,
)

router = APIRouter(prefix="/api")


def _owner_record(brief_id: str, owner_token: str, session: Session):
	record = get_owned_record(session, brief_id, owner_token)
	if record is None:
		raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brief not found")
	return record


@router.post("/briefs", response_model=CreateBriefResponse)
def post_brief(
	payload: CreateBriefRequest,
	request: Request,
	session: Session = Depends(get_db),
) -> CreateBriefResponse:
	enforce_rate_limit(request)
	brief, owner_token = create_brief(session, payload.text)
	return CreateBriefResponse(brief=brief, owner_token=owner_token)


@router.get("/briefs/{brief_id}", response_model=Brief)
def read_brief(
	brief_id: str,
	request: Request,
	owner_token: str = Header(alias="X-Owner-Token"),
	session: Session = Depends(get_db),
) -> Brief:
	enforce_rate_limit(request)
	return brief_from_record(_owner_record(brief_id, owner_token, session))


@router.patch("/briefs/{brief_id}", response_model=Brief)
def patch_brief(
	brief_id: str,
	payload: UpdateBriefRequest,
	request: Request,
	owner_token: str = Header(alias="X-Owner-Token"),
	session: Session = Depends(get_db),
) -> Brief:
	enforce_rate_limit(request)
	record = _owner_record(brief_id, owner_token, session)
	try:
		return update_brief(session, record, payload.points, payload.approved_card_ids)
	except ValueError as error:
		raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/briefs/{brief_id}/share", response_model=ShareBriefResponse)
def share_brief(
	brief_id: str,
	request: Request,
	owner_token: str = Header(alias="X-Owner-Token"),
	session: Session = Depends(get_db),
) -> ShareBriefResponse:
	enforce_rate_limit(request)
	record = _owner_record(brief_id, owner_token, session)
	if not any(card["approved"] for card in record.cards):
		raise HTTPException(status_code=400, detail="Approve at least one choice card before sharing")
	return ShareBriefResponse(client_token=create_client_share(session, record))


@router.get("/answer", response_model=ClientCardsResponse)
def read_client_cards(
	request: Request,
	client_token: str = Header(alias="X-Client-Token"),
	session: Session = Depends(get_db),
) -> ClientCardsResponse:
	enforce_rate_limit(request)
	record = get_client_record(session, client_token)
	if record is None:
		raise HTTPException(status_code=404, detail="Share link not found")
	return ClientCardsResponse(
		brief_id=record.id,
		cards=[card for card in record.cards if card["approved"]],
	)


@router.post("/answer", status_code=204)
def post_client_answers(
	payload: SubmitAnswersRequest,
	request: Request,
	client_token: str = Header(alias="X-Client-Token"),
	session: Session = Depends(get_db),
) -> None:
	enforce_rate_limit(request)
	record = get_client_record(session, client_token)
	if record is None:
		raise HTTPException(status_code=404, detail="Share link not found")
	try:
		submit_answers(record, payload.choices, session)
	except ValueError as error:
		raise HTTPException(status_code=400, detail=str(error)) from error
