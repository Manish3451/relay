"""Knowledge base: documents the agent may answer from, and the search the agent uses."""

from __future__ import annotations

import uuid
from dataclasses import asdict

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.api.deps import Ctx, Db, require_role
from app.db.models import Agent, KbDocument
from app.kb.index import index_document
from app.kb.search import search
from app.repositories.base import get_in_org
from app.schemas.common import Items
from app.schemas.kb import KbCreate, KbDocumentDetail, KbDocumentOut, KbHitOut, KbPatch, KbSearchIn, KbSearchOut

router = APIRouter(prefix="/v1/kb", tags=["knowledge"])


@router.get("", response_model=Items[KbDocumentOut])
async def list_documents(ctx: Ctx, db: Db, agent_id: uuid.UUID | None = None) -> dict:
    q = select(KbDocument).where(KbDocument.org_id == ctx.org_id).order_by(KbDocument.created_at.desc())
    if agent_id:
        q = q.where((KbDocument.agent_id == agent_id) | KbDocument.agent_id.is_(None))
    return {"items": list((await db.scalars(q)).all())}


@router.post("", response_model=KbDocumentOut, status_code=201, dependencies=[require_role("member")])
async def create(body: KbCreate, ctx: Ctx, db: Db) -> KbDocument:
    if body.agent_id:
        await get_in_org(db, Agent, ctx.org_id, body.agent_id, "Agent")
    doc = KbDocument(org_id=ctx.org_id, agent_id=body.agent_id, title=body.title, content=body.content,
                     source=body.source, status="pending")
    db.add(doc)
    await db.flush()
    await index_document(db, doc)
    await db.refresh(doc)
    return doc


@router.post("/search", response_model=KbSearchOut)
async def search_kb(body: KbSearchIn, ctx: Ctx, db: Db) -> KbSearchOut:
    hits = await search(db, ctx.org_id, body.query, body.agent_id, body.k)
    return KbSearchOut(hits=[KbHitOut(**asdict(h)) for h in hits])


@router.get("/{doc_id}", response_model=KbDocumentDetail)
async def get(doc_id: uuid.UUID, ctx: Ctx, db: Db) -> KbDocument:
    return await get_in_org(db, KbDocument, ctx.org_id, doc_id, "Document")


@router.patch("/{doc_id}", response_model=KbDocumentOut, dependencies=[require_role("member")])
async def patch(doc_id: uuid.UUID, body: KbPatch, ctx: Ctx, db: Db) -> KbDocument:
    doc = await get_in_org(db, KbDocument, ctx.org_id, doc_id, "Document")
    if body.title is not None:
        doc.title = body.title
    if body.content is not None:
        doc.content = body.content
        await index_document(db, doc)
    await db.flush()
    await db.refresh(doc)
    return doc


@router.delete("/{doc_id}", status_code=204, dependencies=[require_role("member")])
async def delete(doc_id: uuid.UUID, ctx: Ctx, db: Db) -> Response:
    await db.delete(await get_in_org(db, KbDocument, ctx.org_id, doc_id, "Document"))
    return Response(status_code=204)


@router.post("/{doc_id}/reindex", response_model=KbDocumentOut, dependencies=[require_role("member")])
async def reindex(doc_id: uuid.UUID, ctx: Ctx, db: Db) -> KbDocument:
    doc = await index_document(db, await get_in_org(db, KbDocument, ctx.org_id, doc_id, "Document"))
    await db.refresh(doc)
    return doc
