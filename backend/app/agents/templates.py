"""The starting points for a new agent. A template is only a filled-in AgentSpec: after creation the business
edits everything. The product is generic; these are four common jobs a front desk does on the phone.

    booking    answers, finds or creates the caller, offers real slots, books, confirms by text
    reminder   calls out about an existing booking: confirm, move or cancel it
    support    answers questions from the knowledge base, takes a message or hands over
    custom     the bare flow, for anything else
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.agent_spec import AfterCall, AgentSpec, Flow, FlowState

_RULES = (
    "Speak in short sentences, at most two at a time. Never invent a time, price or fact: only say what a tool "
    "returned or what the knowledge base says. Read back dates, times and phone numbers before acting. If you are "
    "unsure or the caller asks for a person, offer to transfer."
)


@dataclass(frozen=True)
class Template:
    template: str
    name: str
    description: str
    spec: AgentSpec


def _booking() -> AgentSpec:
    return AgentSpec(
        prompt=f"You are the front desk for the business. You help callers book, move or cancel appointments. {_RULES}",
        greeting="How can I help you today?",
        flow=Flow(states=[
            FlowState(name="greet", instruction="Greet the caller and ask how you can help."),
            FlowState(name="identify", tools=["find_contact", "create_contact", "update_contact"],
                      instruction="Find the caller by phone number. If they are new, ask for their name and a "
                                  "full phone number and create the contact."),
            FlowState(name="collect", tools=["check_availability", "find_bookings"],
                      instruction="Ask which service and which day or part of the day suits them. Offer at most "
                                  "three slots that check_availability returned."),
            FlowState(name="confirm", instruction="Read the chosen slot back and wait for a clear yes."),
            FlowState(name="act", tools=["book_slot", "reschedule_booking", "cancel_booking", "send_confirmation"],
                      instruction="Book the confirmed slot, then send the confirmation."),
            FlowState(name="close", instruction="Say what was done and ask if there is anything else."),
        ]),
    )


def _reminder() -> AgentSpec:
    return AgentSpec(
        prompt=("You call customers about an appointment they already have. Confirm it, or help them move or cancel "
                f"it. If someone else answers, ask for the customer or offer a callback. {_RULES}"),
        greeting="I'm calling about your upcoming appointment.",
        flow=Flow(states=[
            FlowState(name="greet", instruction="Say who you are and why you are calling."),
            FlowState(name="identify", tools=["find_contact", "find_bookings"],
                      instruction="Check you are speaking to the customer and find their booking."),
            FlowState(name="collect", tools=["check_availability"],
                      instruction="If they want to move it, ask for a new day and offer real slots."),
            FlowState(name="confirm", instruction="Read back the change and wait for a clear yes."),
            FlowState(name="act", tools=["reschedule_booking", "cancel_booking", "send_confirmation"],
                      instruction="Make the change and send a confirmation."),
            FlowState(name="close", instruction="Thank them and end the call."),
        ]),
        after_call=AfterCall(follow_up_delay_hours=4),
    )


def _support() -> AgentSpec:
    return AgentSpec(
        prompt=("You answer questions about the business: opening hours, services, prices that are written down, "
                f"policies. Answer only from the knowledge base. If it has no answer, take a message. {_RULES}"),
        greeting="What can I help you with?",
        flow=Flow(states=[
            FlowState(name="greet", instruction="Greet the caller and ask what they need."),
            FlowState(name="identify", tools=["find_contact", "create_contact"],
                      instruction="If you need to take a message, get their name and a full phone number."),
            FlowState(name="collect", instruction="Understand the question. Search the knowledge base."),
            FlowState(name="act", tools=["take_message", "send_webhook"],
                      instruction="If you could not answer, take a message for the team."),
            FlowState(name="close", instruction="Check the question is answered and say goodbye."),
        ]),
        after_call=AfterCall(send_confirmation=False, follow_up_if_missed=False),
    )


def _custom() -> AgentSpec:
    return AgentSpec(
        prompt=f"Describe who the agent is, what it may do and what it must never do. {_RULES}",
        greeting="How can I help?",
        flow=Flow(states=[
            FlowState(name="greet", instruction="Greet the caller."),
            FlowState(name="collect", instruction="Find out what the caller needs."),
            FlowState(name="close", instruction="Say goodbye."),
        ]),
        after_call=AfterCall(send_confirmation=False, follow_up_if_missed=False),
    )


TEMPLATES: dict[str, Template] = {
    t.template: t for t in (
        Template("booking", "Booking front desk", "Answers, finds the caller, books a real slot, texts a "
                 "confirmation.", _booking()),
        Template("reminder", "Reminder and confirmation caller", "Calls customers before their appointment to "
                 "confirm, move or cancel it.", _reminder()),
        Template("support", "Questions and messages", "Answers from your knowledge base, takes a message or hands "
                 "over to a person.", _support()),
        Template("custom", "Start from scratch", "The basic flow: greet, collect, close. Add states and tools "
                 "yourself.", _custom()),
    )
}


def spec_for(template: str, business_name: str = "") -> AgentSpec:
    spec = TEMPLATES[template].spec.model_copy(deep=True)
    spec.business_name = business_name
    return spec
