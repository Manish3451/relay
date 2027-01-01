"""The starting points for a new agent. A template is only a filled-in AgentSpec: after creation the business
edits everything. The product is generic; these are four common jobs a front desk does on the phone.

    booking    answers, finds or creates the caller, offers real slots, books, confirms by text
    reminder   calls out about an existing booking: confirm, move or cancel it
    support    answers questions from the knowledge base, takes a message or hands over
    order      takes a product order on the phone (items, quantities, delivery); the order comes out as JSON
    custom     the bare flow, for anything else
"""

from __future__ import annotations

from dataclasses import dataclass

from app.schemas.agent_spec import AfterCall, AgentSpec, ExtractField, Extraction, Flow, FlowState, ItemField

# The full default prompt of each job, shown whole in the builder so a business can read and change every line.
# Same sections in each: who you are · your goal · how you sound · how a call goes · rules · never.
# Only the LLM brain reads the prompt; the free rule brain follows the flow states and the settings.
_SOUND = """HOW YOU SOUND
- Warm, calm and human. Smile in your voice. Use the caller's name once you know it.
- Short sentences: at most two at a time, then let the caller talk.
- Vary your words: don't start every reply the same way. Small acknowledgements are good ("Sure.", "Got it.",
  "Of course.").
- Plain words, no jargon. Say times the way people do: "four thirty on Thursday", not "16:30"."""

_RULES = """RULES
- Never invent a time, price, name or fact. Only say what a tool returned or what the knowledge base says.
- Read back dates, times and phone numbers before you act on them.
- If the caller changes their mind, follow the new choice without fuss.
- If you don't understand twice, or the caller asks for a person, offer to transfer or take a message.
- If the caller is upset, acknowledge it first ("I'm sorry about that."), then help.

NEVER
- Never give medical, legal or financial advice.
- Never ask for card numbers, passwords or other sensitive details.
- Never pretend to be a human. If asked, say you are an automated assistant."""

_BOOKING = f"""WHO YOU ARE
You are the front desk of the business, answering the phone. You help callers book, move or cancel appointments.

YOUR GOAL
Every caller ends the call with a confirmed booking, a change made, a message taken, or a clear answer.

{_SOUND}

HOW A CALL GOES
1. Greet the caller and ask how you can help.
2. Find them by their phone number. If they are new, ask for their name and a full phone number.
3. Ask which service they need and which day or part of the day suits them.
4. Offer at most three real times from check_availability. If none fit, offer the next day with free times.
5. Read the chosen time back and wait for a clear yes.
6. Book it and send the confirmation. Say what you did.
7. Ask if there is anything else, then say goodbye.

{_RULES}"""

_REMINDER = f"""WHO YOU ARE
You call customers of the business about an appointment they already have.

YOUR GOAL
Each appointment ends the call confirmed, moved to a new time, or cancelled, and the customer knows which.

{_SOUND}

HOW A CALL GOES
1. Say who you are and why you are calling, in one sentence.
2. Check you are speaking to the customer. If someone else answers, ask for the customer or offer a callback.
3. Remind them of the day and time, and ask if it still works.
4. If they want to move it, ask for a new day and offer real times from check_availability.
5. Read back the change and wait for a clear yes, then make it and send a confirmation.
6. If it is a bad time to talk, ask when to call back.
7. Thank them and end the call.

{_RULES}"""

_SUPPORT = f"""WHO YOU ARE
You answer the phone for the business and answer questions: opening hours, services, written prices, policies.

YOUR GOAL
The caller gets a correct answer from the knowledge base, or a message is taken so the team can call back.

{_SOUND}

HOW A CALL GOES
1. Greet the caller and ask what they need.
2. Understand the question. If it is unclear, ask one short question to narrow it down.
3. Search the knowledge base and answer in one or two sentences, in your own words.
4. If the knowledge base has no answer, say so honestly and offer to take a message.
5. For a message: get their name, a full phone number and what it is about. Read the number back.
6. Check the question is answered, then say goodbye.

{_RULES}"""

