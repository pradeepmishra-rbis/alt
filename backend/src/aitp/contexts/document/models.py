import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from aitp.platform.db import Base, new_id


class Document(Base):
    __tablename__ = "document"
    __table_args__ = {"schema": "document"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    investor_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str]
    current_version: Mapped[int]
    created_at: Mapped[datetime]


class DocumentVersion(Base):
    __tablename__ = "version"
    __table_args__ = (UniqueConstraint("document_id", "version"), {"schema": "document"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_id)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("document.document.id"), index=True)
    version: Mapped[int]
    filename: Mapped[str]
    media_type: Mapped[str] = mapped_column(String(80))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int]
    content: Mapped[bytes]
    text: Mapped[str]
    extracted: Mapped[dict | None] = mapped_column(JSONB)
    uploaded_by: Mapped[str] = mapped_column(String(120))
    uploaded_at: Mapped[datetime]
