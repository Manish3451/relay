"""The actions API end to end over HTTP (AUTH_MODE=dev), on the real clock: dates are picked in the future."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.scheduler.worker import run_tick
from app.telephony.browser import BrowserDialer

NY = ZoneInfo("America/New_York")


def next_weekday(days_ahead: int = 2) -> date:
    d = datetime.now(NY).date() + timedelta(days=days_ahead)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


async def setup(client, headers) -> dict:
    contact = (await client.post("/v1/contacts", headers=headers, json={
        "name": "Dana Reyes", "phone": "555 014 2277", "consent_outbound": True,
        "time_zone": "America/New_York"})).json()
    agent = (await client.post("/v1/agents", headers=headers, json={"name": "Front desk",
                                                                    "template": "booking"})).json()
    service = (await client.get("/v1/services", headers=headers)).json()[0]
    return {"contact": contact, "agent": agent, "service": service}


async def test_calendar_settings_services_resources(client, org_headers) -> None:
    h = org_headers
    settings = (await client.get("/v1/calendar/settings", headers=h)).json()
    assert settings["time_zone"] == "America/New_York" and settings["provider"] == "builtin"
    settings["business_hours"]["sat"] = [["10:00", "14:00"]]
    settings.pop("provider")
    r = await client.put("/v1/calendar/settings", headers=h, json=settings)
    assert r.status_code == 200 and r.json()["business_hours"]["sat"] == [["10:00", "14:00"]]
    bad = settings | {"business_hours": {"mon": [["17:00", "09:00"]]}}
    assert (await client.put("/v1/calendar/settings", headers=h, json=bad)).status_code == 422

    svc = await client.post("/v1/services", headers=h, json={"name": "Boiler repair", "duration_minutes": 60})
    assert svc.status_code == 201
    dup = await client.post("/v1/services", headers=h, json={"name": "Boiler repair", "duration_minutes": 30})
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "conflict"
    res = await client.post("/v1/resources", headers=h, json={"name": "R. Okafor",
                                                              "service_ids": [svc.json()["id"]]})
    assert res.status_code == 201
    patched = await client.patch(f"/v1/resources/{res.json()['id']}", headers=h, json={"active": False})
    assert patched.json()["active"] is False
    assert (await client.delete(f"/v1/services/{svc.json()['id']}", headers=h)).status_code == 204
    tools = (await client.get("/v1/tools", headers=h)).json()
    assert {t["name"] for t in tools} >= {"book_slot", "check_availability", "schedule_callback"}


async def test_availability_book_conflict_retry_cancel(client, org_headers) -> None:
    h = org_headers
    s = await setup(client, h)
    day = next_weekday()
    slots = (await client.get("/v1/calendar/availability", headers=h, params={
        "service_id": s["service"]["id"], "date": day.isoformat(), "part_of_day": "afternoon"})).json()["slots"]
    assert slots and all(datetime.fromisoformat(x["starts_at"]).astimezone(NY).hour >= 12 for x in slots)
    body = {"slot_id": slots[0]["slot_id"], "contact_id": s["contact"]["id"]}
    first = await client.post("/v1/bookings", headers=h | {"Idempotency-Key": "abc"}, json=body)
    again = await client.post("/v1/bookings", headers=h | {"Idempotency-Key": "abc"}, json=body)
    assert first.status_code == 201 and again.json()["id"] == first.json()["id"]
    other = (await client.post("/v1/contacts", headers=h, json={"name": "Sam", "phone": "555 019 3344"})).json()
    taken = await client.post("/v1/bookings", headers=h, json=body | {"contact_id": other["id"]})
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "slot_taken"
    listed = (await client.get("/v1/bookings", headers=h)).json()
    assert listed["total"] == 1 and listed["items"][0]["contact_name"] == "Dana Reyes"
    moved = await client.patch(f"/v1/bookings/{first.json()['id']}", headers=h, json={"slot_id": slots[2]["slot_id"]})
    assert moved.status_code == 200 and moved.json()["starts_at"] == slots[2]["starts_at"]
    cancel = await client.patch(f"/v1/bookings/{moved.json()['id']}", headers=h, json={"status": "cancelled"})
    assert cancel.json()["status"] == "cancelled"
    both = await client.patch(f"/v1/bookings/{moved.json()['id']}", headers=h, json={"status": "cancelled",
                                                                                    "notes": "x"})
    assert both.status_code == 422


async def test_scheduled_calls_and_outbound_dnc(client, org_headers) -> None:
    h = org_headers
    s = await setup(client, h)
    night = datetime.combine(next_weekday(), datetime.min.time(), NY).replace(hour=22)
    body = {"agent_id": s["agent"]["id"], "contact_id": s["contact"]["id"], "due_at": night.isoformat()}
    refused = await client.post("/v1/scheduled-calls", headers=h, json=body)
    assert refused.status_code == 409 and refused.json()["error"]["fields"]["reasons"] == ["outside_calling_hours"]
    moved = await client.post("/v1/scheduled-calls", headers=h, json=body | {"next_allowed": True})
    assert moved.status_code == 201
    assert datetime.fromisoformat(moved.json()["due_at"]).astimezone(NY).hour == 9
    assert moved.json()["contact_name"] == "Dana Reyes"
    listed = (await client.get("/v1/scheduled-calls", headers=h, params={"status": "scheduled"})).json()
    assert listed["total"] == 1
    cancelled = await client.patch(f"/v1/scheduled-calls/{moved.json()['id']}", headers=h,
                                   json={"status": "cancelled"})
    assert cancelled.json()["status"] == "cancelled"
    assert (await client.delete(f"/v1/scheduled-calls/{moved.json()['id']}", headers=h)).status_code == 409

    await client.post("/v1/dnc", headers=h, json={"phone": "+15550142277"})
    check = (await client.get("/v1/compliance/check", headers=h, params={"contact_id": s["contact"]["id"]})).json()
    assert check["allowed"] is False and "dnc" in check["reasons"]
    now_call = await client.post("/v1/calls/outbound", headers=h, json={"agent_id": s["agent"]["id"],
                                                                        "contact_id": s["contact"]["id"]})
    assert now_call.status_code == 201
    due = datetime.fromisoformat(now_call.json()["due_at"])
    await run_tick(due + timedelta(seconds=1), BrowserDialer(45), org_id=None)
    attempts = (await client.get(f"/v1/scheduled-calls/{now_call.json()['id']}/attempts", headers=h)).json()
    assert attempts[0]["result"] == "blocked" and attempts[0]["reason"].startswith("blocked: DNC")


async def test_call_rules(client, org_headers) -> None:
    h = org_headers
    s = await setup(client, h)
    preview = (await client.get("/v1/call-rules/preview", headers=h, params={
        "rrule": "FREQ=WEEKLY;BYDAY=MO;BYHOUR=9;BYMINUTE=0", "time_zone": "America/New_York", "count": 3})).json()
    assert len(preview["next"]) == 3
    assert all(datetime.fromisoformat(t).astimezone(NY).strftime("%a %H:%M") == "Mon 09:00" for t in preview["next"])
    bad = await client.get("/v1/call-rules/preview", headers=h, params={"rrule": "FREQ=NEVER"})
    assert bad.status_code == 422
    rule = await client.post("/v1/call-rules", headers=h, json={
        "agent_id": s["agent"]["id"], "name": "Monday reminders", "rrule": "FREQ=WEEKLY;BYDAY=MO;BYHOUR=9",
        "time_zone": "America/New_York", "audience": {"kind": "tomorrow_bookings"}})
    assert rule.status_code == 201 and rule.json()["next_run_at"] and rule.json()["agent_name"] == "Front desk"
    off = await client.patch(f"/v1/call-rules/{rule.json()['id']}", headers=h, json={"active": False})
    assert off.json()["active"] is False
    assert len((await client.get("/v1/call-rules", headers=h)).json()) == 1
    assert (await client.delete(f"/v1/call-rules/{rule.json()['id']}", headers=h)).status_code == 204


async def test_campaign_lifecycle(client, org_headers) -> None:
    h = org_headers
    s = await setup(client, h)
    second = (await client.post("/v1/contacts", headers=h, json={"name": "Lee", "phone": "555 019 3344",
                                                                 "tags": ["spring"]})).json()
    camp = await client.post("/v1/campaigns", headers=h, json={
        "name": "Spring tune-up", "agent_id": s["agent"]["id"], "purpose": "Offer a tune-up",
        "window": {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "10:00", "end": "17:00"},
        "contact_ids": [s["contact"]["id"]], "tag": "spring"})
    assert camp.status_code == 201, camp.text
    cid = camp.json()["id"]
    assert camp.json()["counts"]["contacts"] == 2 and camp.json()["status"] == "draft"
    bad = await client.post("/v1/campaigns", headers=h, json=camp.json() | {
        "window": {"days": ["mon"], "start": "17:00", "end": "10:00"}})
    assert bad.status_code == 422
    started = (await client.post(f"/v1/campaigns/{cid}/start", headers=h)).json()
    assert started["status"] == "running" and started["counts"]["scheduled"] == 2
    added = (await client.post(f"/v1/campaigns/{cid}/contacts", headers=h,
                               json={"contact_ids": [second["id"]]})).json()
    assert added == {"added": 0}
    paused = (await client.post(f"/v1/campaigns/{cid}/pause", headers=h)).json()
    assert paused["status"] == "paused"
    assert (await client.post(f"/v1/campaigns/{cid}/pause", headers=h)).status_code == 409
    assert (await client.get(f"/v1/campaigns/{cid}/attempts", headers=h)).json() == {"items": [], "total": 0}
    renamed = await client.patch(f"/v1/campaigns/{cid}", headers=h, json={"name": "Spring 2027",
                                                                          "window": {"days": ["mon"],
                                                                                     "start": "09:00",
                                                                                     "end": "12:00"}})
    assert renamed.json()["name"] == "Spring 2027" and renamed.json()["window"]["start"] == "09:00"
    listed = (await client.get("/v1/campaigns", headers=h)).json()
    assert listed[0]["answer_rate"] is None
    assert (await client.delete(f"/v1/campaigns/{cid}", headers=h)).status_code == 204


async def test_scheduler_tick_endpoint(client, org_headers) -> None:
    r = await client.post("/v1/scheduler/tick", headers=org_headers)
    assert r.status_code == 200 and set(r.json()) >= {"claimed", "dialled", "blocked", "expired_rings"}