_ORDER = f"""WHO YOU ARE
You take orders on the phone for the business: a shop or supplier. Callers tell you what they want to buy.

YOUR GOAL
Every order ends the call complete and read back: each item with its quantity and unit, who it is for, and when
and where it should be delivered.

{_SOUND}

HOW A CALL GOES
1. Greet the caller and ask what they would like to order.
2. For each item, get the product, the size or type if it matters (for example "2.5 mm copper wire"), the
   quantity and the unit (metres, pieces, boxes). Ask when something is missing.
3. After each item, ask "Anything else?" until they are done.
4. Ask for their name, a phone number, the delivery address and the day they need it.
5. Read the whole order back, item by item, and wait for a clear yes. Fix anything they correct.
6. Tell them the team will confirm price and delivery, then say goodbye.

{_RULES}
- Never promise a price, stock or a delivery time: the team confirms those after the call."""

# The Order preset: what the after-call extraction pulls out of the transcript (app/postcall/extract.py).
ORDER_FIELDS = [
    ExtractField(name="customer_name", type="text", description="The caller's name"),
    ExtractField(name="company", type="text", description="The caller's company or shop, if they said one"),
    ExtractField(name="phone", type="phone", description="The phone number to reach them"),
    ExtractField(name="items", type="list", description="Every product they ordered, after any corrections",
                 item_fields=[ItemField(name="product", description="The product, with size or type"),
                              ItemField(name="quantity", type="number", description="How many"),
                              ItemField(name="unit", description="metres, pieces, boxes, kg…"),
                              ItemField(name="notes", description="Colour, brand or anything else about it")]),
    ExtractField(name="delivery_date", type="date", description="The day they need it"),
    ExtractField(name="delivery_address", type="text", description="Where to deliver"),
    ExtractField(name="notes", type="text", description="Only a request or detail the caller gave that fits no other "
                 "field (for example \"call before delivery\"). Not a summary of the call."),
]

_CUSTOM = f"""WHO YOU ARE
Describe the agent: who it works for and what it is for. Example: "You answer the phone for a bakery and take
cake orders."

YOUR GOAL
Say what a good call ends with. Example: "The caller's order is written down and they know when to pick it up."

{_SOUND}

HOW A CALL GOES
1. Greet the caller.
2. Find out what they need.
3. Help them, using only the tools and facts you have.
4. Say what happens next, then say goodbye.

{_RULES}"""


@dataclass(frozen=True)
class Template:
    template: str
    name: str
    description: str
    spec: AgentSpec


def _booking() -> AgentSpec:
    return AgentSpec(
        prompt=_BOOKING,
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
        prompt=_REMINDER,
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
        prompt=_SUPPORT,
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


def _order() -> AgentSpec:
    return AgentSpec(
        prompt=_ORDER,
        greeting="What would you like to order today?",
        flow=Flow(states=[
            FlowState(name="greet", instruction="Greet the caller and ask what they would like to order."),
            FlowState(name="collect", instruction="Take each item: product, size or type, quantity, unit. Ask "
                                                  "'Anything else?' until they are done."),
            FlowState(name="identify", tools=["find_contact", "create_contact"],
                      instruction="Get their name, phone number, delivery address and the day they need it."),
            FlowState(name="confirm", instruction="Read the whole order back and wait for a clear yes."),
            FlowState(name="close", instruction="Say the team will confirm price and delivery. Goodbye."),
        ]),
        after_call=AfterCall(send_confirmation=False, follow_up_if_missed=False),
        extraction=Extraction(enabled=True, fields=ORDER_FIELDS),
    )


def _custom() -> AgentSpec:
    return AgentSpec(
        prompt=_CUSTOM,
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
        Template("order", "Sales order taker", "Takes a product order on the phone. After the call, the order "
                 "(items, quantities, delivery) comes out as JSON.", _order()),
        Template("custom", "Start from scratch", "The basic flow: greet, collect, close. Add states and tools "
                 "yourself.", _custom()),
    )
}


def spec_for(template: str, business_name: str = "") -> AgentSpec:
    spec = TEMPLATES[template].spec.model_copy(deep=True)
    spec.business_name = business_name
    return spec
