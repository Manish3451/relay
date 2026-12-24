"""Numbers, contacts (phones, CSV import, DNC) and isolation between orgs through the API."""

from __future__ import annotations

from tests.conftest import dev_headers


async def test_browser_number_is_free_and_assignable(client, org_headers) -> None:
    agent = (await client.post("/v1/agents", headers=org_headers, json={"name": "Desk"})).json()
    n = (await client.post("/v1/numbers", headers=org_headers, json={"agent_id": agent["id"]})).json()
    assert n["provider"] == "browser" and n["e164"].startswith("+1555") and len(n["e164"]) == 12
    assert n["agent_name"] == "Desk"
    r = await client.patch(f"/v1/numbers/{n['id']}", headers=org_headers, json={"label": "Main", "agent_id": None})
    assert r.json()["label"] == "Main" and r.json()["agent_id"] is None
    items = (await client.get("/v1/numbers", headers=org_headers)).json()["items"]
    assert len(items) == 1
    summary = (await client.patch(f"/v1/numbers/{n['id']}", headers=org_headers, json={"agent_id": agent["id"]}))
    assert summary.status_code == 200
    agents = (await client.get("/v1/agents", headers=org_headers)).json()
    assert agents[0]["number"] == n["e164"]
    assert (await client.delete(f"/v1/numbers/{n['id']}", headers=org_headers)).status_code == 204


async def test_twilio_number_refused_without_keys(client, org_headers) -> None:
    r = await client.post("/v1/numbers", headers=org_headers, json={"provider": "twilio", "e164": "+15550001111"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "paid_provider_off"


async def test_contacts_phone_rules(client, org_headers) -> None:
    r = await client.post("/v1/contacts", headers=org_headers,
                          json={"name": "Dana Cole", "phone": "(555) 014-2277", "tags": ["VIP", " vip "]})
    assert r.status_code == 201
    c = r.json()
    assert c["phone_e164"] == "+15550142277" and c["tags"] == ["vip"] and c["dnc"] is False
    dup = await client.post("/v1/contacts", headers=org_headers, json={"name": "Dup", "phone": "+1 555 014 2277"})
    assert dup.status_code == 409
    half = await client.post("/v1/contacts", headers=org_headers, json={"name": "Half", "phone": "555 0142"})
    assert half.status_code == 422 and half.json()["error"]["code"] == "invalid_phone"
    found = (await client.get("/v1/contacts?q=0142", headers=org_headers)).json()
    assert found["total"] == 1
    assert (await client.get("/v1/contacts?tag=vip", headers=org_headers)).json()["total"] == 1
    p = await client.patch(f"/v1/contacts/{c['id']}", headers=org_headers,
                           json={"consent_outbound": True, "time_zone": "Europe/London"})
    assert p.json()["consent_outbound"] is True and p.json()["time_zone"] == "Europe/London"
    act = (await client.get(f"/v1/contacts/{c['id']}/activity", headers=org_headers)).json()
    assert act == {"calls": [], "bookings": [], "messages": []}
    assert (await client.delete(f"/v1/contacts/{c['id']}", headers=org_headers)).status_code == 204


async def test_dnc_flags_contact(client, org_headers) -> None:
    c = (await client.post("/v1/contacts", headers=org_headers, json={"name": "Lee", "phone": "555-019-8888"})).json()
    d = await client.post("/v1/dnc", headers=org_headers, json={"phone": "+15550198888", "reason": "asked"})
    assert d.status_code == 201
    again = await client.post("/v1/dnc", headers=org_headers, json={"phone": "555 019 8888"})
    assert again.json()["id"] == d.json()["id"]  # adding twice is harmless
    assert (await client.get(f"/v1/contacts/{c['id']}", headers=org_headers)).json()["dnc"] is True
    assert len((await client.get("/v1/dnc", headers=org_headers)).json()["items"]) == 1
    assert (await client.delete(f"/v1/dnc/{d.json()['id']}", headers=org_headers)).status_code == 204
    assert (await client.get(f"/v1/contacts/{c['id']}", headers=org_headers)).json()["dnc"] is False


async def test_csv_import(client, org_headers) -> None:
    await client.post("/v1/contacts", headers=org_headers, json={"name": "Old", "phone": "5550140001"})
    csv = ("name,phone,email,time_zone,consent\n"
           "Ana,555 014 0001,ana@example.com,America/Chicago,yes\n"
           "Ben,+44 20 7946 0958,,,no\n"
           "Bad,12,,,\n"
           "Zed,5550140009,,Mars/Base,\n")
    r = (await client.post("/v1/contacts/import", headers=org_headers, json={"csv": csv})).json()
    assert r["created"] == 1 and r["updated"] == 1 and [s["row"] for s in r["skipped"]] == [4, 5]
    ana = (await client.get("/v1/contacts?q=Ana", headers=org_headers)).json()["items"][0]
    assert ana["consent_outbound"] is True and ana["time_zone"] == "America/Chicago"
    no_header = await client.post("/v1/contacts/import", headers=org_headers, json={"csv": "a,b\n1,2"})
    assert no_header.status_code == 422


async def test_org_a_cannot_read_org_b(client, org_headers) -> None:
    c = (await client.post("/v1/contacts", headers=org_headers, json={"name": "Mine", "phone": "5550140002"})).json()
    other = dev_headers("bob@other.example")
    org_b = (await client.post("/v1/orgs", headers=other, json={"name": "Other Co"})).json()
    bob = dev_headers("bob@other.example", org_b["id"])
    assert (await client.get(f"/v1/contacts/{c['id']}", headers=bob)).status_code == 404
    assert (await client.get("/v1/contacts", headers=bob)).json()["total"] == 0
    assert (await client.patch(f"/v1/contacts/{c['id']}", headers=bob, json={"name": "x"})).status_code == 404
    assert (await client.delete(f"/v1/contacts/{c['id']}", headers=bob)).status_code == 404
    # the same phone may exist in two orgs: they are different businesses
    assert (await client.post("/v1/contacts", headers=bob, json={"phone": "5550140002"})).status_code == 201
