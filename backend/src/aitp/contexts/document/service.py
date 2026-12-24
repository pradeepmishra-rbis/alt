"""Published interface of Document Management. Every file here is synthetic."""

import hashlib
import io
import uuid

from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import select
from sqlalchemy.orm import Session

from aitp.config import get_settings
from aitp.contexts.document.models import Document, DocumentVersion
from aitp.platform import audit, clock
from aitp.platform.errors import DomainError, NotFound
from aitp.platform.security import OPERATIONS, Principal, Role

KINDS = (
    "SUBSCRIPTION_AGREEMENT",
    "ACCREDITATION_LETTER",
    "TAX_FORM",
    "APPROVAL_RECORD",
    "SETTLEMENT_CONFIRMATION",
    "FUND_STATEMENT",
    "K1",
)


def read_text(filename: str, content: bytes) -> tuple[str, str]:
    if len(content) > get_settings().max_upload_bytes:
        raise DomainError("The file is too large", code="too_large")
    if content.startswith(b"%PDF-"):
        try:
            reader = PdfReader(io.BytesIO(content))
            if len(reader.pages) > 100:
                raise DomainError("The file has too many pages", code="too_large")
            return "\n".join(p.extract_text() or "" for p in reader.pages), "application/pdf"
        except PyPdfError as error:
            raise DomainError("The PDF cannot be read", code="unreadable") from error
    if filename.lower().endswith((".txt", ".md")):
        try:
            return content.decode("utf-8"), "text/plain"
        except UnicodeDecodeError as error:
            raise DomainError("The file is not UTF-8 text", code="unreadable") from error
    raise DomainError("Upload a PDF, TXT or MD file", code="unsupported_type")


def upload(
    session: Session,
    actor: Principal,
    *,
    kind: str,
    title: str,
    filename: str,
    content: bytes,
    investor_id: uuid.UUID | None,
    transaction_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
) -> dict:
    if kind not in KINDS:
        raise DomainError("Unknown document type")
    if actor.is_investor:
        if investor_id is None or not actor.may_see_investor(investor_id):
            raise NotFound("No such investor")
    else:
        actor.require(*OPERATIONS, Role.COMPLIANCE, Role.SETTLEMENT)
    body, media_type = read_text(filename, content)
    if document_id:
        row = session.get(Document, document_id, with_for_update=True)
        if row is None or row.investor_id != investor_id:
            raise NotFound("No such document")
        row.current_version += 1
    else:
        row = Document(
            id=uuid.uuid4(),
            investor_id=investor_id,
            transaction_id=transaction_id,
            kind=kind,
            title=title[:200],
            current_version=1,
            created_at=clock.now(),
        )
        session.add(row)
        session.flush()
    digest = hashlib.sha256(content).hexdigest()
    session.add(
        DocumentVersion(
            document_id=row.id,
            version=row.current_version,
            filename=filename[-200:],
            media_type=media_type,
            sha256=digest,
            size=len(content),
            content=content,
            text=body.replace("\x00", ""),
            uploaded_by=actor.subject,
            uploaded_at=clock.now(),
        )
    )
    audit.record(
        session,
        f"document:{row.id}",
        actor.subject,
        actor.role,
        "document.uploaded",
        sha256=digest,
        version=row.current_version,
        kind=kind,
    )
    session.flush()
    return view(session, row)


def _visible(session: Session, actor: Principal, document_id: uuid.UUID) -> Document:
    row = session.get(Document, document_id)
    if row is None or (row.investor_id and not actor.may_see_investor(row.investor_id)):
        raise NotFound("No such document")
    return row


def view(session: Session, row: Document) -> dict:
    versions = session.scalars(
        select(DocumentVersion).where(DocumentVersion.document_id == row.id).order_by(DocumentVersion.version.desc())
    )
    return {
        **{
            k: getattr(row, k)
            for k in ("id", "investor_id", "transaction_id", "kind", "title", "current_version", "created_at")
        },
        "versions": [
            {
                k: getattr(v, k)
                for k in (
                    "version",
                    "filename",
                    "media_type",
                    "sha256",
                    "size",
                    "extracted",
                    "uploaded_by",
                    "uploaded_at",
                )
            }
            for v in versions
        ],
    }


def list_for(session: Session, actor: Principal, investor_id=None, transaction_id=None) -> list[dict]:
    query = select(Document).order_by(Document.created_at.desc()).limit(200)
    if actor.is_investor:
        investor_id = uuid.UUID(actor.investor_id)
    if investor_id:
        query = query.where(Document.investor_id == investor_id)
    if transaction_id:
        query = query.where(Document.transaction_id == transaction_id)
    return [view(session, r) for r in session.scalars(query)]


def latest_text(session: Session, actor: Principal, document_id: uuid.UUID) -> dict:
    row = _visible(session, actor, document_id)
    version = _current(session, row)
    return {
        "id": row.id,
        "title": row.title,
        "kind": row.kind,
        "version": row.current_version,
        "text": version.text,
        "investor_id": row.investor_id,
        "transaction_id": row.transaction_id,
    }


def _current(session: Session, row: Document) -> DocumentVersion:
    return session.scalars(
        select(DocumentVersion).where(
            DocumentVersion.document_id == row.id, DocumentVersion.version == row.current_version
        )
    ).one()


def download(session: Session, actor: Principal, document_id: uuid.UUID) -> tuple[bytes, str, str]:
    row = _visible(session, actor, document_id)
    version = _current(session, row)
    audit.record(
        session, f"document:{row.id}", actor.subject, actor.role, "document.downloaded", version=row.current_version
    )
    return version.content, version.media_type, version.filename


def save_extraction(session: Session, document_id: uuid.UUID, fields: dict) -> None:
    row = session.get(Document, document_id)
    if row:
        _current(session, row).extracted = fields
