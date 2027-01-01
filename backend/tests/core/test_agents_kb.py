"""Agents (templates, draft, publish, versions, rollback) and the knowledge base (chunking, search)."""

from __future__ import annotations

from app.kb.chunk import chunk_text
from app.kb.embed import embed


async def _agent(client, headers, template="booking", name="Front desk") -> dict:
    r = await client.post("/v1/agents", headers=headers, json={"name": name, "template": template})
    assert r.status_code == 201, r.text
    return r.json()


async def test_templates_are_valid_specs(client, org_headers) -> None:
    tpls = (await client.get("/v1/agents/templates", headers=org_headers)).json()
    assert {t["template"] for t in tpls} == {"booking", "reminder", "support", "order", "custom"}
    for t in tpls:
        assert t["spec"]["flow"]["states"][0]["name"] == "greet"


async def test_create_from_template_uses_org_name(client, org_headers) -> None:
    a = await _agent(client, org_headers)
    assert a["draft"]["business_name"] == "Northfield Test"
    assert a["status"] == "draft" and a["draft_changed"] is True and a["published_version"] is None


async def test_publish_versions_and_rollback(client, org_headers) -> None:
    a = await _agent(client, org_headers)
    v1 = (await client.post(f"/v1/agents/{a['id']}/publish", headers=org_headers, json={"note": "first"})).json()
    assert v1["version"] == 1
    got = (await client.get(f"/v1/agents/{a['id']}", headers=org_headers)).json()
    assert got["status"] == "live" and got["draft_changed"] is False
    draft = got["draft"] | {"greeting": "Hello there."}
    r = await client.patch(f"/v1/agents/{a['id']}", headers=org_headers, json={"draft": draft})
    assert r.json()["draft_changed"] is True
    v2 = (await client.post(f"/v1/agents/{a['id']}/publish", headers=org_headers, json={})).json()
    assert v2["version"] == 2
    versions = (await client.get(f"/v1/agents/{a['id']}/versions", headers=org_headers)).json()
    assert [v["version"] for v in versions] == [2, 1]
    one = (await client.get(f"/v1/agents/{a['id']}/versions/1", headers=org_headers)).json()
    assert one["spec"]["greeting"] != "Hello there."
    back = (await client.post(f"/v1/agents/{a['id']}/rollback/1", headers=org_headers)).json()
    assert back["draft"]["greeting"] == one["spec"]["greeting"] and back["draft_changed"] is True
    summaries = (await client.get("/v1/agents", headers=org_headers)).json()
    assert summaries[0]["published_version"] == 2 and summaries[0]["calls_7d"] == 0


async def test_invalid_draft_is_refused(client, org_headers) -> None:
    a = await _agent(client, org_headers)
    bad = a["draft"] | {"flow": {"states": [{"name": "collect", "tools": []}]}}
    r = await client.patch(f"/v1/agents/{a['id']}", headers=org_headers, json={"draft": bad})
    assert r.status_code == 422
    bad_tool = a["draft"] | {"flow": {"states": [{"name": "greet", "tools": ["launch_rocket"]}]}}
    r = await client.patch(f"/v1/agents/{a['id']}", headers=org_headers, json={"draft": bad_tool})
    assert r.status_code == 422


async def test_cannot_go_live_unpublished(client, org_headers) -> None:
    a = await _agent(client, org_headers)
    r = await client.patch(f"/v1/agents/{a['id']}", headers=org_headers, json={"status": "live"})
    assert r.status_code == 409


async def test_delete_and_404(client, org_headers) -> None:
    a = await _agent(client, org_headers)
    assert (await client.delete(f"/v1/agents/{a['id']}", headers=org_headers)).status_code == 204
    r = await client.get(f"/v1/agents/{a['id']}", headers=org_headers)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_chunking_keeps_sentences_and_overlaps() -> None:
    text = "\n\n".join(f"Paragraph {i}. " + " ".join(f"Sentence {i}.{j} has some words." for j in range(30))
                       for i in range(3))
    chunks = chunk_text(text)
    assert len(chunks) > 3
    assert all(len(c) <= 650 for c in chunks)
    assert all(c.rstrip().endswith(".") for c in chunks)
    first_last = chunks[0].split(". ")[-1]
    assert first_last.rstrip(".") in chunks[1]


def test_embedding_is_deterministic_and_unit() -> None:
    a, b = embed("We fix boilers on Saturday"), embed("We fix boilers on Saturday")
    assert a == b and abs(sum(x * x for x in a) - 1) < 1e-9
    assert not any(embed("the and of"))


async def test_kb_index_and_search(client, org_headers) -> None:
    hours = "Opening hours\n\nWe are open Monday to Friday from 8 am to 6 pm. On Saturday we open 9 am to 1 pm."
    prices = "Prices\n\nA boiler service costs 95 dollars. Call-out fee is 40 dollars outside working hours."
    for title, content in (("Hours", hours), ("Prices", prices)):
        r = await client.post("/v1/kb", headers=org_headers, json={"title": title, "content": content})
        assert r.status_code == 201 and r.json()["status"] == "indexed" and r.json()["chunk_count"] >= 1
    hits = (await client.post("/v1/kb/search", headers=org_headers,
                              json={"query": "how much is a boiler service?"})).json()["hits"]
    assert hits and hits[0]["title"] == "Prices" and "95" in hits[0]["text"]
    hits = (await client.post("/v1/kb/search", headers=org_headers,
                              json={"query": "are you open on saturday"})).json()["hits"]
    assert hits[0]["title"] == "Hours"
    none = (await client.post("/v1/kb/search", headers=org_headers, json={"query": "quantum chromodynamics"})).json()
    assert none["hits"] == []


async def test_kb_edit_reindexes(client, org_headers) -> None:
    doc = (await client.post("/v1/kb", headers=org_headers, json={"title": "Pets", "content": "No pets."})).json()
    r = await client.patch(f"/v1/kb/{doc['id']}", headers=org_headers,
                           json={"content": "Dogs are welcome in the waiting room."})
    assert r.status_code == 200
    hits = (await client.post("/v1/kb/search", headers=org_headers, json={"query": "can I bring my dog"})).json()
    assert hits["hits"] and "Dogs" in hits["hits"][0]["text"]
    full = (await client.get(f"/v1/kb/{doc['id']}", headers=org_headers)).json()
    assert full["content"].startswith("Dogs")
    assert (await client.post(f"/v1/kb/{doc['id']}/reindex", headers=org_headers)).status_code == 200
    assert (await client.delete(f"/v1/kb/{doc['id']}", headers=org_headers)).status_code == 204
    assert (await client.get("/v1/kb", headers=org_headers)).json()["items"] == []
