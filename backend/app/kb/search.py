"""Knowledge search: the same function serves the dashboard's search box and the agent's search_knowledge tool.

    score = 0.7 × cosine(query vector, chunk vector) + 0.3 × r / (r + 0.05),   r = Postgres full-text rank
Hits under MIN_SCORE are dropped: "no answer" is better than a loosely related chunk the agent would
then read out as if it were the answer.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import Float, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import KbChunk, KbDocument
from app.kb.embed import embed

MIN_SCORE = 0.15


@dataclass(frozen=True)
class Hit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    text: str
    score: float


async def search(session: AsyncSession, org_id: uuid.UUID, query: str, agent_id: uuid.UUID | None = None,
                 k: int = 4) -> list[Hit]:
    vector = embed(query)
    has_words = any(vector)
    cosine = (1 - KbChunk.embedding.cosine_distance(vector)) if has_words else literal(0.0, Float)
    tsq = func.websearch_to_tsquery("english", query)
    rank = func.ts_rank(KbChunk.tsv, tsq)
    score = (0.7 * cosine + 0.3 * rank / (rank + 0.05)).label("score")
    q = (select(KbChunk.id, KbChunk.document_id, KbDocument.title, KbChunk.text, score)
         .join(KbDocument, KbDocument.id == KbChunk.document_id)
         .where(KbChunk.org_id == org_id, KbDocument.status == "indexed"))
    if agent_id is not None:
        q = q.where(or_(KbDocument.agent_id.is_(None), KbDocument.agent_id == agent_id))
    rows = (await session.execute(q.order_by(score.desc()).limit(k))).all()
    return [Hit(r.id, r.document_id, r.title, r.text, round(float(r.score), 4))
            for r in rows if float(r.score) >= MIN_SCORE]
