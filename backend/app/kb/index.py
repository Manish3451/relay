"""Indexing: a document's text → chunks with vectors in kb_chunks. Runs inside the request (documents are
small and the embedding is local), so the document is searchable as soon as the save returns."""

from __future__ import annotations

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KbChunk, KbDocument
from app.kb.chunk import chunk_text
from app.kb.embed import embed


async def index_document(session: AsyncSession, doc: KbDocument) -> KbDocument:
    await session.execute(delete(KbChunk).where(KbChunk.document_id == doc.id))
    chunks = chunk_text(doc.content)
    session.add_all(KbChunk(org_id=doc.org_id, document_id=doc.id, ord=i, text=t, embedding=embed(t))
                    for i, t in enumerate(chunks))
    doc.chunk_count = len(chunks)
    doc.status = "indexed"
    await session.flush()
    return doc
