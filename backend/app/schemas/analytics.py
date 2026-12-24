"""The analytics page. Every number is computed from real rows in the chosen range; nothing is estimated."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class Totals(BaseModel):
    calls: int
    inbound: int
    outbound: int
    answered_rate: float  # outbound attempts answered / attempts that rang (blocked ones never rang)
    booked: int
    transferred: int
    callbacks: int
    booking_rate: float  # booked / calls
    avg_duration_ms: int | None
    p50_first_audio_ms: int | None
    p95_first_audio_ms: int | None
    tool_success_rate: float
    interruptions: int


class Daily(BaseModel):
    date: date
    calls: int
    booked: int
    transferred: int


class OutcomeCount(BaseModel):
    outcome: str
    count: int


class StageLatency(BaseModel):
    vad: int | None
    stt: int | None
    llm: int | None
    tool: int | None
    tts: int | None


class ToolStat(BaseModel):
    tool: str
    runs: int
    ok_rate: float
    p50_ms: int | None


class HourCount(BaseModel):
    hour: int
    calls: int


class Analytics(BaseModel):
    totals: Totals
    daily: list[Daily]
    outcomes: list[OutcomeCount]
    latency: StageLatency
    tools: list[ToolStat]
    hours: list[HourCount]
