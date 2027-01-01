"""What an agent IS: one readable object (prompt, flow, tools, voice, after-call actions).

agents.draft holds one of these as JSON; publishing freezes a copy into agent_versions.spec. The orchestrator
(app/voice/orchestrator.py) runs a frozen copy, so editing a draft never changes a call that is already live.

    flow.states[i].tools   the tools the model may call in that state (the orchestrator refuses any other)
    flow.any_tools         tools allowed in every state (transfer, knowledge, callback, end)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.voice import voices

TOOL_NAMES = (
    "find_contact", "create_contact", "update_contact",
    "check_availability", "book_slot", "reschedule_booking", "cancel_booking", "find_bookings",
    "send_confirmation", "send_webhook",
    "transfer_to_human", "take_message", "schedule_callback", "search_knowledge", "end_call",
)
ToolName = Literal[
    "find_contact", "create_contact", "update_contact",
    "check_availability", "book_slot", "reschedule_booking", "cancel_booking", "find_bookings",
    "send_confirmation", "send_webhook",
    "transfer_to_human", "take_message", "schedule_callback", "search_knowledge", "end_call",
]
StateName = Literal["greet", "identify", "collect", "confirm", "act", "close", "transfer", "off_topic"]
Outcome = Literal["booked", "rescheduled", "cancelled", "transferred", "callback_scheduled", "message_taken",
                  "info_given", "no_action", "wrong_number", "voicemail", "failed"]


class FlowState(BaseModel):
    name: StateName
    instruction: str = Field(default="", max_length=2000)
    tools: list[ToolName] = Field(default_factory=list)


class Flow(BaseModel):
    states: list[FlowState]
    any_tools: list[ToolName] = Field(
        default_factory=lambda: ["transfer_to_human", "take_message", "search_knowledge", "schedule_callback",
                                 "end_call"])

    @model_validator(mode="after")
    def _starts_with_greet(self) -> Flow:
        names = [s.name for s in self.states]
        if not names or names[0] != "greet":
            raise ValueError("the flow must start with the greet state")
        if len(set(names)) != len(names):
            raise ValueError("each state may appear once")
        return self

    def tools_for(self, state: str) -> set[str]:
        own = next((s.tools for s in self.states if s.name == state), [])
        return set(own) | set(self.any_tools)


class VoiceSettings(BaseModel):
    stt: Literal["speech", "deepgram", "fake"] = "speech"
    tts: Literal["speech", "elevenlabs", "fake"] = "speech"
    voice: str = "af_heart"  # a speaker id from app/voice/voices.py (old agents: "warm-female" / "calm-male")
    speed: float = Field(default=1.0, ge=0.8, le=1.5)
    language: Literal["en", "hi"] = "en"
    endpointing: Literal["smart", "fixed"] = "smart"
    fixed_silence_ms: int = Field(default=700, ge=200, le=2000)

    @field_validator("voice")
    @classmethod
    def _known_voice(cls, v: str) -> str:
        if not voices.known(v):
            raise ValueError(f"unknown voice; choose one of {[x.id for x in voices.VOICES]}")
        return v


class BrainSettings(BaseModel):
    provider: Literal["rules", "openrouter"] = "rules"
    model: str = "anthropic/claude-haiku-5.5"  # fast; the model Earshot runs on the same OpenRouter key
    temperature: float = Field(default=0.2, ge=0, le=1)


class AfterCall(BaseModel):
    send_confirmation: bool = True
    confirmation_channel: Literal["sms", "email"] = "sms"
    update_crm: bool = True
    webhook: bool = True
    follow_up_if_missed: bool = True
    follow_up_delay_hours: int = Field(default=24, ge=1, le=24 * 14)


# ---------------------------------------------------------------- extraction: the call → JSON
# After the call, a language model reads the transcript and fills these fields (app/postcall/extract.py).
#   text · number · date (YYYY-MM-DD) · phone (E.164 or as said) · yes_no (true/false) · list (rows of item_fields)
FieldType = Literal["text", "number", "date", "phone", "yes_no", "list"]
FIELD_NAME = r"^[a-z][a-z0-9_]{0,39}$"  # snake_case: it becomes a JSON key


class ItemField(BaseModel):
    name: str = Field(pattern=FIELD_NAME)
    type: Literal["text", "number"] = "text"
    description: str = Field(default="", max_length=200)


class ExtractField(BaseModel):
    name: str = Field(pattern=FIELD_NAME)
    type: FieldType = "text"
    description: str = Field(default="", max_length=200)  # tells the model what belongs here
    item_fields: list[ItemField] = Field(default_factory=list, max_length=10)  # only for type "list"

    @model_validator(mode="after")
    def _list_has_items(self) -> ExtractField:
        if self.type == "list" and not self.item_fields:
            raise ValueError(f"{self.name}: a list field needs at least one item field")
        return self


class Extraction(BaseModel):
    enabled: bool = False
    fields: list[ExtractField] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def _unique_names(self) -> Extraction:
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("extraction field names must be unique")
        return self


class AgentSpec(BaseModel):
    prompt: str = Field(max_length=8000)
    greeting: str = Field(max_length=400)
    persona_name: str = Field(default="Ava", max_length=40)  # who the agent says it is; "" = no name
    business_name: str = Field(default="", max_length=120)  # spoken in the AI disclosure line
    default_service: str | None = None  # a services.name; None = ask the caller
    transfer_number: str | None = None  # E.164; None = take a message instead of transferring
    max_failed_tries: int = Field(default=2, ge=1, le=5)  # then transfer
    outcomes: list[Outcome] = Field(default_factory=lambda: [
        "booked", "rescheduled", "cancelled", "transferred", "callback_scheduled", "message_taken", "info_given",
        "no_action", "wrong_number"])
    flow: Flow
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    brain: BrainSettings = Field(default_factory=BrainSettings)
    after_call: AfterCall = Field(default_factory=AfterCall)
    extraction: Extraction = Field(default_factory=Extraction)

    def disclosure(self) -> str:
        """The first words of every call. Added by the platform; an agent cannot remove it."""
        who = self.business_name or "this business"
        name = self.persona_name.strip()
        me = f"{name}, an automated assistant" if name else "an automated assistant"
        return f"Hi, this is {me} for {who}. This call may be recorded."
