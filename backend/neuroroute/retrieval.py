import heapq
import io
from collections.abc import Iterator

from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from neuroroute.contracts import ChunkHit, Citation, SearchResult
from neuroroute.db import Chunk, Document
from neuroroute.grounding import tokens


class DocumentNotFound(ValueError):
    """Same response for nonexistent and non-owned IDs."""


def parse_document(data: bytes, mime: str) -> str:
    if not data or len(data) > 2_000_000:
        raise ValueError("File must contain 1 byte to 2 MB")
    if mime == "text/plain":
        if b"\x00" in data:
            raise ValueError("Binary text rejected")
        text = data.decode("utf-8")
    elif mime == "application/pdf" and data.startswith(b"%PDF-"):
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) > 30:
            raise ValueError("Encrypted PDF or more than 30 pages")
        parts: list[str] = []
        size = 0
        for page in reader.pages:
            # Reject abnormally large decompressed content before text extraction.
            content = page.get_contents()
            if content is not None and len(content.get_data()) > 2_000_000:
                raise ValueError("PDF page exceeds parsing limit")
            part = page.extract_text() or ""
            size += len(part)
            if size > 200_000:
                raise ValueError("Extracted document exceeds limit")
            parts.append(part)
        text = "\n".join(parts)
    else:
        raise ValueError("Only UTF-8 text and PDF accepted")
    if not text.strip() or len(text) > 200_000:
        raise ValueError("Empty or excessive extracted text")
    return text


class LexicalRetriever:
    """Actual scoped term-overlap retrieval baseline; not vector RAG."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self.sessions = sessions

    def authorize(self, owner: str, ids: list[str]) -> None:
        if not ids:
            return
        with self.sessions() as session:
            found = set(
                session.scalars(
                    select(Document.id).where(Document.id.in_(ids), Document.owner_id == owner)
                )
            )
        if found != set(ids):
            raise DocumentNotFound("Document not found or unauthorized")

    def search(self, owner: str, ids: list[str], query: str, limit: int = 1) -> SearchResult:
        self.authorize(owner, ids)
        if not 1 <= limit <= 8:
            raise ValueError("Retrieval limit must be in [1, 8]")
        terms = set(tokens(query))
        if not ids or not terms:
            return SearchResult(hits=[], has_more=False)
        priority = {doc_id: index for index, doc_id in enumerate(ids)}
        with self.sessions() as session:
            rows = session.execute(
                select(Chunk, Document.filename)
                .join(Document)
                .where(Document.owner_id == owner, Document.id.in_(ids))
                .execution_options(yield_per=64)
            )

            def matching() -> Iterator[ChunkHit]:
                for chunk, filename in rows:
                    overlap = len(terms.intersection(tokens(chunk.text)))
                    if overlap:
                        yield ChunkHit(
                            chunk_id=chunk.id,
                            document_id=chunk.document_id,
                            filename=filename,
                            position=chunk.position,
                            text=chunk.text,
                            coverage=overlap / len(terms),
                        )

            # Keep only k+1 hits, even for a full library. The extra hit tells the
            # controller whether spending a second attempt could yield new evidence.
            found = heapq.nsmallest(
                limit + 1,
                matching(),
                key=lambda h: (-h.coverage, priority[h.document_id], h.position, h.chunk_id),
            )
        return SearchResult(hits=found[:limit], has_more=len(found) > limit)

    def verify_quote(self, owner: str, ids: list[str], citation: Citation) -> bool:
        if citation.document_id not in ids:
            return False
        with self.sessions() as session:
            source = session.scalar(
                select(Chunk.text)
                .join(Document)
                .where(
                    Document.owner_id == owner,
                    Document.id == citation.document_id,
                    Chunk.id == citation.chunk_id,
                    Chunk.position == citation.position,
                    Document.filename == citation.filename,
                )
            )
        return (
            source is not None
            and 0 <= citation.start < citation.end <= len(source)
            and source[citation.start : citation.end] == citation.text
        )
