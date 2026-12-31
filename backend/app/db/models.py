from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
	pass


class BriefRecord(Base):
	__tablename__ = "briefs"

	id: Mapped[str] = mapped_column(String(36), primary_key=True)
	request_text: Mapped[str] = mapped_column(Text, nullable=False)
	owner_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
	client_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
	points: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
	cards: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
	answers: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
	created_at: Mapped[datetime] = mapped_column(
		DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
	)
