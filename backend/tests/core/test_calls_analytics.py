"""Call traces, analytics from real rows, integrations, webhooks and API keys."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from app.db.models import Call, CallAttempt, Contact, Message, ScheduledCall, ToolRun, Turn
from app.db.session import org_session


async def _seed_call(org_id: uuid.UUID, agent_id: str, outcome: str = "booked", first_audio=(900, 1100)) -> uuid.UUID:
    async with org_session(org_id) as s:
        contact = Contact(org_id=org_id, name="Dana", phone_e164=f"+1555{uuid.uuid4().int % 10**7:07d}")
        s.add(contact)
        await s.flush()
        call = Call(org_id=org_id, agent_id=uuid.UUID(agent_id), direction="inbound", channel="browser",
                    contact_id=contact.id, status="ended", outcome=outcome, summary="Booked a boiler repair",
                    is_test=True, duration_ms=60_000, started_at=datetime.now(UTC) - timedelta(hours=1))
        s.add(call)
        await s.flush()
        s.add_all([
            Turn(org_id=org_id, call_id=call.id, idx=0, speaker="agent", text="Hi", state="greet"),
            Turn(org_id=org_id, call_id=call.id, idx=1, speaker="caller", text="Book Thursday", state="collect"),
            Turn(org_id=org_id, call_id=call.id, idx=2, speaker="agent", text="2 pm?", state="collect",
                 vad_ms=350, stt_ms=150, llm_ms=300, tool_ms=50, tts_ms=150, first_audio_ms=first_audio[0]),
            Turn(org_id=org_id, call_id=call.id, idx=3, speaker="agent", text="Done", state="close",
                 vad_ms=350, stt_ms=150, llm_ms=300, tool_ms=0, tts_ms=150, first_audio_ms=first_audio[1],
                 interrupted=True, heard_text="Do"),
            ToolRun(org_id=org_id, call_id=call.id, turn_idx=2, tool="check_availability", state="collect",
                    input={"day": "thu"}, output={"slots": 3}, ok=True, ms=40),
            ToolRun(org_id=org_id, call_id=call.id, turn_idx=3, tool="book_slot", state="act",
                    input={}, output={"error": "slot_taken"}, ok=False, error="slot_taken", ms=12),
            Message(org_id=org_id, call_id=call.id, contact_id=contact.id, channel="sms", to=contact.phone_e164,
                    body="Booked", status="logged_not_sent", provider="log"),
        ])
        sc = ScheduledCall(org_id=org_id, agent_id=uuid.UUID(agent_id), contact_id=contact.id,
                           due_at=datetime.now(UTC), source="one_off")
        s.add(sc)
        await s.flush()
        s.add_all([CallAttempt(org_id=org_id, scheduled_call_id=sc.id, attempt_no=1, result="no_answer"),
                   CallAttempt(org_id=org_id, scheduled_call_id=sc.id, attempt_no=2, result="answered"),
                   CallAttempt(org_id=org_id, scheduled_call_id=sc.id, attempt_no=3, result="blocked")])
        return call.id


async def _org_and_agent(client, org_headers) -> tuple[uuid.UUID, str]:
    agent = (await client.post("/v1/agents", headers=org_headers, json={"name": "Desk"})).json()
    return uuid.UUID(org_headers["X-Org-Id"]), agent["id"]


async def test_call_list_and_detail(client, org_headers) -> None:
    org_id, agent_id = await _org_and_agent(client, org_headers)
    call_id = await _seed_call(org_id, agent_id)
    page = (await client.get("/v1/calls", headers=org_headers)).json()
    assert page["total"] == 1
    row = page["items"][0]
    assert row["agent_name"] == "Desk" and row["contact_name"] == "Dana"
    assert row["turn_count"] == 4 and row["tool_count"] == 2 and row["number"] >= 1001
    assert row["p95_first_audio_ms"] == 1090  # percentile_cont over 900 and 1100
    detail = (await client.get(f"/v1/calls/{call_id}", headers=org_headers)).json()
    assert [t["idx"] for t in detail["turns"]] == [0, 1, 2, 3]
    assert detail["turns"][3]["interrupted"] and detail["turns"][3]["heard_text"] == "Do"
    assert [t["tool"] for t in detail["tool_runs"]] == ["check_availability", "book_slot"]
    assert detail["messages"][0]["status"] == "logged_not_sent"
    assert (await client.get("/v1/calls?outcome=transferred", headers=org_headers)).json()["total"] == 0
    assert (await client.get("/v1/calls?q=boiler", headers=org_headers)).json()["total"] == 1
    assert (await client.get(f"/v1/calls/{uuid.uuid4()}", headers=org_headers)).status_code == 404
    msgs = (await client.get("/v1/messages", headers=org_headers)).json()
    assert msgs["total"] == 1


async def test_analytics_from_rows(client, org_headers) -> None:
    empty = (await client.get("/v1/analytics", headers=org_headers)).json()
    assert empty["totals"]["calls"] == 0 and empty["totals"]["p95_first_audio_ms"] is None
    assert len(empty["daily"]) >= 30 and len(empty["hours"]) == 24
    org_id, agent_id = await _org_and_agent(client, org_headers)
    await _seed_call(org_id, agent_id)
    await _seed_call(org_id, agent_id, outcome="transferred", first_audio=(800, 1000))
    a = (await client.get("/v1/analytics", headers=org_headers)).json()
    t = a["totals"]
    assert t["calls"] == 2 and t["booked"] == 1 and t["transferred"] == 1 and t["booking_rate"] == 0.5
    assert t["p50_first_audio_ms"] == 950 and t["interruptions"] == 2
    assert t["tool_success_rate"] == 0.5
    assert t["answered_rate"] == 0.5  # 2 answered of 4 that rang; blocked attempts never rang
    assert {o["outcome"] for o in a["outcomes"]} == {"booked", "transferred"}
    assert a["latency"]["stt"] == 150
    assert sum(d["calls"] for d in a["daily"]) == 2 and sum(h["calls"] for h in a["hours"]) == 2
    book = next(x for x in a["tools"] if x["tool"] == "book_slot")
    assert book["ok_rate"] == 0.0 and book["runs"] == 2


async def test_integrations(client, org_headers) -> None:
    items = (await client.get("/v1/integrations", headers=org_headers)).json()
    kinds = {i["kind"]: i for i in items}
    assert len(kinds) == 10 and kinds["twilio"]["paid"] and not kinds["twilio"]["configured"]
    r = await client.put("/v1/integrations/twilio", headers=org_headers, json={"enabled": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "paid_provider_off"
    r = await client.put("/v1/integrations/google_calendar", headers=org_headers, json={"enabled": True})
    assert r.json()["error"]["code"] == "not_configured"
    ok = await client.put("/v1/integrations/webhook", headers=org_headers, json={"enabled": True})
    assert ok.status_code == 200 and ok.json()["status"] == "connected"
    off = await client.put("/v1/integrations/twilio", headers=org_headers, json={"enabled": False})
    assert off.status_code == 200
    test = (await client.post("/v1/integrations/openrouter/test", headers=org_headers)).json()
    assert test["ok"] is False and "LLM_API_KEY" in test["message"]
    assert (await client.get("/v1/integrations/nope/test", headers=org_headers)).status_code in (404, 405)


async def test_webhooks_crud(client, org_headers, monkeypatch) -> None:
    kicked: list[bool] = []
    monkeypatch.setattr("app.webhooks.sender.kick", lambda: kicked.append(True))  # no network in tests
    r = await client.post("/v1/webhooks", headers=org_headers,
                          json={"url": "https://example.com/hook", "events": ["booking.created", "call.ended"]})
    assert r.status_code == 201
    hook = r.json()
    assert hook["signing_secret"].startswith("whsec_") and hook["signing_secret_preview"].endswith("…")
    listed = (await client.get("/v1/webhooks", headers=org_headers)).json()
    assert "signing_secret" not in listed[0]
    bad = await client.post("/v1/webhooks", headers=org_headers, json={"url": "https://e.com", "events": ["nope"]})
    assert bad.status_code == 422
    p = await client.patch(f"/v1/webhooks/{hook['id']}", headers=org_headers, json={"active": False})
    assert p.json()["active"] is False
    t = await client.post(f"/v1/webhooks/{hook['id']}/test", headers=org_headers)
    assert t.status_code == 202 and kicked == [True]
    d = (await client.get(f"/v1/webhooks/{hook['id']}/deliveries", headers=org_headers)).json()
    assert d[0]["event"] == "ping"
    assert (await client.delete(f"/v1/webhooks/{hook['id']}", headers=org_headers)).status_code == 204


async def test_api_keys(client, org_headers) -> None:
    created = (await client.post("/v1/api-keys", headers=org_headers, json={"name": "Zapier"})).json()
    key = created["key"]
    assert key.startswith("rk_live_") and created["prefix"] == key[:12]
    auth = {"Authorization": f"Bearer {key}"}
    org = await client.get("/v1/orgs/current", headers=auth)
    assert org.status_code == 200 and org.json()["id"] == org_headers["X-Org-Id"]
    assert (await client.get("/v1/me", headers=auth)).status_code == 403  # a key is not a person
    listed = (await client.get("/v1/api-keys", headers=org_headers)).json()
    assert listed[0]["last_used_at"] is not None and "key" not in listed[0]
    assert (await client.delete(f"/v1/api-keys/{created['id']}", headers=org_headers)).status_code == 204
    assert (await client.get("/v1/orgs/current", headers=auth)).status_code == 401
    assert (await client.get("/v1/orgs/current", headers={"Authorization": "Bearer rk_live_fake"})).status_code == 401
