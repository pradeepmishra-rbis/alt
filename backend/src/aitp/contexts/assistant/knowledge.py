"""Retrieval: load documents, embed them, and search with access filters applied inside the query."""

import hashlib
import math
import re
import uuid
from pathlib import Path
from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document as LcDocument
from langchain_core.embeddings import Embeddings
from langchain_core.retrievers import BaseRetriever
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from pydantic import ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from aitp.contexts.assistant.models import DIMENSIONS, Chunk, PrivateChunk
from aitp.platform.security import Principal

LIBRARY = Path(__file__).parents[2] / "knowledge_base"
STOP = frozenset(
    """
    a an and any are as at be been before but by can did do does for from had has have how i if in into is it
    its me may more most must my no not of on once one only or other our please should show so than that the
    their them then there these they this to under up us was we were what when where which who why will with
    would you your tell explain about happen happens need needs say says apply applies
    """.split()  # noqa: SIM905
)
WORD = re.compile(r"[a-z0-9]+")


def terms(text: str) -> list[str]:
    found = []
    for word in WORD.findall(text.lower()):
        if word in STOP or (len(word) < 2 and not word.isdigit()):
            continue
        for ending in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s", "e"):
            if word.endswith(ending) and len(word) - len(ending) >= 4:
                word = word[: -len(ending)]
                break
        found.append(word)
    return found


class OfflineEmbeddings(Embeddings):
    """Hashes words and word pairs into a fixed vector. It matches wording, not meaning, and needs no service."""

    name = "offline-hash-v1"

    def _embed(self, text: str) -> list[float]:
        words, vector = terms(text), [0.0] * DIMENSIONS
        for feature, weight in [(w, 1.0) for w in words] + [
            (f"{a} {b}", 0.6) for a, b in zip(words, words[1:], strict=False)
        ]:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            vector[int.from_bytes(digest[:4], "big") % DIMENSIONS] += weight if digest[4] & 1 else -weight
        length = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / length for x in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


EMBEDDINGS = OfflineEmbeddings()
_headers = MarkdownHeaderTextSplitter([("##", "section")])
_sizes = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=120)


def _front_matter(raw: str) -> tuple[dict[str, str], str]:
    _, head, body = raw.split("---\n", 2)
    meta = dict(line.split(": ", 1) for line in head.strip().splitlines())
    return {k: v.strip('"') for k, v in meta.items()}, body


def add_document(session: Session, raw: str) -> int:
    meta, body = _front_matter(raw)
    pieces = _sizes.split_documents([d for d in _headers.split_text(body) if d.metadata.get("section")])
    session.execute(delete(Chunk).where(Chunk.document_code == meta["code"]))
    vectors = EMBEDDINGS.embed_documents([f"{meta['title']} {p.metadata['section']} {p.page_content}" for p in pieces])
    for n, (piece, vector) in enumerate(zip(pieces, vectors, strict=True)):
        session.add(
            Chunk(
                document_code=meta["code"],
                title=meta["title"],
                version=meta["version"],
                kind=meta["kind"],
                section=piece.metadata["section"],
                ordinal=n,
                audience=[meta["audience"]],
                text=piece.page_content,
                embedding_model=EMBEDDINGS.name,
                embedding=vector,
            )
        )
    session.flush()
    return len(pieces)


def load_library(session: Session) -> int:
    return sum(add_document(session, p.read_text()) for p in sorted(LIBRARY.glob("*.md")))


def add_private_document(session: Session, document: dict) -> int:
    """Index an investor's own file separately from the shared library."""
    if not document["investor_id"]:
        return 0
    session.execute(delete(PrivateChunk).where(PrivateChunk.document_id == document["id"]))
    pieces = _sizes.split_text(document["text"])
    for n, (piece, vector) in enumerate(zip(pieces, EMBEDDINGS.embed_documents(pieces), strict=True)):
        session.add(
            PrivateChunk(
                investor_id=document["investor_id"],
                document_id=document["id"],
                title=document["title"],
                version=str(document["version"]),
                ordinal=n,
                text=piece,
                embedding=vector,
            )
        )
    session.flush()
    return len(pieces)


class KnowledgeRetriever(BaseRetriever):
    """LangChain retriever over pgvector. The audience filter is part of the SQL, so hidden text is never ranked."""

    model_config = ConfigDict(arbitrary_types_allowed=True)
    session: Any
    principal: Principal
    kinds: list[str] = []
    fund_code: str | None = None
    k: int = 4

    def _get_relevant_documents(self, query: str, *, run_manager: CallbackManagerForRetrieverRun) -> list[LcDocument]:
        audiences = ["everyone"] if self.principal.is_investor else ["everyone", "all_staff"]
        distance = Chunk.embedding.cosine_distance(EMBEDDINGS.embed_query(query))
        search = select(Chunk, distance).where(
            Chunk.audience.overlap(audiences), Chunk.embedding_model == EMBEDDINGS.name
        )
        if self.kinds:
            search = search.where(Chunk.kind.in_(self.kinds))
        if self.fund_code:
            search = search.where(Chunk.document_code.in_([f"OFF-{self.fund_code}"]) | (Chunk.kind != "OFFERING"))
        wanted = set(terms(query))
        ranked = []
        for chunk, gap in self.session.execute(search.order_by(distance).limit(self.k * 4)):
            body = set(terms(f"{chunk.title} {chunk.section} {chunk.text}"))
            covered = len(wanted & body) / len(wanted) if wanted else 0.0
            score = 0.5 * (1 - float(gap)) + 0.5 * covered
            ranked.append(
                LcDocument(
                    page_content=chunk.text,
                    metadata={
                        "code": chunk.document_code,
                        "title": chunk.title,
                        "version": chunk.version,
                        "section": chunk.section,
                        "kind": chunk.kind,
                        "score": round(score, 3),
                        "coverage": round(covered, 3),
                    },
                )
            )
        ranked.sort(key=lambda d: -d.metadata["score"])
        return ranked[: self.k]


def search(
    session: Session, principal: Principal, query: str, kinds: list[str] | None = None, fund_code: str | None = None
) -> dict:
    found = KnowledgeRetriever(session=session, principal=principal, kinds=kinds or [], fund_code=fund_code).invoke(
        query
    )
    relevant = [d for d in found if d.metadata["coverage"] >= 0.34 and d.metadata["score"] >= 0.25]
    best = relevant[0].metadata["score"] if relevant else 0
    return {
        "query": query,
        "confidence": "high" if best >= 0.55 else "medium" if best >= 0.38 else "low" if relevant else "none",
        "passages": [{**d.metadata, "text": d.page_content} for d in relevant],
    }


def search_private(session: Session, principal: Principal, investor_id: uuid.UUID, query: str) -> list[dict]:
    if not principal.may_see_investor(investor_id):
        return []
    rows = session.scalars(
        select(PrivateChunk)
        .where(PrivateChunk.investor_id == investor_id)
        .order_by(PrivateChunk.embedding.cosine_distance(EMBEDDINGS.embed_query(query)))
        .limit(4)
    )
    return [{"document_id": r.document_id, "title": r.title, "version": r.version, "text": r.text} for r in rows]
