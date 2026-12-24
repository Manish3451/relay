"""Paid adapters, with every HTTP call mocked (respx): no network, no cost."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
import respx

from app.calendar.calcom import CalcomCalendar
from app.calendar.google import GoogleCalendar
from app.calendar.port import BookingCopy, CalendarUnavailable
from app.calendar.provider import build_calendar
from app.core.config import Settings
from app.messaging.resend_email import ResendEmail
from app.messaging.service import build_messenger
from app.messaging.twilio_sms import TwilioSms

START = datetime(2027, 1, 5, 15, tzinfo=UTC)
END = datetime(2027, 1, 5, 16, tzinfo=UTC)
COPY = BookingCopy("Boiler repair: Dana", START, END, "Booked by Relay.")


@respx.mock
async def test_google_busy_push_remove() -> None:
    respx.post("https://www.googleapis.com/calendar/v3/freeBusy").mock(return_value=httpx.Response(200, json={
        "calendars": {"primary": {"busy": [{"start": "2027-01-05T15:00:00Z", "end": "2027-01-05T15:30:00Z"}]}}}))
    insert = respx.post("https://www.googleapis.com/calendar/v3/calendars/primary/events").mock(
        return_value=httpx.Response(200, json={"id": "evt1"}))
    delete = respx.delete("https://www.googleapis.com/calendar/v3/calendars/primary/events/evt1").mock(
        return_value=httpx.Response(204))
    cal = GoogleCalendar("token")
    busy = await cal.busy(START, END)
    assert busy[0][0] == START
    assert await cal.push(COPY) == "evt1"
    sent = json.loads(insert.calls[0].request.content)
    assert sent["summary"] == "Boiler repair: Dana" and insert.calls[0].request.headers["authorization"] == \
        "Bearer token"
    await cal.remove("evt1")
    assert delete.called


@respx.mock
async def test_google_down_raises_unavailable() -> None:
    respx.post("https://www.googleapis.com/calendar/v3/freeBusy").mock(return_value=httpx.Response(500))
    with pytest.raises(CalendarUnavailable):
        await GoogleCalendar("token").busy(START, END)


@respx.mock
async def test_calcom_busy_and_push() -> None:
    respx.get("https://api.cal.com/v2/bookings").mock(return_value=httpx.Response(200, json={
        "data": [{"start": "2027-01-05T15:00:00.000Z", "end": "2027-01-05T16:00:00.000Z"}]}))
    post = respx.post("https://api.cal.com/v2/bookings").mock(
        return_value=httpx.Response(201, json={"data": {"uid": "u-1"}}))
    cal = CalcomCalendar("key", 42)
    assert (await cal.busy(START, END))[0] == (START, END)
    assert await cal.push(COPY) == "u-1"
    assert json.loads(post.calls[0].request.content)["eventTypeId"] == 42


@respx.mock
async def test_twilio_sms_and_resend() -> None:
    respx.post("https://api.twilio.com/2010-04-01/Accounts/AC1/Messages.json").mock(
        return_value=httpx.Response(201, json={"sid": "SM1"}))
    respx.post("https://api.resend.com/emails").mock(return_value=httpx.Response(422, text="bad from"))
    sms = await TwilioSms("AC1", "tok", "+15550100000").send("sms", "+15550142277", "hi")
    assert sms.status == "sent" and sms.provider_id == "SM1"
    email = await ResendEmail("re_key", "Relay <a@b.c>").send("email", "d@e.f", "hi", "subj")
    assert email.status == "failed" and "422" in email.error


def test_factories_refuse_a_provider_without_its_key() -> None:
    assert build_calendar(Settings()).name == "builtin"
    with pytest.raises(RuntimeError, match="GOOGLE_CALENDAR_TOKEN"):
        build_calendar(Settings(calendar_provider="google"))
    with pytest.raises(RuntimeError, match="TWILIO"):
        build_messenger(Settings(sms_provider="twilio"))
    with pytest.raises(RuntimeError, match="RESEND"):
        build_messenger(Settings(email_provider="resend"))
